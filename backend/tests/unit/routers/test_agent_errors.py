import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessageChunk
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph

import agent.execute_agent as execute_agent
import routers.message as message
from services.runs import ChatRuns

CHAT_ID = 5


class Saver(MemorySaver):
    broken = False

    async def aput(self, *args, **kwargs):
        if self.broken:
            raise ConnectionError("checkpoint database down")
        return await super().aput(*args, **kwargs)


@pytest.mark.parametrize("debug", [False, True])
@pytest.mark.parametrize("failure", [None, "llm", "last checkpoint"])
async def test_an_agent_error_shown_in_the_answer_fails_the_run(
    failure, debug, monkeypatch
):
    saver = Saver()

    def generate_final_response(state: MessagesState) -> dict:
        if failure == "llm":
            raise RuntimeError("llm down")
        saver.broken = failure == "last checkpoint"
        return {"messages": [AIMessageChunk("full answer")]}

    graph = StateGraph(MessagesState)
    graph.add_node("generate_final_response", generate_final_response)
    graph.add_edge(START, "generate_final_response")
    graph.add_edge("generate_final_response", END)
    app = graph.compile(checkpointer=saver)

    # The real modules load the LLM clients and the embedding models on import
    agent = SimpleNamespace(create_state_graph=lambda: app)
    monkeypatch.setitem(
        sys.modules, "agent.agent", SimpleNamespace(Agent=lambda *args: agent)
    )
    monkeypatch.setitem(
        sys.modules,
        "agent.tools.tools",
        SimpleNamespace(fetch_context_from_db=AsyncMock(return_value={})),
    )
    monkeypatch.setattr(execute_agent, "E2E_TEST", False)
    monkeypatch.setattr(execute_agent, "DEBUG_MODE", debug)
    monkeypatch.setattr(execute_agent, "LANGFUSE_TRACING", False)
    save_answer = AsyncMock()
    monkeypatch.setattr(message, "save_answer", save_answer)
    monkeypatch.setattr(message, "AsyncSessionLocal", AsyncMock)

    runs = ChatRuns()
    run = runs.start(
        CHAT_ID, 10, lambda run: message.answer_question(run, "q", CHAT_ID, saver, None)
    )
    await run.finished.wait()

    assert run.failed == (failure is not None)
    answer = save_answer.await_args.args[1]
    assert ("full answer" in answer) == (failure != "llm")
    assert ("System Error" in answer) == (failure is not None)

    events = [event["event"] async for event in run.events()]
    assert events[-1] == ("error" if failure else "done")
    assert all(event in ("started", "chunk") for event in events[:-1])
