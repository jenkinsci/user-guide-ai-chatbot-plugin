import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

import schemas
import routers.message as message
from routers.chat import soft_delete_chat, stop_answer
from routers.message import edit_message, retry_message, send_message_stream
from services.runs import ChatRuns

CHAT_ID = 5


class Session:
    """Tracks whether the session holds a pooled connection."""

    def __init__(self, entity):
        self.entity = entity
        self.in_transaction = False

    async def execute(self, query):
        self.in_transaction = True
        result = MagicMock()
        result.scalars.return_value.first.return_value = self.entity
        result.first.return_value = (self.entity.id,)
        return result

    async def refresh(self, entity):
        self.in_transaction = True

    async def commit(self):
        self.in_transaction = False


def build_request(runs):
    return SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(agent_checkpointer=AsyncMock(), chat_runs=runs)
        )
    )


@pytest.mark.parametrize("action", ["stop", "edit", "retry", "delete"])
async def test_release_connection_before_waiting_for_answer(action, monkeypatch):
    monkeypatch.setattr(
        message, "subsequent_qa_pair_ids", AsyncMock(return_value=[100])
    )
    monkeypatch.setattr(
        message, "find_rollback_point_for_turns", AsyncMock(return_value=None)
    )
    monkeypatch.setattr(message, "soft_delete_qa_pairs", AsyncMock())
    monkeypatch.setattr(message, "stream_answer", AsyncMock(return_value="streamed"))

    target = SimpleNamespace(
        id=100,
        chat_id=CHAT_ID,
        chat=SimpleNamespace(user_id="user"),
        deleted_at=None,
        question=SimpleNamespace(content="question"),
    )
    session = Session(target)
    runs = ChatRuns()
    seen = {}

    async def answer(run):
        try:
            await run.run_agent(lambda: asyncio.sleep(10))
        finally:
            # Saving the answer needs a connection
            seen["request_in_transaction"] = session.in_transaction

    runs.start(CHAT_ID, 100, answer)
    await asyncio.sleep(0)
    request = build_request(runs)
    user = SimpleNamespace(id="user")

    if action == "stop":
        await stop_answer(CHAT_ID, request, 100, session, user)
    elif action == "edit":
        await edit_message(
            100,
            schemas.MessageEditRequest(new_content="edited"),
            request,
            session,
            user,
        )
    elif action == "retry":
        await retry_message(100, request, session, user)
    else:
        await soft_delete_chat(CHAT_ID, request, session, user)

    assert seen == {"request_in_transaction": False}


@pytest.mark.parametrize("action", ["send", "stop", "edit", "retry", "delete"])
async def test_release_connection_before_waiting_for_chat_lock(action, monkeypatch):
    monkeypatch.setattr(
        message, "subsequent_qa_pair_ids", AsyncMock(return_value=[100])
    )
    monkeypatch.setattr(
        message, "find_rollback_point_for_turns", AsyncMock(return_value=None)
    )
    monkeypatch.setattr(message, "soft_delete_qa_pairs", AsyncMock())
    monkeypatch.setattr(message, "stream_answer", AsyncMock(return_value="streamed"))

    target = SimpleNamespace(
        id=100,
        chat_id=CHAT_ID,
        chat=SimpleNamespace(user_id="user"),
        deleted_at=None,
        question=SimpleNamespace(content="question"),
    )
    session = Session(target)
    runs = ChatRuns()
    request = build_request(runs)
    user = SimpleNamespace(id="user")
    calls = {
        "send": lambda: send_message_stream(
            schemas.MessageSendRequest(chat_id=CHAT_ID, content="hi"),
            request,
            session,
            user,
        ),
        "stop": lambda: stop_answer(CHAT_ID, request, 100, session, user),
        "edit": lambda: edit_message(
            100,
            schemas.MessageEditRequest(new_content="edited"),
            request,
            session,
            user,
        ),
        "retry": lambda: retry_message(100, request, session, user),
        "delete": lambda: soft_delete_chat(CHAT_ID, request, session, user),
    }

    async with runs.lock(CHAT_ID):
        waiting = asyncio.create_task(calls[action]())
        await asyncio.sleep(0.01)
        assert not waiting.done()
        assert session.in_transaction is False

    await waiting
