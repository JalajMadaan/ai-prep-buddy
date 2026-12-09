"""Integration test (M3-T7 AC): a chat interview with idempotent turns, driven by
the engine on the real Postgres checkpointer."""

import uuid
from typing import Any

import pytest
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.agents.interview.state import Assessment
from app.db.models import Base
from app.db.repositories.questions import QuestionRepository
from app.db.repositories.users import UserRepository
from app.services.interview import InterviewService

TEST_DB_URL = "postgresql+asyncpg://app:app@localhost:5432/app_test"
PG_CONN = TEST_DB_URL.replace("+asyncpg", "")  # psycopg wants a plain postgresql:// URL
ROUND = "ml_fundamentals"


class _FakeLLM:
    async def say(self, *, intent: str, question: str, note: str = "") -> str:
        return f"[{intent}] {question}"

    async def assess(self, *, question: str, required_points: list[str], answer: str) -> Assessment:
        return Assessment(covered=list(required_points), missing=[], quality="strong")


def _factory(_persona: str) -> Any:
    return _FakeLLM()


@pytest.mark.integration
async def test_chat_interview_with_idempotent_turns() -> None:
    engine = create_async_engine(TEST_DB_URL)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
        sm = async_sessionmaker(engine, expire_on_commit=False)
        user_id = uuid.uuid4()

        async with sm() as s:
            await UserRepository(s).ensure(user_id, display_name="Tester")
            repo = QuestionRepository(s)
            for i in range(2):
                await repo.upsert(
                    ext_key=f"iv-{i}",
                    kind="interview",
                    round=ROUND,
                    text=f"Interview question {i}?",
                    answer={"required_points": ["a", "b"]},
                    topic_ids=["llm.attention"],
                    difficulty=3,
                    status="approved",
                )
            await s.commit()

        async with AsyncPostgresSaver.from_conn_string(PG_CONN) as saver:
            await saver.setup()

            async with sm() as s:
                interview, first = await InterviewService(s, _factory, saver).create(
                    user_id=user_id, round_type=ROUND, persona="strict", planned_minutes=20
                )
                await s.commit()
                sid = interview.id
            assert first  # first question asked

            async with sm() as s:
                reply1, done1 = await InterviewService(s, _factory, saver).turn(
                    sid, text="answer one", idempotency_key="k1"
                )
                await s.commit()
            assert reply1
            assert done1 is False

            # Retry with the same key: same reply, no state advance.
            async with sm() as s:
                reply1b, _ = await InterviewService(s, _factory, saver).turn(
                    sid, text="answer one", idempotency_key="k1"
                )
                await s.commit()
            assert reply1b == reply1

            # Second (final) question -> interview ends.
            async with sm() as s:
                _, done2 = await InterviewService(s, _factory, saver).turn(
                    sid, text="answer two", idempotency_key="k2"
                )
                await s.commit()
            assert done2 is True

        # The retry added no extra candidate turn (idempotent).
        async with sm() as s:
            transcript = await InterviewService(s, _factory, None).transcript(sid)
        candidate_turns = [t for t in transcript if t["speaker"] == "candidate"]
        assert len(candidate_turns) == 2
    finally:
        await engine.dispose()
