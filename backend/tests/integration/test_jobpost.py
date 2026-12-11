"""Integration test (M6-T3): a job post persists and reads back with mapped topics.

Uses fake gateway + mapper (no live LLM/embeddings) to exercise the DB write path.
"""

import uuid
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.models import Base
from app.db.models.job_post import JobPost
from app.db.repositories.users import UserRepository
from app.services.injection import _InjectionCheck
from app.services.jobpost import ExtractedJobPost, ExtractedSkill, JobPostService
from app.services.taxonomy import MappedTopic

TEST_DB_URL = "postgresql+asyncpg://app:app@localhost:5432/app_test"


class _FakeGateway:
    def __init__(self, extracted: ExtractedJobPost) -> None:
        self._extracted = extracted

    async def structured(self, messages: Any, schema: Any, *, alias: str) -> Any:
        if schema is _InjectionCheck:
            return _InjectionCheck(injected=False)
        return self._extracted


class _FakeMapper:
    def __init__(self, results: list[MappedTopic]) -> None:
        self._results = results

    def map_phrases(self, phrases: list[str]) -> list[MappedTopic]:
        return self._results


@pytest.mark.integration
async def test_create_persists_job_post() -> None:
    engine = create_async_engine(TEST_DB_URL)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
        sm = async_sessionmaker(engine, expire_on_commit=False)

        uid = uuid.uuid4()
        async with sm() as s:
            await UserRepository(s).ensure(uid, display_name="Tester")
            await s.commit()

        extracted = ExtractedJobPost(
            skills=[ExtractedSkill(name="RAG", topic_id="rag.chunking")],
            seniority="senior",
            industry="finance",
        )
        async with sm() as s:
            svc = JobPostService(s, _FakeGateway(extracted), mapper=_FakeMapper([]))  # type: ignore[arg-type]
            jp = await svc.create(
                uid, company="Acme", title="AI Engineer", text="Build RAG. a@b.com"
            )
            await s.commit()
            jp_id = jp.id

        async with sm() as s:
            row = (await s.execute(select(JobPost).where(JobPost.id == jp_id))).scalar_one()
        assert row.seniority == "senior"
        assert row.industry == "finance"
        assert row.required_topics == [{"topic_id": "rag.chunking", "weight": 1.0}]
        assert "a@b.com" not in row.text_masked and "[EMAIL]" in row.text_masked  # masked at rest
    finally:
        await engine.dispose()
