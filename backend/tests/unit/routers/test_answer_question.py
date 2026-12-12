import asyncio

import routers.message as message
from services.runs import ChatRun


class SlowClosingSession:
    async def close(self):
        await asyncio.sleep(0.05)


async def test_a_stop_while_the_agent_session_closes_keeps_the_complete_answer(
    monkeypatch,
):
    saved = []

    async def finished_agent(*args):
        for chunk in ["full ", "answer"]:
            yield chunk

    async def save_answer(qa_pair_id, content):
        saved.append(content)

    monkeypatch.setattr(message, "AsyncSessionLocal", SlowClosingSession)
    monkeypatch.setattr(message, "execute_agent", finished_agent)
    monkeypatch.setattr(message, "save_answer", save_answer)

    run = ChatRun(1, 10)
    answering = asyncio.create_task(message.answer_question(run, "q", 1, None, None))
    await asyncio.sleep(0.01)
    run.request_stop()
    await answering

    assert saved == ["full answer"]


async def test_a_failure_before_any_text_still_saves_an_answer(monkeypatch):
    saved = []

    async def failing_agent(*args):
        raise ConnectionError("checkpointer down")
        yield

    async def save_answer(qa_pair_id, content):
        saved.append(content)

    monkeypatch.setattr(message, "AsyncSessionLocal", SlowClosingSession)
    monkeypatch.setattr(message, "execute_agent", failing_agent)
    monkeypatch.setattr(message, "save_answer", save_answer)

    run = ChatRun(1, 10)
    await message.answer_question(run, "q", 1, None, None)

    assert saved == ["[System: Generation interrupted]"]


async def test_failed_answer_closes_agent_session_before_saving(monkeypatch):
    order = []

    class Session:
        async def close(self):
            order.append("close")

    async def failing_agent(*args):
        raise ConnectionError("llm down")
        yield

    async def save_answer(qa_pair_id, content):
        order.append("save")

    monkeypatch.setattr(message, "AsyncSessionLocal", Session)
    monkeypatch.setattr(message, "execute_agent", failing_agent)
    monkeypatch.setattr(message, "save_answer", save_answer)

    await message.answer_question(ChatRun(1, 10), "q", 1, None, None)

    assert order == ["close", "save"]
