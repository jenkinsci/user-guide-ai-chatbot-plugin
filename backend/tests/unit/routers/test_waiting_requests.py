import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

import models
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
    monkeypatch.setattr(message, "get_legacy_questions", AsyncMock(return_value={}))
    monkeypatch.setattr(message, "soft_delete_qa_pairs", AsyncMock())
    monkeypatch.setattr(message, "stream_answer", AsyncMock(return_value="streamed"))

    target = SimpleNamespace(
        id=100,
        chat_id=CHAT_ID,
        chat=SimpleNamespace(user_id="user"),
        deleted_at=None,
        question=SimpleNamespace(content="question"),
        runs_tagged=True,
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
    monkeypatch.setattr(message, "get_legacy_questions", AsyncMock(return_value={}))
    monkeypatch.setattr(message, "soft_delete_qa_pairs", AsyncMock())
    monkeypatch.setattr(message, "stream_answer", AsyncMock(return_value="streamed"))

    target = SimpleNamespace(
        id=100,
        chat_id=CHAT_ID,
        chat=SimpleNamespace(user_id="user"),
        deleted_at=None,
        question=SimpleNamespace(content="question"),
        runs_tagged=True,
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


@pytest.mark.parametrize("action", ["edit", "retry"])
async def test_every_removed_legacy_turn_is_checked_against_memory(action, monkeypatch):
    legacy_questions = {100: "q", 101: "later"}
    get_legacy_questions = AsyncMock(return_value=legacy_questions)
    find_rollback = AsyncMock(return_value=None)
    monkeypatch.setattr(
        message, "subsequent_qa_pair_ids", AsyncMock(return_value=[100, 101])
    )
    monkeypatch.setattr(message, "get_legacy_questions", get_legacy_questions)
    monkeypatch.setattr(message, "find_rollback_point_for_turns", find_rollback)
    monkeypatch.setattr(message, "soft_delete_qa_pairs", AsyncMock())
    monkeypatch.setattr(message, "stream_answer", AsyncMock(return_value="streamed"))

    target = SimpleNamespace(
        id=100,
        chat_id=CHAT_ID,
        chat=SimpleNamespace(user_id="user"),
        deleted_at=None,
        question=SimpleNamespace(content="q"),
    )
    request = build_request(ChatRuns())
    user = SimpleNamespace(id="user")

    if action == "edit":
        await edit_message(
            100,
            schemas.MessageEditRequest(new_content="edited"),
            request,
            Session(target),
            user,
        )
    else:
        await retry_message(100, request, Session(target), user)

    assert get_legacy_questions.await_args.args[1] == [100, 101]
    assert find_rollback.await_args.args[2:] == ([100, 101], legacy_questions)


async def test_new_turn_is_saved_as_tagged_before_its_answer_starts():
    added = []
    # Values, not entities, so a flag set after the commit is not counted
    saved_tags = []
    saved_tags_at_start = []

    class NewTurnSession:
        async def execute(self, query):
            result = MagicMock()
            result.scalars.return_value.first.return_value = SimpleNamespace(id=CHAT_ID)
            return result

        def add(self, entity):
            added.append(entity)

        async def flush(self):
            added[-1].id = 100

        async def commit(self):
            saved_tags.extend(
                e.runs_tagged for e in added if isinstance(e, models.QAPairEntity)
            )

    runs = MagicMock()
    runs.start.side_effect = lambda *args: saved_tags_at_start.extend(saved_tags)

    await message.stream_answer(
        schemas.MessageSendRequest(chat_id=CHAT_ID, content="hi"),
        build_request(runs),
        NewTurnSession(),
        SimpleNamespace(id="user"),
    )

    assert saved_tags_at_start == [True]
