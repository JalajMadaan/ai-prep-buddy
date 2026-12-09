"""Integration test (M4-T2): blind grading queue + per-grader scores + export."""

import uuid
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.errors import ValidationError
from app.db.models import Base
from app.db.models.interview_session import InterviewSession, Turn
from app.db.repositories.questions import RubricRepository
from app.db.repositories.users import UserRepository
from app.interview.rubrics import ROUND_RUBRIC
from app.services.grading import GradingService

TEST_DB_URL = "postgresql+asyncpg://app:app@localhost:5432/app_test"
ROUND = "ml_fundamentals"


async def _seed_interview(sm: Any) -> uuid.UUID:
    user_id = uuid.uuid4()
    qid = uuid.uuid4()
    async with sm() as s:
        await UserRepository(s).ensure(user_id, display_name="Tester")
        await RubricRepository(s).upsert(
            name=ROUND_RUBRIC[ROUND],
            version=1,
            dimensions=[
                {"key": "estimation", "weight": 0.5, "description": "sizes load"},
                {"key": "tradeoffs", "weight": 0.5, "description": "weighs options"},
            ],
            anchors={"1": "weak", "3": "ok", "5": "great"},
        )
        interview = InterviewSession(
            user_id=user_id,
            round=ROUND,
            persona="strict",
            planned_minutes=20,
            mode="chat",
            status="ended",
            plan=[
                {
                    "question_id": str(qid),
                    "text": "Explain attention.",
                    "required_points": ["estimation"],
                    "rubric": ROUND_RUBRIC[ROUND],
                }
            ],
        )
        s.add(interview)
        await s.flush()
        sid = interview.id
        s.add(Turn(session_id=sid, idx=0, speaker="interviewer", text_masked="Q?"))
        s.add(
            Turn(
                session_id=sid,
                idx=1,
                speaker="candidate",
                text_masked="I estimate QPS first, then weigh retriever options.",
                question_id=qid,
            )
        )
        await s.commit()
    return sid


@pytest.mark.integration
async def test_grading_queue_is_blind_and_scores_persist() -> None:
    engine = create_async_engine(TEST_DB_URL)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
        sm = async_sessionmaker(engine, expire_on_commit=False)
        sid = await _seed_interview(sm)

        # Enqueue: one item per (question x dimension) = 2 items. Idempotent.
        async with sm() as s:
            assert await GradingService(s).enqueue_session(sid) == 2
            await s.commit()
        async with sm() as s:
            assert await GradingService(s).enqueue_session(sid) == 0
            await s.commit()

        # Queue is blind: only question/dimension/segment, never a judge score.
        async with sm() as s:
            items = await GradingService(s).queue("jalaj", limit=10)
        assert len(items) == 2
        assert set(items[0].keys()) == {"id", "question", "dimension", "segment"}

        first_id = uuid.UUID(items[0]["id"])

        # Two graders score the same item; one grader scores only it.
        async with sm() as s:
            svc = GradingService(s)
            await svc.grade(first_id, "jalaj", 4)
            await svc.grade(first_id, "friend_a", 3)
            await s.commit()

        # jalaj no longer sees the graded item; friend_b sees both.
        async with sm() as s:
            assert len(await GradingService(s).queue("jalaj", limit=10)) == 1
            assert len(await GradingService(s).queue("friend_b", limit=10)) == 2

        # Invalid score rejected.
        async with sm() as s:
            with pytest.raises(ValidationError):
                await GradingService(s).grade(first_id, "jalaj", 9)

        # Stats + export reflect the two grades on one item.
        async with sm() as s:
            svc = GradingService(s)
            stats = await svc.stats()
            assert stats["items"] == 2
            assert stats["graded_items"] == 1
            assert stats["fully_graded_items"] == 1  # >= 2 graders
            export = await svc.export()
        assert len(export) == 1
        assert export[0]["grades"] == {"jalaj": 4, "friend_a": 3}
        assert export[0]["dimension"] == items[0]["dimension"]
    finally:
        await engine.dispose()
