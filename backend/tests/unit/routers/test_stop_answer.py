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

    try:
        return await request_stop(runs, 10)
    finally:
        assert not runs.is_answering(CHAT_ID)
        events = [event["event"] async for event in run.events()]
        assert events[-1] == ("error" if record_error or save_error else "stopped")


async def request_stop(runs, qa_pair_id):
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(chat_runs=runs))
    )
    db_session = AsyncMock()
    db_session.execute.return_value = SimpleNamespace(
        scalars=lambda: SimpleNamespace(first=lambda: SimpleNamespace(id=CHAT_ID))
    )
    return await stop_answer(
        CHAT_ID, request, qa_pair_id, db_session, SimpleNamespace(id="user")
    )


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


@pytest.mark.parametrize("replacement", [False, True])
async def test_stop_reports_a_failure_while_waiting_for_the_chat_lock(replacement):
    runs = ChatRuns()
    finish = asyncio.Event()

    async def failing_save(run):
        await finish.wait()
        raise ConnectionError("database down")

    async def answer(run):
        await run.run_agent(asyncio.Event().wait)

    async with runs.lock(CHAT_ID):
        run = runs.start(CHAT_ID, 10, failing_save)
        stop = asyncio.create_task(request_stop(runs, 10))
        await asyncio.sleep(0)  # Let Stop reach the held lock before the save fails
        finish.set()
        await run.finished.wait()
        if replacement:
            runs.start(CHAT_ID, 11, answer)

    try:
        with pytest.raises(HTTPException) as error:
            await stop
        assert error.value.status_code == 500
        assert error.value.detail["code"] == "answer_failed"
        assert await request_stop(runs, 9) == {"stopped": False}
        assert runs.is_answering(CHAT_ID) == replacement
    finally:
        await runs.shutdown()


async def test_late_stop_for_a_successful_answer_is_a_no_op():
    runs = ChatRuns()
    run = runs.start(CHAT_ID, 10, AsyncMock())
    await run.finished.wait()
    assert await request_stop(runs, 10) == {"stopped": False}
