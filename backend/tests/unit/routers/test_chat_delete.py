import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph

os.environ.setdefault("POSTGRES_URL", "postgresql+asyncpg://user:pass@localhost/test")

from routers.chat import soft_delete_chat  # noqa: E402
from services.runs import ChatRuns  # noqa: E402


async def test_deleting_a_chat_removes_its_agent_history():
    checkpointer = MemorySaver()
    graph = StateGraph(MessagesState)
    graph.add_node("noop", lambda state: {})
    graph.add_edge(START, "noop")
    graph.add_edge("noop", END)
    app = graph.compile(checkpointer=checkpointer)
    for thread in ("5", "6"):
        await app.ainvoke(
            {"messages": [HumanMessage("hi")]},
            {"configurable": {"thread_id": thread}},
        )

    chat = SimpleNamespace(deleted_at=None)
    result = MagicMock()
    result.scalars.return_value.first.return_value = chat
    db_session = AsyncMock()
    db_session.execute.return_value = result
    request = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(agent_checkpointer=checkpointer, chat_runs=ChatRuns())
        )
    )

    await soft_delete_chat(5, request, db_session, SimpleNamespace(id="user"))

    assert chat.deleted_at is not None
    assert await checkpointer.aget_tuple({"configurable": {"thread_id": "5"}}) is None
    assert (
        await checkpointer.aget_tuple({"configurable": {"thread_id": "6"}}) is not None
    )
