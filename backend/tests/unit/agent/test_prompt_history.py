import json
from unittest.mock import AsyncMock

import pytest
import tiktoken
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver

from agent import agent as agent_module
from agent.agent import Agent
from agent.prompt_history import trim_prompt_history


@pytest.mark.parametrize("node", ["router", "final"])
@pytest.mark.parametrize("log_lines", [4, 2000])
async def test_model_receives_question_and_build_evidence(node, log_lines, monkeypatch):
    monkeypatch.setattr(agent_module, "ROUTER_LLM_MAX_TOKENS", 8000)
    monkeypatch.setattr(agent_module, "FINAL_LLM_MAX_TOKENS", 8000)
    agent = Agent.__new__(Agent)
    model = AsyncMock()
    model.ainvoke.return_value = AIMessage(content="fixture")
    agent.native_router = agent.final_llm = model
    agent.system_prompt = SystemMessage(content="route")

    question = HumanMessage(content="Why did the unit tests fail?")
    call = AIMessage(
        content="Looking up the build",
        tool_calls=[
            {
                "name": "get_build_details",
                "args": {"log_search_query": "error"},
                "id": "log-1",
            }
        ],
    )
    logs = (
        "--- LOG CHUNK 1 ---\nAssertionError in test_install\n"
        + "Running unit tests.\n" * log_lines
    )
    payload = json.dumps(
        {
            "build_details": {"description": "build metadata " * (log_lines * 2)},
            "build_logs": logs,
        }
    )
    result = ToolMessage(content=payload, tool_call_id="log-1")
    messages = [question, call, result]

    if node == "router":
        await agent.router_node({"messages": messages}, {})
    else:
        await agent.generate_final_response_node(
            {"messages": [*messages, AIMessage(content="[READY]")]}, {}
        )

    system, *history = model.ainvoke.await_args.args[0]
    assert isinstance(system, SystemMessage)
    assert [m.type for m in history] == ["human", "ai", "tool"]
    assert history[:2] == [question, call]
    assert history[2].tool_call_id == "log-1"
    if log_lines == 4:
        assert history[2] == result
    else:
        assert "AssertionError in test_install" in history[2].content
        assert "[truncated]" in history[2].content
        encoding = tiktoken.get_encoding("cl100k_base")
        assert sum(len(encoding.encode_ordinary(m.content)) for m in history) <= 6000
        assert result.content == payload


@pytest.mark.parametrize(
    "log_lengths",
    [(4,), (2000,), (4, 2000)],
    ids=["short-log", "long-log", "long-second-lookup"],
)
async def test_follow_up_keeps_the_previous_question_and_answer(
    log_lengths, monkeypatch
):
    monkeypatch.setattr(agent_module, "ROUTER_LLM_MAX_TOKENS", 8000)
    monkeypatch.setattr(agent_module, "FINAL_LLM_MAX_TOKENS", 8000)
    log_lines = iter(log_lengths)

    @tool
    def get_build_details() -> str:
        """Fetch the nightly build log."""
        return "Branch does not exist.\n" + "Checking out branch.\n" * next(log_lines)

    question = "Why did the nightly build fail?"
    answer = "It references a deleted branch."
    follow_up = "How do I fix that?"
    agent = Agent.__new__(Agent)
    agent.tools = [get_build_details]
    agent.checkpointer = InMemorySaver()
    agent.system_prompt = SystemMessage(content="route")
    agent.native_router = AsyncMock()
    lookups = [
        AIMessage(
            content="",
            tool_calls=[{"name": "get_build_details", "args": {}, "id": f"log-{i}"}],
        )
        for i in range(1, len(log_lengths) + 1)
    ]
    ready = AIMessage(content="Ready to answer")
    agent.native_router.ainvoke.side_effect = [lookups[0], ready, *lookups[1:], ready]
    agent.final_llm = AsyncMock()
    agent.final_llm.ainvoke.side_effect = [
        AIMessage(content=answer),
        AIMessage(content="Update the branch name."),
    ]

    graph = agent.create_state_graph()
    config = {"configurable": {"thread_id": "nightly"}}
    await graph.ainvoke({"messages": [HumanMessage(content=question)]}, config)
    await graph.ainvoke({"messages": [HumanMessage(content=follow_up)]}, config)

    for model in (agent.native_router, agent.final_llm):
        _, *history = model.ainvoke.await_args.args[0]
        if len(log_lengths) == 2:
            *history, call, result = history
            assert isinstance(call, AIMessage) and isinstance(result, ToolMessage)
            assert call.tool_calls[0]["id"] == result.tool_call_id == "log-2"
            assert result.content.startswith("Branch does not exist.")
            assert result.content.endswith("[truncated]")
        assert history[0].content == question
        assert history[-2].content == answer
        assert history[-1].content == follow_up
        if 2000 in log_lengths:
            assert [m.type for m in history] == ["human", "ai", "human"]
        else:
            assert any(isinstance(m, ToolMessage) for m in history)


def test_previous_question_and_answer_must_fit_as_a_pair():
    question = HumanMessage(content="What failed?")
    log_call = AIMessage(
        content="", tool_calls=[{"name": "log", "args": {}, "id": "log"}]
    )
    log = ToolMessage(content="Build step\n" * 200, tool_call_id="log")
    answer = AIMessage(content="Missing branch.")
    follow_up = HumanMessage(content="How do I fix that?")
    encoding = tiktoken.get_encoding("cl100k_base")
    pair_and_follow_up = [question, answer, follow_up]
    budget = sum(len(encoding.encode_ordinary(m.content)) for m in pair_and_follow_up)

    messages = [question, log_call, log, answer, follow_up]
    assert trim_prompt_history(messages, budget - 1) == [follow_up]
    assert trim_prompt_history(messages, budget) == pair_and_follow_up


@pytest.mark.parametrize(
    ("pair_tokens", "excerpt_budget", "first_text", "keep_pair"),
    [
        pytest.param(8, 16, "Error", True, id="exactly-half"),
        pytest.param(9, 16, "Error", False, id="over-half"),
        pytest.param(2, 7, "Error", False, id="only-marker-would-fit"),
        pytest.param(2, 8, "Error", True, id="one-log-token-fits"),
        pytest.param(2, 8, "🔄", False, id="first-character-needs-two-tokens"),
    ],
)
def test_single_oversized_result_shares_its_budget(
    pair_tokens, excerpt_budget, first_text, keep_pair
):
    # "why" and each " fixed" use one token. The truncation marker uses five.
    previous = HumanMessage(content="why")
    answer = AIMessage(content=" fixed" * (pair_tokens - 1))
    follow_up = HumanMessage(content="how?")
    call = AIMessage(content="", tool_calls=[{"name": "log", "args": {}, "id": "log"}])
    result = ToolMessage(content=first_text + " details" * 1000, tool_call_id="log")
    encoding = tiktoken.get_encoding("cl100k_base")
    call_tokens = len(encoding.encode_ordinary(str(call.tool_calls)))
    budget = (
        len(encoding.encode_ordinary(follow_up.content)) + call_tokens + excerpt_budget
    )

    history = trim_prompt_history([previous, answer, follow_up, call, result], budget)

    assert history[:-1] == ([previous, answer] if keep_pair else []) + [follow_up, call]
    excerpt = history[-1].content
    assert excerpt.startswith(first_text) and excerpt.endswith("[truncated]")
    assert (
        sum(len(encoding.encode_ordinary(m.content)) for m in history) + call_tokens
        <= budget
    )


def test_interrupted_turn_does_not_supply_a_router_decision_as_the_answer():
    question = HumanMessage(content="Read the build log " * 200)
    decision = AIMessage(content="[READY]: Tool budget used up")
    follow_up = HumanMessage(content="Try again?")
    call = AIMessage(content="", tool_calls=[{"name": "log", "args": {}, "id": "log"}])
    result = ToolMessage(content="Build step\n" * 2000, tool_call_id="log")
    messages = [question, call, result, decision, follow_up]

    assert trim_prompt_history(messages, 2000) == [follow_up]


def test_parallel_tools_keep_matching_results_and_the_latest_question():
    previous = HumanMessage(content="Which job?")
    question = HumanMessage(content="What failed in this job?")
    calls = AIMessage(
        content="",
        tool_calls=[
            {"id": "file", "name": "get_workspace_file", "args": {}},
            {"id": "job", "name": "get_job_details", "args": {}},
        ],
    )
    file = ToolMessage(content="stage('Build')\n" * 500, tool_call_id="file")
    job = ToolMessage(content="Build #42 failed", tool_call_id="job")
    messages = [previous, AIMessage(content="Nightly"), question, calls, file, job]

    history = trim_prompt_history(messages, 160)

    assert history[:2] == [question, calls]
    excerpt, job_result = history[2:]
    assert excerpt.tool_call_id == "file"
    assert excerpt.content.startswith("stage('Build')")
    assert excerpt.content.endswith("[truncated]")
    assert job_result == job


def test_tool_call_that_cannot_fit_leaves_no_orphan_result():
    question = HumanMessage(content="Where is the error?")
    call = AIMessage(
        content="",
        tool_calls=[
            {
                "id": "log",
                "name": "get_build_details",
                "args": {"log_search_query": "word " * 300},
            },
        ],
    )
    result = ToolMessage(content="error", tool_call_id="log")

    assert trim_prompt_history([question, call, result], 80) == [question]


def test_question_larger_than_budget_keeps_a_marked_excerpt():
    question = HumanMessage(content="Explain this log:\n" + "line\n" * 500)

    (shortened,) = trim_prompt_history([question], 80)

    assert isinstance(shortened, HumanMessage)
    assert shortened.content.startswith("Explain this log:")
    assert shortened.content.endswith("[truncated]")
    assert (
        len(tiktoken.get_encoding("cl100k_base").encode_ordinary(shortened.content))
        <= 80
    )
