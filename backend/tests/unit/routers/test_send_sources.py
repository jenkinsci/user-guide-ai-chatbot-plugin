import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

import models
import routers.message as message_router
import schemas

SOURCES = [{"title": "Using agents", "url": "https://www.jenkins.io/doc/book/agents/"}]


@pytest.mark.parametrize("sources", [SOURCES, []])
async def test_sources_are_sent_after_the_answer_and_saved(monkeypatch, sources):
    async def fake_agent(prompt, chat_id, db_session, checkpointer, on_sources):
        yield "An answer."
        on_sources(sources)

    monkeypatch.setattr(message_router, "execute_agent", fake_agent)
    db_session = AsyncMock()
    db_session.add = MagicMock()
    db_session.execute.return_value = MagicMock()

    response = await message_router.send_message_stream(
        payload=schemas.MessageSendRequest(chat_id=1, content="q"),
        request=SimpleNamespace(
            app=SimpleNamespace(state=SimpleNamespace(agent_checkpointer=None))
        ),
        db_session=db_session,
        current_user=SimpleNamespace(id="user"),
    )
    events = [
        json.loads(line.removeprefix("data: ")) async for line in response.body_iterator
    ]
    saved = next(
        call.args[0]
        for call in db_session.add.call_args_list
        if isinstance(call.args[0], models.AnswerEntity)
    )

    sources_event = [{"event": "sources", "sources": sources}] if sources else []
    assert events[2:] == [*sources_event, {"event": "done"}]
    assert saved.sources == (sources or None)
