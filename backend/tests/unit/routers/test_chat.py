import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

from sqlalchemy.dialects import postgresql

from routers.chat import get_my_chats


class _ScalarResult:
    def __init__(self, items, total):
        self._items = items
        self._total = total

    def scalar_one(self):
        return self._total

    def scalars(self):
        return self

    def all(self):
        return list(self._items)


class _RecordingSession:
    def __init__(self, items):
        self._items = items
        self.statements = []

    async def execute(self, statement):
        self.statements.append(statement)
        if len(self.statements) == 1:
            return _ScalarResult([], len(self._items))
        return _ScalarResult(self._items, len(self._items))


def test_get_my_chats_orders_by_updated_at_desc_then_id_desc():
    same_ts = datetime(2026, 12, 31, 12, 0, 0, tzinfo=timezone.utc)
    rows = [
        SimpleNamespace(
            id=5,
            user_id="alice",
            title="Chat 5",
            created_at=same_ts,
            updated_at=same_ts,
        ),
        SimpleNamespace(
            id=4,
            user_id="alice",
            title="Chat 4",
            created_at=same_ts,
            updated_at=same_ts,
        ),
    ]
    session = _RecordingSession(rows)
    user = SimpleNamespace(id="alice")

    response = asyncio.run(
        get_my_chats(limit=20, offset=0, db_session=session, current_user=user)
    )

    assert len(session.statements) == 2
    compiled_sql = str(
        session.statements[1].compile(dialect=postgresql.dialect())
    ).lower()
    assert "order by chats.updated_at desc, chats.id desc" in compiled_sql
    assert [item.id for item in response.items] == [5, 4]
    assert response.total_items == 2
    assert response.limit == 20
    assert response.offset == 0
