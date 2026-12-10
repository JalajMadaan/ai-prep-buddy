"""Integration test (M4-T9): deterministic review sampling + the quality panel."""

import uuid
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.models import Base
from app.db.models.feedback import Feedback
from app.db.models.interview_report import InterviewReport
from app.db.models.interview_session import InterviewSession, Turn
from app.db.repositories.questions import RubricRepository
from app.db.repositories.users import UserRepository
from app.interview.rubrics import ROUND_RUBRIC
from app.services.quality import QualityService

TEST_DB_URL = "postgresql+asyncpg://app:app@localhost:5432/app_test"
ROUND = "ml_fundamentals"


async def _seed(sm: Any) -> tuple[uuid.UUID, uuid.UUID]:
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
            status="scored",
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
                text_masked="I estimate QPS, then weigh retriever options.",
                question_id=qid,
            )
        )
        s.add(InterviewReport(session_id=sid, judge_version="judge-v1", overall=4.0, summary="ok"))
        # Feedback: 2 fair / 1 unfair; follow-up 1 down (bad) / 2 up.
        for rating in ("fair", "fair", "unfair"):
            s.add(Feedback(user_id=user_id, session_id=sid, kind="fairness", rating=rating))
        for rating in ("down", "up", "up"):
            s.add(Feedback(user_id=user_id, session_id=sid, kind="followup", rating=rating))
        await s.commit()
    return sid, user_id


@pytest.mark.integration
async def test_summary_and_deterministic_sampling() -> None:
    engine = create_async_engine(TEST_DB_URL)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
        sm = async_sessionmaker(engine, expire_on_commit=False)
        sid, _user_id = await _seed(sm)

        # rate=0 -> never sampled; rate=1 -> always sampled (2 dims => 2 items). Idempotent.
        async with sm() as s:
            q = QualityService(s)
            assert await q.sample_into_review(sid, rate=0.0) == 0
            assert await q.sample_into_review(sid, rate=1.0) == 2
            await s.commit()
        async with sm() as s:
            assert await QualityService(s).sample_into_review(sid, rate=1.0) == 0  # idempotent
            await s.commit()

        async with sm() as s:
            summary = await QualityService(s).summary(days=7)
        assert summary["feedback"]["fairness_total"] == 3
        assert summary["feedback"]["fair_rate"] == pytest.approx(0.667, abs=0.001)
        assert summary["feedback"]["followup_total"] == 3
        assert summary["feedback"]["followup_bad_rate"] == pytest.approx(0.333, abs=0.001)
        assert summary["judge"]["reports"] == 1
        assert summary["judge"]["mean_overall"] == pytest.approx(4.0)
        assert summary["review_queue"]["items"] == 2
        assert summary["review_queue"]["backlog"] == 2  # enqueued, not yet graded
    finally:
        await engine.dispose()
