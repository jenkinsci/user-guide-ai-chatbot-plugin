from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from routers.chat import get_chat_history


async def test_an_answer_that_finishes_during_the_history_read_is_still_reported():
    runs = SimpleNamespace(answering=True)
    runs.is_answering = lambda chat_id: runs.answering

    chat_result = MagicMock()
    chat_result.scalars.return_value.first.return_value = SimpleNamespace(id=5)
    count_result = MagicMock()
    count_result.scalar_one.return_value = 1
    history_result = MagicMock()
    # The history was read before the answer was saved
    history_result.scalars.return_value.all.return_value = []

    def execute(query):
        if db_session.execute.await_count == 3:
            runs.answering = False
            return history_result
        return [chat_result, count_result][db_session.execute.await_count - 1]

    db_session = AsyncMock()
    db_session.execute.side_effect = execute
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(chat_runs=runs))
    )

    response = await get_chat_history(
        5,
        request,
        limit=10,
        offset=0,
        before_id=None,
        db_session=db_session,
        current_user=SimpleNamespace(id="user"),
    )

    # Reported as running, so the client polls again and then loads the answer
    assert response.is_answering


@pytest.mark.parametrize("before_id", [None, 42])
async def test_history_query(before_id):
    runs = SimpleNamespace(is_answering=lambda chat_id: False)
    chat_result = MagicMock()
    chat_result.scalars.return_value.first.return_value = SimpleNamespace(id=5)
    count_result = MagicMock()
    count_result.scalar_one.return_value = 0
    history_result = MagicMock()
    history_result.scalars.return_value.all.return_value = []
    queries = []

    async def execute(query):
        queries.append(query)
        return [chat_result, count_result, history_result][len(queries) - 1]

    db_session = AsyncMock()
    db_session.execute.side_effect = execute
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(chat_runs=runs))
    )

    await get_chat_history(
        5,
        request,
        limit=10,
        offset=0,
        before_id=before_id,
        db_session=db_session,
        current_user=SimpleNamespace(id="user"),
    )

    # created_at can be out of order
    order_by = str(queries[2]).split("ORDER BY")[1]
    assert "qa_pairs.id DESC" in order_by
    assert "created_at" not in order_by
    assert ("qa_pairs.id < " in str(queries[2])) == (before_id is not None)
