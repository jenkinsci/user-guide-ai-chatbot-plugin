import json
from unittest.mock import AsyncMock

import pytest
import tiktoken
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from agent import agent as agent_module
from agent.agent import Agent
from agent.history import trim_prompt_history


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
