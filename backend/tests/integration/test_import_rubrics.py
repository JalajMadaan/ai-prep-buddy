"""Integration test: interview rubrics import idempotently into the DB."""

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.models import Base
from app.db.models.question import Rubric
from app.interview.rubrics import import_rubrics

TEST_DB_URL = "postgresql+asyncpg://app:app@localhost:5432/app_test"


@pytest.mark.integration
async def test_import_rubrics_idempotent() -> None:
    engine = create_async_engine(TEST_DB_URL)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
        sm = async_sessionmaker(engine, expire_on_commit=False)

        async with sm() as s:
            count = await import_rubrics(s)
        assert count == 4

        async with sm() as s:
            total = (await s.execute(select(func.count()).select_from(Rubric))).scalar_one()
        assert total == 4

        # Re-import: upsert by (name, version), so still 4.
        async with sm() as s:
            await import_rubrics(s)
        async with sm() as s:
            total = (await s.execute(select(func.count()).select_from(Rubric))).scalar_one()
        assert total == 4
    finally:
        await engine.dispose()
