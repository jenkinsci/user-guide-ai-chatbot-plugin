import asyncio
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

os.environ.setdefault("POSTGRES_URL", "postgresql+asyncpg://user:pass@localhost/test")

import schemas  # noqa: E402
from routers.message import edit_message, retry_message  # noqa: E402
from services.runs import ChatRuns  # noqa: E402

CHAT_ID = 5


@pytest.mark.parametrize("action", ["edit", "retry"])
async def test_a_stale_request_does_not_stop_the_answer_that_replaced_the_turn(action):
    runs = ChatRuns()
    outcome = {}

    async def replacement_answer(run):
        outcome["stopped"] = await run.run_agent(lambda: asyncio.sleep(10))

    runs.start(CHAT_ID, 101, replacement_answer)
    await asyncio.sleep(0)

    target = SimpleNamespace(
        id=100,
        chat_id=CHAT_ID,
        chat=SimpleNamespace(user_id="user"),
        deleted_at=None,
        created_at=None,
        question=SimpleNamespace(content="question"),
    )
    result = MagicMock()
    result.scalars.return_value.first.return_value = target
    db_session = AsyncMock()
    db_session.execute.return_value = result

    async def refresh(entity):
        # Another tab's edit already removed this turn and started its answer
        entity.deleted_at = "earlier"

    db_session.refresh.side_effect = refresh
    request = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(agent_checkpointer=AsyncMock(), chat_runs=runs)
        )
    )
    user = SimpleNamespace(id="user")

    with pytest.raises(HTTPException) as error:
        if action == "edit":
            await edit_message(
                100,
                schemas.MessageEditRequest(new_content="edited"),
                request,
                db_session,
                user,
            )
        else:
            await retry_message(100, request, db_session, user)

    assert error.value.status_code == 404
    assert runs.is_answering(CHAT_ID)
    assert "stopped" not in outcome

    await runs.stop(CHAT_ID)
