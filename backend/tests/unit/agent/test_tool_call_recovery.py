import asyncio
from unittest.mock import AsyncMock, Mock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.messages.tool import invalid_tool_call
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver

from agent.agent import Agent


def malformed(call_id=None, name="read_build"):
    return AIMessage(
        content="",
        invalid_tool_calls=[
            invalid_tool_call(name=name, args="{", id=call_id, error=None)
        ],
    )


def valid(call_id="valid", name="read_build", args=None):
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args or {}, "id": call_id}],
    )


@pytest.fixture
def make_agent():
    def create(responses, checkpointer=None, tool_return="Build evidence"):
        if isinstance(tool_return, list) or callable(tool_return):
            recorded_tool = Mock(side_effect=tool_return)
        else:
            recorded_tool = Mock(return_value=tool_return)

        @tool
        def read_build(query: str = "") -> str:
            """Read fixture build evidence."""
            return recorded_tool()

        read_build.metadata = {"read_only": True}
        router = Mock()
        invoke = router.bind_tools.return_value.ainvoke = AsyncMock(
            side_effect=responses
        )
        final = AsyncMock(return_value=AIMessage(content="Fixture answer"))
        with (
            patch(
                "agent.agent.get_llm_client", side_effect=[router, Mock(ainvoke=final)]
            ),
            patch("agent.agent.get_tool_list", return_value=[read_build]),
        ):
            agent = Agent(1, "Why did the build fail?", {}, checkpointer)
        return agent.create_state_graph(), invoke, final, recorded_tool

    return create


@pytest.fixture
def make_workspace_agent():
    def create(responses, checkpointer=None):
        recorded_build = Mock(return_value="Build evidence")
        recorded_tree = Mock(return_value="ws-default/pom.xml")
        recorded_file = Mock(return_value="<project/>")

        @tool
        def read_build(query: str = "") -> str:
            """Read fixture build evidence."""
            return recorded_build()

        @tool
        def get_workspace_tree() -> str:
            """List fixture workspace files."""
            return recorded_tree()

        @tool
        def get_workspace_file(file_path: str, workspace_id: str) -> str:
            """Read fixture workspace file."""
            return recorded_file(file_path, workspace_id)

        for t in (read_build, get_workspace_tree, get_workspace_file):
            t.metadata = {"read_only": True}

        router = Mock()
        invoke = router.bind_tools.return_value.ainvoke = AsyncMock(
            side_effect=responses
        )
        final = AsyncMock(return_value=AIMessage(content="Fixture answer"))
        with (
            patch(
                "agent.agent.get_llm_client", side_effect=[router, Mock(ainvoke=final)]
            ),
            patch(
                "agent.agent.get_tool_list",
                return_value=[read_build, get_workspace_tree, get_workspace_file],
            ),
        ):
            agent = Agent(1, "Why did the build fail?", {}, checkpointer)
        return (
            agent,
            agent.create_state_graph(),
            invoke,
            final,
            recorded_tree,
            recorded_file,
        )

    return create


@pytest.mark.parametrize("call_id", ["malformed", None])
async def test_invalid_only_retries_without_replaying_bad_message(make_agent, call_id):
    graph, router, final, read_build = make_agent(
        [malformed(call_id), valid(), AIMessage(content="Ready")]
    )
    question = HumanMessage(content="Why did the build fail?")
    state = await graph.ainvoke({"messages": [question]}, config={"recursion_limit": 5})

    assert router.await_count == 2
    read_build.assert_called_once_with()
    retry_messages = router.await_args_list[1].args[0]
    assert "malformed" in retry_messages[0].content.lower()
    assert retry_messages[1:] == [question]
    final_messages = final.await_args.args[0]
    assert any(isinstance(message, ToolMessage) for message in final_messages)
    assert all(
        not message.invalid_tool_calls
        for message in state["messages"]
        if isinstance(message, AIMessage)
    )


@pytest.mark.parametrize(
    "retry_response",
    [malformed(), AIMessage(content="No tool"), RuntimeError("fixture failure")],
)
async def test_failed_correction_uses_no_evidence_fallback(make_agent, retry_response):
    graph, router, final, read_build = make_agent([malformed(), retry_response])
    question = HumanMessage(content="Why did the build fail?")
    await graph.ainvoke({"messages": [question]}, config={"recursion_limit": 5})

    assert router.await_count == 2
    read_build.assert_not_called()
    final_messages = final.await_args.args[0]
    assert "tool supplied no evidence" in final_messages[0].content.lower()
    assert final_messages[1:] == [question]


@pytest.mark.parametrize(
    "calls",
    [
        [{"name": "ready_to_answer", "args": {}, "id": "ready"}],
        [{"name": "read_build", "args": {}, "id": None}],
        [{"name": "read_build", "args": {}, "id": ""}],
        [{"name": "read_build", "args": {}, "id": "same"}] * 2,
        [{"name": "unknown_tool", "args": {}, "id": "unknown"}],
        [{"name": "read_build", "args": {"query": []}, "id": "bad-args"}],
    ],
    ids=["ready", "missing-id", "empty-id", "duplicate-id", "unknown-tool", "schema"],
)
async def test_correction_without_usable_tool_evidence(make_agent, calls):
    graph, router, final, read_build = make_agent(
        [malformed(), AIMessage(content="", tool_calls=calls)]
    )

    await graph.ainvoke(
        {"messages": [HumanMessage(content="Why did the build fail?")]},
        config={"recursion_limit": 5},
    )

    assert router.await_count == 2
    read_build.assert_not_called()
    assert "tool supplied no evidence" in final.await_args.args[0][0].content.lower()


async def test_declare_out_of_scope_on_retry_from_domain_tool_fails(make_agent):
    graph, router, final, read_build = make_agent(
        [
            malformed(name="read_build"),
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "declare_out_of_scope",
                        "args": {"current_knowledge": "k", "current_hypothesis": "h"},
                        "id": "oos",
                    }
                ],
            ),
        ]
    )

    await graph.ainvoke(
        {"messages": [HumanMessage(content="Why did the build fail?")]},
        config={"recursion_limit": 5},
    )

    assert router.await_count == 2
    read_build.assert_not_called()
    system_prompt = final.await_args.args[0][0].content.lower()
    assert "tool supplied no evidence" in system_prompt
    assert "out of scope" not in system_prompt


async def test_declare_out_of_scope_on_retry_from_out_of_scope_succeeds(make_agent):
    graph, router, final, read_build = make_agent(
        [
            malformed(name="declare_out_of_scope"),
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "declare_out_of_scope",
                        "args": {"current_knowledge": "k", "current_hypothesis": "h"},
                        "id": "oos",
                    }
                ],
            ),
        ]
    )

    await graph.ainvoke(
        {"messages": [HumanMessage(content="What is the capital of France?")]},
        config={"recursion_limit": 5},
    )

    assert router.await_count == 2
    read_build.assert_not_called()
    system_prompt = final.await_args.args[0][0].content.lower()
    assert "out of scope" in system_prompt
    assert "tool supplied no evidence" not in system_prompt


@pytest.mark.parametrize(
    "calls",
    [
        [{"name": "get_workspace_tree", "args": {}, "id": None}],
        [{"name": "get_workspace_tree", "args": {}, "id": ""}],
        [{"name": "get_workspace_tree", "args": {}, "id": "dup"}] * 2,
        [
            {
                "name": "get_workspace_file",
                "args": {"file_path": "pom.xml", "workspace_id": "ws-default"},
                "id": None,
            }
        ],
        [
            {"name": "get_workspace_tree", "args": {}, "id": "ws"},
            {"name": "ready_to_answer", "args": {}, "id": "ready"},
        ],
        [
            {"name": "get_workspace_tree", "args": {}, "id": "ws"},
            {
                "name": "declare_out_of_scope",
                "args": {"current_knowledge": "k", "current_hypothesis": "h"},
                "id": "oos",
            },
        ],
    ],
    ids=[
        "tree-missing-id",
        "tree-empty-id",
        "tree-duplicate-id",
        "file-missing-id",
        "tree-plus-ready",
        "tree-plus-oos",
    ],
)
async def test_know_ws_stays_false_when_workspace_retry_is_rejected(
    make_workspace_agent, calls
):
    agent, graph, router, final, get_workspace_tree, get_workspace_file = (
        make_workspace_agent([malformed(), AIMessage(content="", tool_calls=calls)])
    )

    await graph.ainvoke(
        {"messages": [HumanMessage(content="Why did the build fail?")]},
        config={"recursion_limit": 5},
    )

    assert router.await_count == 2
    assert agent.know_ws is False
    get_workspace_tree.assert_not_called()
    get_workspace_file.assert_not_called()
    assert "tool supplied no evidence" in final.await_args.args[0][0].content.lower()


@pytest.mark.parametrize(
    "retry_call",
    [
        {"name": "get_workspace_tree", "args": {}, "id": "ws-ok"},
        {
            "name": "get_workspace_file",
            "args": {"file_path": "pom.xml", "workspace_id": "ws-default"},
            "id": "ws-file-ok",
        },
    ],
    ids=["workspace-tree", "workspace-file-redirected"],
)
async def test_know_ws_becomes_true_when_workspace_retry_succeeds(
    make_workspace_agent, retry_call
):
    agent, graph, router, final, get_workspace_tree, get_workspace_file = (
        make_workspace_agent(
            [
                malformed(),
                AIMessage(content="", tool_calls=[retry_call]),
                AIMessage(content="Ready"),
            ]
        )
    )

    await graph.ainvoke(
        {"messages": [HumanMessage(content="Why did the build fail?")]},
        config={"recursion_limit": 5},
    )

    assert router.await_count == 2
    assert agent.know_ws is True
    get_workspace_tree.assert_called_once_with()
    get_workspace_file.assert_not_called()
    assert any(
        isinstance(message, ToolMessage) and message.content == "ws-default/pom.xml"
        for message in final.await_args.args[0]
    )


async def test_failed_correction_retains_evidence_from_an_earlier_round(make_agent):
    graph, router, final, read_build = make_agent([valid(), malformed(), malformed()])

    await graph.ainvoke(
        {"messages": [HumanMessage(content="Why did the build fail?")]},
        config={"recursion_limit": 7},
    )

    assert router.await_count == 3
    read_build.assert_called_once_with()
    final_messages = final.await_args.args[0]
    assert "tool supplied no evidence" in final_messages[0].content.lower()
    assert final_messages[-1].content == "Build evidence"


async def test_earlier_non_recovery_tool_error_does_not_trigger_tool_call_failed(
    make_agent,
):
    graph, router, final, read_build = make_agent(
        [
            AIMessage(
                content="",
                tool_calls=[{"name": "unknown_tool", "args": {}, "id": "bad"}],
            ),
            valid(),
            AIMessage(content="Ready"),
        ]
    )

    state = await graph.ainvoke(
        {"messages": [HumanMessage(content="Why did the build fail?")]},
        config={"recursion_limit": 9},
    )

    assert router.await_count == 3
    read_build.assert_called_once_with()
    statuses = [m.status for m in state["messages"] if isinstance(m, ToolMessage)]
    assert statuses == ["error", "success"]
    assert (
        "tool supplied no evidence" not in final.await_args.args[0][0].content.lower()
    )


async def test_correction_keeps_evidence_when_only_one_tool_succeeds(make_agent):
    corrected = valid()
    corrected.tool_calls.append({"name": "unknown_tool", "args": {}, "id": "unknown"})
    corrected.invalid_tool_calls = malformed().invalid_tool_calls
    graph, router, final, read_build = make_agent([malformed(), corrected])

    state = await graph.ainvoke(
        {"messages": [HumanMessage(content="Why did the build fail?")]},
        config={"recursion_limit": 5},
    )

    assert router.await_count == 2
    read_build.assert_called_once_with()
    results = [
        message for message in state["messages"] if isinstance(message, ToolMessage)
    ]
    assert [message.status for message in results] == ["success", "error"]
    assert results[0].content == "Build evidence"
    assert (
        "tool supplied no evidence" not in final.await_args.args[0][0].content.lower()
    )


async def test_parallel_error_then_success_after_recovery_proceeds_to_router(
    make_agent,
):
    corrected = AIMessage(
        content="",
        tool_calls=[
            {"name": "unknown_tool", "args": {}, "id": "unknown"},
            {"name": "read_build", "args": {}, "id": "valid"},
        ],
    )
    graph, router, final, read_build = make_agent(
        [malformed(), corrected, AIMessage(content="Ready")]
    )

    state = await graph.ainvoke(
        {"messages": [HumanMessage(content="Why did the build fail?")]},
        config={"recursion_limit": 7},
    )

    assert router.await_count == 3
    read_build.assert_called_once_with()
    results = [
        message for message in state["messages"] if isinstance(message, ToolMessage)
    ]
    assert [message.status for message in results] == ["error", "success"]
    assert results[1].content == "Build evidence"
    assert (
        "tool supplied no evidence" not in final.await_args.args[0][0].content.lower()
    )


async def test_recursion_limit_boundaries_for_recovery(make_agent):
    graph_four, router_four, final_four, read_build_four = make_agent([malformed()])
    await graph_four.ainvoke(
        {"messages": [HumanMessage(content="Why did the build fail?")]},
        config={"recursion_limit": 4},
    )
    assert router_four.await_count == 0
    read_build_four.assert_not_called()
    final_four.assert_awaited_once()

    graph_five, router_five, final_five, read_build_five = make_agent(
        [malformed(), valid()]
    )
    await graph_five.ainvoke(
        {"messages": [HumanMessage(content="Why did the build fail?")]},
        config={"recursion_limit": 5},
    )
    assert router_five.await_count == 2
    read_build_five.assert_called_once_with()
    final_five.assert_awaited_once()
    assert any(
        isinstance(message, ToolMessage) and message.content == "Build evidence"
        for message in final_five.await_args.args[0]
    )


async def test_long_trimmed_history_still_enforces_single_retry_per_turn(make_agent):
    chunk_a = "alpha " * 1200
    chunk_b = "beta " * 1200
    graph, router, final, read_build = make_agent(
        [
            malformed(),
            valid(call_id="r1"),
            valid(call_id="r2"),
            malformed(),
            malformed(),
        ],
        tool_return=[chunk_a, chunk_b],
    )

    await graph.ainvoke(
        {"messages": [HumanMessage(content="Why did the build fail?")]},
        config={"recursion_limit": 9},
    )

    assert router.await_count == 4
    assert read_build.call_count == 2
    fourth_router_input = router.await_args_list[3].args[0]
    assert not any(
        isinstance(message, AIMessage)
        and message.response_metadata.get("tool_call_recovery_attempted")
        for message in fourth_router_input
    )
    assert "tool supplied no evidence" in final.await_args.args[0][0].content.lower()


async def test_cancelled_error_during_retry_propagates(make_agent):
    retry_started = asyncio.Event()
    calls = 0

    async def router_side_effect(_messages):
        nonlocal calls
        calls += 1
        if calls == 1:
            return malformed()
        retry_started.set()
        await asyncio.Future()

    graph, router, final, read_build = make_agent(router_side_effect)
    task = asyncio.create_task(
        graph.ainvoke(
            {"messages": [HumanMessage(content="Why did the build fail?")]},
            config={"recursion_limit": 5},
        )
    )
    await retry_started.wait()
    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task

    assert router.await_count == 2
    read_build.assert_not_called()
    final.assert_not_awaited()


async def test_recovery_allowance_resets_at_next_checkpointed_turn(make_agent):
    graph, router, final, read_build = make_agent(
        [malformed(), valid(), malformed(), malformed(), malformed()], InMemorySaver()
    )
    config = {"recursion_limit": 10, "configurable": {"thread_id": "fixture"}}
    await graph.ainvoke({"messages": [HumanMessage(content="First question")]}, config)
    assert router.await_count == 3
    assert "tool supplied no evidence" in final.await_args.args[0][0].content.lower()

    await graph.ainvoke({"messages": [HumanMessage(content="Second question")]}, config)
    assert router.await_count == 5
    read_build.assert_called_once_with()
    assert "tool supplied no evidence" in final.await_args.args[0][0].content.lower()


@pytest.mark.parametrize("case", ["text", "valid", "mixed", "no budget"])
async def test_other_router_paths_keep_existing_behavior(make_agent, case):
    first = AIMessage(content="Ordinary text")
    if case in {"valid", "mixed"}:
        first = valid()
        if case == "mixed":
            first.invalid_tool_calls = malformed().invalid_tool_calls

    graph, router, final, read_build = make_agent([first, AIMessage(content="Ready")])
    await graph.ainvoke(
        {"messages": [HumanMessage(content="Why did the build fail?")]},
        config={"recursion_limit": 4 if case == "no budget" else 10},
    )
    assert read_build.call_count == int(case in {"valid", "mixed"})
    assert (
        router.await_count == {"text": 1, "valid": 2, "mixed": 2, "no budget": 0}[case]
    )
    final.assert_awaited_once()
