from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import models
from routers.message import get_legacy_questions


async def test_only_the_given_turns_sent_before_tagging_are_returned():
    engine = create_engine("sqlite://")
    tables = [models.QAPairEntity.__table__, models.QuestionEntity.__table__]
    models.Base.metadata.create_all(engine, tables=tables)

    with Session(engine) as session:
        for qa_pair_id, runs_tagged in [(1, False), (2, False), (3, True)]:
            session.add(
                models.QAPairEntity(id=qa_pair_id, chat_id=5, runs_tagged=runs_tagged)
            )
            session.add(
                models.QuestionEntity(qa_pair_id=qa_pair_id, content=f"q{qa_pair_id}")
            )
        session.commit()

        async def execute(query):
            return session.execute(query)

        questions = await get_legacy_questions(SimpleNamespace(execute=execute), [2, 3])

    assert questions == {2: "q2"}
