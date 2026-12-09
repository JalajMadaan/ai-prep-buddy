"""Integration test (M3-T8 AC): score a transcript, re-run idempotently, and
flag a fabricated evidence quote. Uses a fake judge; real Postgres + JSONB."""

import uuid
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.models import Base
from app.db.models.interview_report import InterviewReport
from app.db.models.interview_session import InterviewSession, Turn
from app.db.repositories.questions import RubricRepository
from app.db.repositories.users import UserRepository
from app.evals.judge import DimensionScore, JudgeResult
from app.interview.rubrics import ROUND_RUBRIC
from app.services.interview_scoring import InterviewScoringService

TEST_DB_URL = "postgresql+asyncpg://app:app@localhost:5432/app_test"
ROUND = "ml_fundamentals"
ANSWER = "I would estimate QPS first, then pick a hybrid retriever with reranking."


def _substring_validator(quote: str, transcript: str) -> bool:
    # Reference stand-in for the [YOU-WRITE] evidence_is_valid.
    return bool(quote) and quote.lower().strip() in transcript.lower()


class _FakeJudge:
    version = "judge-v1"

    async def score(self, **_: Any) -> JudgeResult:
        return JudgeResult(
            dimensions=[
                # evidence present in the answer -> should verify True
                DimensionScore(key="estimation", score=4, rationale="r", evidence="estimate QPS"),
                # fabricated quote -> should verify False
                DimensionScore(
                    key="tradeoffs", score=2, rationale="r", evidence="I used a graph database"
                ),
            ],
            summary="decent",
        )


@pytest.mark.integration
async def test_score_is_idempotent_and_flags_fabricated_evidence() -> None:
    engine = create_async_engine(TEST_DB_URL)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
        sm = async_sessionmaker(engine, expire_on_commit=False)
        user_id = uuid.uuid4()
        qid = uuid.uuid4()

        async with sm() as s:
            await UserRepository(s).ensure(user_id, display_name="Tester")
            await RubricRepository(s).upsert(
                name=ROUND_RUBRIC[ROUND],
                version=1,
                dimensions=[
                    {"key": "estimation", "weight": 0.5, "description": "sizes the load"},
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
                        "text": "Design a retriever.",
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
                    text_masked=ANSWER,
                    question_id=qid,
                )
            )
            await s.commit()

        def _score_service(s: Any) -> InterviewScoringService:
            return InterviewScoringService(s, _FakeJudge(), evidence_validator=_substring_validator)

        async with sm() as s:
            report = await _score_service(s).score(sid)
            await s.commit()

        assert report.overall == 3.0  # (4*.5 + 2*.5)
        assert report.weakest_dimension == "tradeoffs"
        dims = {d["key"]: d for d in report.questions[0]["dimensions"]}
        assert dims["estimation"]["evidence_valid"] is True
        assert dims["tradeoffs"]["evidence_valid"] is False

        # Interview marked scored.
        async with sm() as s:
            refreshed = await s.get(InterviewSession, sid)
            assert refreshed is not None
            assert refreshed.status == "scored"

        # Re-run: upsert, not duplicate.
        async with sm() as s:
            await _score_service(s).score(sid)
            await s.commit()
        async with sm() as s:
            count = await s.execute(
                select(func.count())
                .select_from(InterviewReport)
                .where(InterviewReport.session_id == sid)
            )
            assert count.scalar_one() == 1
    finally:
        await engine.dispose()
