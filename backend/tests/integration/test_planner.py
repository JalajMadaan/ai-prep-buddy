"""Integration test (M6-T5): a plan is built from a job and persisted/read back.

No LLM: PlannerService with gateway=None uses the deterministic summary template.
"""

import uuid

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.models import Base
from app.db.models.job_post import JobPost
from app.db.models.plan import Plan
from app.db.models.skill import SkillState
from app.db.repositories.users import UserRepository
from app.services.planner import PlannerService

TEST_DB_URL = "postgresql+asyncpg://app:app@localhost:5432/app_test"


@pytest.mark.integration
async def test_create_and_read_plan() -> None:
    engine = create_async_engine(TEST_DB_URL)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
        sm = async_sessionmaker(engine, expire_on_commit=False)

        uid = uuid.uuid4()
        required = [
            {"topic_id": "rag.chunking", "weight": 0.5},
            {"topic_id": "cml.trees_boosting", "weight": 0.5},
        ]
        async with sm() as s:
            await UserRepository(s).ensure(uid, display_name="Tester")
            # Already strong on one topic -> it should NOT be a focus topic.
            s.add(
                SkillState(
                    user_id=uid, topic_id="rag.chunking", mastery=0.9, confidence=1.0, attempts=5
                )
            )
            jp = JobPost(user_id=uid, text_masked="x", required_topics=required, seniority="mid")
            s.add(jp)
            await s.flush()
            jp_id = jp.id
            await s.commit()

        async with sm() as s:
            plan = await PlannerService(s, gateway=None).create(
                uid, job_post_id=jp_id, required_topics=required, weeks=2
            )
            await s.commit()
            plan_id = plan.id

        async with sm() as s:
            row = await s.get(Plan, plan_id)
        assert row is not None
        assert row.weeks == 2 and row.items and row.summary
        # The untested topic is scheduled for study; the strong one is not.
        study_topics = {t for it in row.items if it["kind"] == "study" for t in it["topic_ids"]}
        assert "cml.trees_boosting" in study_topics
        assert "rag.chunking" not in study_topics
        assert "job" in row.readiness and "rounds" in row.readiness
    finally:
        await engine.dispose()
