from unittest.mock import AsyncMock, Mock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver

import agent.agent as agent_module
from agent.agent import Agent, _extract_workspace_context, _has_workspace_tree


def _tc(name: str, cid: str = "c1", **args) -> dict:
    return {"name": name, "args": args, "id": cid, "type": "tool_call"}


def _ai(*calls: dict, **meta) -> AIMessage:
    return AIMessage(content="", tool_calls=list(calls), response_metadata=meta)


def _tm(name: str, content: str, cid: str = "c1", status: str = "success"):
    return ToolMessage(content=content, tool_call_id=cid, name=name, status=status)


def _tr(cid: str = "t1"):
    return _tc("get_workspace_tree", cid)


def _fl(cid: str = "f1", path: str = "Jenkinsfile", ws: str = "ws-default"):
    return _tc("get_workspace_file", cid, file_path=path, workspace_id=ws)


def _rd():
    return _tc("ready_to_answer", "r1", current_knowledge="k", current_hypothesis="h")


def _agent(responses, context=None):
    ag = Agent.__new__(Agent)
    ag.system_prompt = SystemMessage(content="system")
    ag.workspace_context = _extract_workspace_context(context)
    ag.native_router = AsyncMock()
    ag.native_router.ainvoke.side_effect = responses
    return ag


@pytest.mark.parametrize(
    "content,status",
    [
        ("Error retrieving workspace tree: HTTP 500", "success"),
        ("API Error: Forbidden", "success"),
        ("No workspace data found.", "success"),
        ("unexpected error", "error"),
    ],
)
async def test_failed_workspace_tree_does_not_unlock_file(content, status):
    ag = _agent([_ai(_tr()), _ai(_fl("c2"))])
    first = await ag.router_node({"messages": [HumanMessage(content="Read")]}, {})
    hist = [
        HumanMessage(content="Read"),
        first["messages"][0],
        _tm("get_workspace_tree", content, "t1", status),
    ]
    res = await ag.router_node({"messages": hist}, {})
    assert res["messages"][0].tool_calls[0]["name"] == "get_workspace_tree"


@pytest.mark.parametrize(
    "calls,expected_id",
    [
        ([_tr("t1"), _fl("f1")], "t1"),
        ([_fl("f1"), _fl("f2"), _tr("t1")], "t1"),
        ([_fl("f1"), _fl("f2")], "f1"),
    ],
)
async def test_parallel_workspace_calls_emit_single_tree(calls, expected_id):
    res = await _agent([_ai(*calls)]).router_node(
        {"messages": [HumanMessage(content="Read")]}, {}
    )
    assert [(c["name"], c["id"]) for c in res["messages"][0].tool_calls] == [
        ("get_workspace_tree", expected_id)
    ]


async def test_trimmed_history_split_metadata_and_eviction(monkeypatch):
    monkeypatch.setattr(agent_module, "ROUTER_LLM_MAX_TOKENS", 8000)
    tree_msg = _tm("get_workspace_tree", "=== Workspace ID: ws-default ===\n- a", "t1")
    ctx = {"job_details": {"full_name": "app"}, "build_details": {"number": 5}}
    hist = [
        HumanMessage(content="Tree"),
        _ai(_tr("t1"), workspace_context={"job_name": "app", "build_number": 5}),
        tree_msg,
        AIMessage(content="OK"),
        HumanMessage(content="Next"),
    ]
    assert _has_workspace_tree([tree_msg], ("app", 5), all_messages=hist) is True
    assert _has_workspace_tree([tree_msg], ("app", 6), all_messages=hist) is False
    ok = await _agent([_ai(_fl("c2"))], ctx).router_node({"messages": hist}, {})
    assert ok["messages"][0].tool_calls[0]["name"] == "get_workspace_file"

    evicted = hist + [
        _ai(_fl("b", "big.txt")),
        _tm("get_workspace_file", "x " * 12000, "b"),
    ]
    res = await _agent([_ai(_fl("c3"))], ctx).router_node({"messages": evicted}, {})
    assert res["messages"][0].tool_calls[0]["name"] == "get_workspace_tree"


async def test_real_graph_build_job_switch_and_50kb_eviction(monkeypatch):
    monkeypatch.setattr(agent_module, "ROUTER_LLM_MAX_TOKENS", 8000)
    saver, st = InMemorySaver(), {"job": "app", "build": 5, "big": False}
    tree_calls, file_calls = [], []

    def run(tid: str, prompt: str, resps: list[AIMessage], limit: int = 10):
        @tool
        def get_workspace_tree() -> str:
            """Return workspace tree."""
            tree_calls.append((st["job"], st["build"]))
            return f"=== Workspace ID: ws-{st['build']} ===\n- big.txt\n- Jenkinsfile"

        @tool
        def get_workspace_file(file_path: str, workspace_id: str) -> str:
            """Read workspace file."""
            file_calls.append((st["job"], st["build"], workspace_id, file_path))
            return "line " * 10000 if st["big"] and file_path == "big.txt" else "ok"

        for t in (get_workspace_tree, get_workspace_file):
            t.metadata = {"read_only": True}

        r_llm = Mock()
        r_llm.bind_tools.return_value.ainvoke = AsyncMock(side_effect=resps)
        f_llm = Mock(ainvoke=AsyncMock(return_value=AIMessage(content="Done")))
        ctx = {
            "job_details": {"full_name": st["job"]},
            "build_details": {"number": st["build"]},
        }
        with (
            patch("agent.agent.get_llm_client", side_effect=[r_llm, f_llm]),
            patch(
                "agent.agent.get_tool_list",
                return_value=[get_workspace_tree, get_workspace_file],
            ),
        ):
            graph = Agent(1, prompt, ctx, saver).create_state_graph()
        return graph.ainvoke(
            {"messages": [HumanMessage(content=prompt)]},
            config={"recursion_limit": limit, "configurable": {"thread_id": tid}},
        )

    await run(
        "t1", "b5", [_ai(_tr(), _fl(ws="ws-5")), _ai(_fl("f2", ws="ws-5")), _ai(_rd())]
    )
    await run("t1", "b5b", [_ai(_fl("f3", ws="ws-5")), _ai(_rd())])
    assert tree_calls == [("app", 5)]

    st["build"] = 6
    await run(
        "t1", "b6", [_ai(_fl("s", ws="ws-5")), _ai(_fl("f", ws="ws-6")), _ai(_rd())]
    )
    assert file_calls[-1] == ("app", 6, "ws-6", "Jenkinsfile")
    assert all(c[2] != "ws-5" for c in file_calls if c[1] == 6)

    st["job"] = "other"
    await run("t1", "o", [_ai(_fl("o", ws="ws-6")), _ai(_rd())])
    assert tree_calls == [("app", 5), ("app", 6), ("other", 6)]

    st.update({"job": "app", "build": 9, "big": True})
    seq = [
        _ai(_tr("e1")),
        _ai(_fl("e2", "big.txt", "ws-9")),
        _ai(_fl("e3", ws="ws-9")),
        _ai(_fl("e4", ws="ws-9")),
        _ai(_rd()),
    ]
    await run("t2", "big", seq, limit=12)
    assert tree_calls.count(("app", 9)) == 2
    assert file_calls[-2:] == [
        ("app", 9, "ws-9", "big.txt"),
        ("app", 9, "ws-9", "Jenkinsfile"),
    ]


@pytest.mark.parametrize("first_missing", [True, False])
async def test_missing_context_circuit_breaker_and_retry_recovery(first_missing):
    ag = _agent([_ai(_rd())])
    batch = [
        _tm("get_build_details", "[MISSING_CONTEXT]", "c1"),
        _tm("fetch_from_vectordb", "Docs", "c2"),
    ]
    if not first_missing:
        batch.reverse()
    msgs = [
        HumanMessage(content="Fail"),
        _ai(_tc("get_build_details", "c1"), _tc("fetch_from_vectordb", "c2")),
        *batch,
    ]
    blocked = await ag.router_node({"messages": msgs}, {})
    assert ag.native_router.ainvoke.await_count == 0
    assert blocked["messages"][0].content.startswith("[MISSING_CONTEXT]:")

    ok_msgs = [
        HumanMessage(content="T1"),
        _tm("get_build_details", "[MISSING_CONTEXT]", "o"),
        AIMessage(content="Ask"),
        HumanMessage(content="T2"),
        _ai(_tc("get_build_details", "n1")),
        _tm("get_build_details", "{}", "n1"),
    ]
    ok = await ag.router_node({"messages": ok_msgs}, {})
    assert ag.native_router.ainvoke.await_count == 1
    assert ok["messages"][0].content.startswith("[READY]:")
