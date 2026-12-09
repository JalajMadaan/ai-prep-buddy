"""Integration test (M4-T7): persist eval_runs rows and fetch the last main run."""

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.models import Base
from app.db.repositories.eval_runs import EvalRunRepository

TEST_DB_URL = "postgresql+asyncpg://app:app@localhost:5432/app_test"


@pytest.mark.integration
async def test_eval_runs_persist_and_latest_filters_by_suite_and_ref() -> None:
    engine = create_async_engine(TEST_DB_URL)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
        sm = async_sessionmaker(engine, expire_on_commit=False)

        async with sm() as s:
            repo = EvalRunRepository(s)
            repo.insert(suite="ragas", git_sha="a", git_ref="main", metrics={"f": 0.70})
            repo.insert(suite="ragas", git_sha="b", git_ref="feature-x", metrics={"f": 0.60})
            repo.insert(
                suite="ragas",
                git_sha="c",
                git_ref="main",
                dataset_version="rag_golden@5",
                prompt_versions={"study_answer/concise": 1},
                models={"judge": "groq/x"},
                metrics={"f": 0.90},
                report_blob_key="ragas_run_x.md",
            )
            repo.insert(suite="retrieval", git_sha="d", git_ref="main", metrics={"mrr": 0.5})
            await s.commit()

        # Newest main run for ragas is the UUIDv7-latest one (sha "c"), JSONB intact.
        async with sm() as s:
            repo = EvalRunRepository(s)
            latest_main = await repo.latest("ragas", git_ref="main")
            assert latest_main is not None
            assert latest_main.git_sha == "c"
            assert latest_main.metrics == {"f": 0.90}
            assert latest_main.prompt_versions == {"study_answer/concise": 1}

            # Ignoring the ref returns the same newest ragas row regardless of branch.
            any_latest = await repo.latest("ragas")
            assert any_latest is not None and any_latest.git_sha == "c"

            # A suite with no main run yet.
            assert await repo.latest("sim", git_ref="main") is None
    finally:
        await engine.dispose()
