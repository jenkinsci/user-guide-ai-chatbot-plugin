from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph

from routers.chat import soft_delete_chat
from services.runs import ChatRuns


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


async def test_a_failed_cleanup_leaves_the_chat_so_delete_can_be_retried():
    checkpointer = AsyncMock()
    checkpointer.adelete_thread.side_effect = [ConnectionError("db down"), None]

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
    user = SimpleNamespace(id="user")

    committed_deleted_at = []

    async def commit():
        committed_deleted_at.append(chat.deleted_at)

    db_session.commit.side_effect = commit

    try:
        await soft_delete_chat(5, request, db_session, user)
    except ConnectionError:
        pass
    assert chat.deleted_at is None
    # No commit saved the delete
    assert committed_deleted_at == [None] * len(committed_deleted_at)

    await soft_delete_chat(5, request, db_session, user)
    assert chat.deleted_at is not None
    assert checkpointer.adelete_thread.await_count == 2


async def test_a_delete_that_waited_for_another_delete_reports_the_chat_as_gone():
    checkpointer = AsyncMock()
    chat = SimpleNamespace(deleted_at=None)
    result = MagicMock()
    result.scalars.return_value.first.return_value = chat
    db_session = AsyncMock()
    db_session.execute.return_value = result

    async def refresh(entity):
        # The first delete committed while this one waited for the lock
        entity.deleted_at = "earlier"

    db_session.refresh.side_effect = refresh
    request = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(agent_checkpointer=checkpointer, chat_runs=ChatRuns())
        )
    )

    with pytest.raises(HTTPException) as error:
        await soft_delete_chat(5, request, db_session, SimpleNamespace(id="user"))

    assert error.value.status_code == 404
    assert chat.deleted_at == "earlier"
    checkpointer.adelete_thread.assert_not_called()
