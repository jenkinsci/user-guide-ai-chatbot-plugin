import os
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

os.environ.setdefault("POSTGRES_URL", "postgresql+asyncpg://user:pass@localhost/db")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret")

import models
import schemas
from routers.message import send_message_stream


@pytest.mark.asyncio
async def test_sending_a_message_updates_the_chat_time():
    old_time = datetime(2026, 1, 1, tzinfo=timezone.utc)
    chat = models.ChatEntity(id=1, user_id="user", title="Chat", updated_at=old_time)

    result = MagicMock()
    result.scalars.return_value.first.return_value = chat
    db_session = AsyncMock()
    db_session.add = MagicMock()
    db_session.execute.return_value = result
    time_at_commit = []
    db_session.commit.side_effect = lambda: time_at_commit.append(chat.updated_at)

    await send_message_stream(
        payload=schemas.MessageSendRequest(chat_id=1, content="Hello"),
        request=SimpleNamespace(
            app=SimpleNamespace(state=SimpleNamespace(agent_checkpointer=None))
        ),
        db_session=db_session,
        current_user=SimpleNamespace(id="user"),
    )

    assert time_at_commit[0] > old_time
