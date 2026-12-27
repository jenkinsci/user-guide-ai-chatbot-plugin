import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

import routers.message as message
from routers.chat import stop_answer
from services.runs import ChatRuns

CHAT_ID = 5


async def stop_a_running_answer(monkeypatch, record_error=None, save_error=None):
    started = asyncio.Event()

    async def agent(*args):
        yield "partial"
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            if record_error:
                raise record_error
            raise

    monkeypatch.setattr(message, "AsyncSessionLocal", AsyncMock)
    monkeypatch.setattr(message, "execute_agent", agent)
    monkeypatch.setattr(message, "save_answer", AsyncMock(side_effect=save_error))

    runs = ChatRuns()
    run = runs.start(
        CHAT_ID, 10, lambda run: message.answer_question(run, "q", CHAT_ID, None, None)
    )
    await started.wait()

    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(chat_runs=runs))
    )
    db_session = AsyncMock()
    db_session.execute.return_value = SimpleNamespace(
        scalars=lambda: SimpleNamespace(first=lambda: SimpleNamespace(id=CHAT_ID))
    )
    try:
        return await stop_answer(
            CHAT_ID, request, 10, db_session, SimpleNamespace(id="user")
        )
    finally:
        assert not runs.is_answering(CHAT_ID)
        events = [event["event"] async for event in run.events()]
        assert events[-1] == ("error" if record_error or save_error else "stopped")


async def test_stop_reports_success_once_everything_is_saved(monkeypatch):
    assert await stop_a_running_answer(monkeypatch) == {"stopped": True}


@pytest.mark.parametrize("failing_save", ["record_error", "save_error"])
async def test_stop_fails_if_memory_or_answer_was_not_saved(failing_save, monkeypatch):
    with pytest.raises(HTTPException) as error:
        await stop_a_running_answer(
            monkeypatch, **{failing_save: ConnectionError("database down")}
        )

    assert error.value.status_code == 500
    assert error.value.detail["code"] == "answer_failed"
