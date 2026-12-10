"""Integration test: persist a voice transcript so it can be scored like chat."""

import uuid
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.models import Base
from app.db.models.interview_session import InterviewSession, Turn
from app.db.repositories.users import UserRepository
from app.services.interview import InterviewService
from app.services.voice_transcript import VoiceTranscriptService, question_uuid

TEST_DB_URL = "postgresql+asyncpg://app:app@localhost:5432/app_test"

PLAN = [
    {"question_id": "q_a", "text": "Question A", "required_points": ["p1"], "rubric": "r"},
    {"question_id": "q_b", "text": "Question B", "required_points": ["p2"], "rubric": "r"},
]
TRANSCRIPT = [
    {"speaker": "interviewer", "text": "Question A"},
    {"speaker": "candidate", "text": "answer to A", "q": "q_a"},
    {"speaker": "interviewer", "text": "Question B"},
    {"speaker": "candidate", "text": "answer to B", "q": "q_b"},
]


async def _voice_session(sm: Any) -> uuid.UUID:
    user_id = uuid.uuid4()
    async with sm() as s:
        await UserRepository(s).ensure(user_id, display_name="Tester")
        session = InterviewSession(
            user_id=user_id,
            round="genai_system_design",
            persona="strict",
            planned_minutes=15,
            mode="voice",
            status="active",
            plan=[],
        )
        s.add(session)
        await s.flush()
        sid = session.id
        await s.commit()
    return sid


@pytest.mark.integration
async def test_persist_writes_plan_turns_and_marks_ended() -> None:
    engine = create_async_engine(TEST_DB_URL)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
        sm = async_sessionmaker(engine, expire_on_commit=False)
        sid = await _voice_session(sm)

        async with sm() as s:
            await VoiceTranscriptService(s).persist(sid, PLAN, TRANSCRIPT)
            await s.commit()

        async with sm() as s:
            session = await s.get(InterviewSession, sid)
            assert session is not None
            assert session.status == "ended" and session.ended_at is not None
            # Plan keys mapped to the deterministic uuid5.
            assert [p["question_id"] for p in session.plan] == [
                str(question_uuid("q_a")),
                str(question_uuid("q_b")),
            ]
            turns = (
                (await s.execute(select(Turn).where(Turn.session_id == sid).order_by(Turn.idx)))
                .scalars()
                .all()
            )
        speakers = [t.speaker for t in turns]
        assert speakers == ["interviewer", "candidate", "interviewer", "candidate"]
        # Candidate turns carry the mapped question_id; interviewer turns don't.
        assert turns[1].question_id == question_uuid("q_a")
        assert turns[3].question_id == question_uuid("q_b")
        assert turns[0].question_id is None and turns[2].question_id is None
        assert turns[1].text_masked == "answer to A"
    finally:
        await engine.dispose()


@pytest.mark.integration
async def test_persist_is_idempotent() -> None:
    engine = create_async_engine(TEST_DB_URL)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
        sm = async_sessionmaker(engine, expire_on_commit=False)
        sid = await _voice_session(sm)

        for _ in range(2):  # a re-delivered job must not duplicate turns
            async with sm() as s:
                await VoiceTranscriptService(s).persist(sid, PLAN, TRANSCRIPT)
                await s.commit()

        async with sm() as s:
            count = len(
                (await s.execute(select(Turn).where(Turn.session_id == sid))).scalars().all()
            )
        assert count == len(TRANSCRIPT)
    finally:
        await engine.dispose()


@pytest.mark.integration
async def test_create_voice_session_skips_chat_engine() -> None:
    engine = create_async_engine(TEST_DB_URL)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
        sm = async_sessionmaker(engine, expire_on_commit=False)
        user_id = uuid.uuid4()

        def _never_llm(_persona: str) -> Any:
            raise AssertionError("voice create must not build the chat engine")

        async with sm() as s:
            await UserRepository(s).ensure(user_id, display_name="Tester")
            svc = InterviewService(s, _never_llm, checkpointer=None)
            session, first = await svc.create(
                user_id=user_id,
                round_type="genai_system_design",
                persona="strict",
                planned_minutes=15,
                mode="voice",
            )
            await s.commit()
            sid = session.id
            assert first == "" and session.plan == [] and session.mode == "voice"

        async with sm() as s:
            turns = (await s.execute(select(Turn).where(Turn.session_id == sid))).scalars().all()
        assert turns == []  # no opening turn from the chat engine
    finally:
        await engine.dispose()
