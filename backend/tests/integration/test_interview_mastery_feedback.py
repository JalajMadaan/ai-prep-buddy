"""Integration tests (M3-T9): interview scores update topic mastery (once), and
the feedback endpoint persists + validates fair/unfair + follow-up ratings."""

import uuid
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.errors import ValidationError
from app.db.models import Base
from app.db.models.skill import SkillState
from app.db.repositories.questions import QuestionRepository, RubricRepository
from app.db.repositories.users import UserRepository
from app.evals.judge import DimensionScore, JudgeResult
from app.interview.rubrics import ROUND_RUBRIC
from app.services.feedback import FeedbackService
from app.services.interview_scoring import InterviewScoringService

TEST_DB_URL = "postgresql+asyncpg://app:app@localhost:5432/app_test"
ROUND = "ml_fundamentals"
TOPIC = "llm.attention"


def _ok(quote: str, transcript: str) -> bool:
    return bool(quote) and quote.lower().strip() in transcript.lower()


class _HighJudge:
    version = "judge-v1"

    async def score(self, **_: Any) -> JudgeResult:
        return JudgeResult(
            dimensions=[DimensionScore(key="estimation", score=5, rationale="r", evidence="QPS")],
            summary="great",
        )


async def _seed_scored_interview(sm: Any) -> tuple[uuid.UUID, uuid.UUID]:
    """Create user + rubric + one approved interview question + an ended session
    with one answered turn. Returns (user_id, session_id)."""
    from app.db.models.interview_session import InterviewSession, Turn

    user_id = uuid.uuid4()
    async with sm() as s:
        await UserRepository(s).ensure(user_id, display_name="Tester")
        await RubricRepository(s).upsert(
            name=ROUND_RUBRIC[ROUND],
            version=1,
            dimensions=[{"key": "estimation", "weight": 1.0, "description": "sizes load"}],
            anchors={"1": "weak", "3": "ok", "5": "great"},
        )
        question = await QuestionRepository(s).upsert(
            ext_key="iv-t9",
            kind="interview",
            round=ROUND,
            text="Explain attention.",
            answer={"required_points": ["estimation"]},
            topic_ids=[TOPIC],
            difficulty=3,
            status="approved",
        )
        qid = question.id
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
                text_masked="I estimate QPS and storage first.",
                question_id=qid,
            )
        )
        await s.commit()
    return user_id, sid


@pytest.mark.integration
async def test_scoring_updates_mastery_once() -> None:
    engine = create_async_engine(TEST_DB_URL)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
        sm = async_sessionmaker(engine, expire_on_commit=False)
        user_id, sid = await _seed_scored_interview(sm)

        async with sm() as s:
            await InterviewScoringService(s, _HighJudge(), evidence_validator=_ok).score(sid)
            await s.commit()

        async with sm() as s:
            state = await s.get(SkillState, (user_id, TOPIC))
            assert state is not None
            assert state.attempts == 1
            assert state.mastery > 0.5  # a 5/5 answer raised mastery
            first_mastery = state.mastery

        # Re-score (same judge version): report refreshes but mastery must NOT move again.
        async with sm() as s:
            await InterviewScoringService(s, _HighJudge(), evidence_validator=_ok).score(sid)
            await s.commit()
        async with sm() as s:
            state = await s.get(SkillState, (user_id, TOPIC))
            assert state is not None
            assert state.attempts == 1
            assert state.mastery == first_mastery
    finally:
        await engine.dispose()


@pytest.mark.integration
async def test_feedback_persists_and_validates() -> None:
    engine = create_async_engine(TEST_DB_URL)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
        sm = async_sessionmaker(engine, expire_on_commit=False)
        user_id = uuid.uuid4()
        async with sm() as s:
            await UserRepository(s).ensure(user_id, display_name="Tester")
            await s.commit()

        async with sm() as s:
            fb = await FeedbackService(s).submit(
                user_id=user_id, kind="fairness", rating="unfair", comment="too harsh"
            )
            await s.commit()
            assert fb.id is not None
            assert fb.rating == "unfair"

        async with sm() as s:
            with pytest.raises(ValidationError):
                await FeedbackService(s).submit(user_id=user_id, kind="fairness", rating="maybe")
            with pytest.raises(ValidationError):
                await FeedbackService(s).submit(user_id=user_id, kind="bogus", rating="up")
    finally:
        await engine.dispose()
