"""Integration test (M6-T1): resume facts persist and the profile view reads back."""

import uuid
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.models import Base
from app.db.repositories.users import UserRepository
from app.services.resume import Project, ResumeFacts, ResumeService

TEST_DB_URL = "postgresql+asyncpg://app:app@localhost:5432/app_test"


async def _user(sm: Any) -> uuid.UUID:
    user_id = uuid.uuid4()
    async with sm() as s:
        await UserRepository(s).ensure(user_id, display_name="Tester")
        await s.commit()
    return user_id


@pytest.mark.integration
async def test_mark_processing_store_and_view() -> None:
    engine = create_async_engine(TEST_DB_URL)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
        sm = async_sessionmaker(engine, expire_on_commit=False)
        uid = await _user(sm)

        # Upload recorded -> processing.
        async with sm() as s:
            await ResumeService(s).mark_processing(uid, f"{uid}/resume.pdf")
            await s.commit()
        async with sm() as s:
            view = await ResumeService(s).view(uid)
        assert view["status"] == "processing" and view["resume_facts"] == {}

        # Worker finished -> facts stored -> ready.
        facts = ResumeFacts(
            skills=["RAG", "Qdrant"],
            projects=[Project(name="Search", tech=["Qdrant"], decisions="hybrid", impact="p95 2x")],
        )
        async with sm() as s:
            await ResumeService(s).store(uid, f"{uid}/resume.pdf", facts)
            await s.commit()
        async with sm() as s:
            view = await ResumeService(s).view(uid)
        assert view["status"] == "ready"
        assert view["resume_facts"]["skills"] == ["RAG", "Qdrant"]
        assert view["resume_facts"]["projects"][0]["name"] == "Search"
    finally:
        await engine.dispose()


@pytest.mark.integration
async def test_view_empty_for_new_user() -> None:
    engine = create_async_engine(TEST_DB_URL)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
        sm = async_sessionmaker(engine, expire_on_commit=False)
        uid = await _user(sm)
        async with sm() as s:
            view = await ResumeService(s).view(uid)
        assert view == {"status": "empty", "resume_facts": {}, "target_roles": []}
    finally:
        await engine.dispose()
