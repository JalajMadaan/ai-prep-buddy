"""Integration test (M6-T4): readiness reads skill states and scores rounds."""

import uuid

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.models import Base
from app.db.models.skill import SkillState
from app.db.repositories.users import UserRepository
from app.services.readiness import ReadinessService
from app.services.rounds import round_topics

TEST_DB_URL = "postgresql+asyncpg://app:app@localhost:5432/app_test"


@pytest.mark.integration
async def test_round_readiness_reflects_skill_states() -> None:
    engine = create_async_engine(TEST_DB_URL)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
        sm = async_sessionmaker(engine, expire_on_commit=False)

        uid = uuid.uuid4()
        topics = round_topics("ml_depth")
        assert topics  # sanity: the round has topics
        async with sm() as s:
            await UserRepository(s).ensure(uid, display_name="Tester")
            # Master exactly one of the round's topics, fully and confidently.
            s.add(
                SkillState(user_id=uid, topic_id=topics[0], mastery=1.0, confidence=1.0, attempts=5)
            )
            await s.commit()

        async with sm() as s:
            result = await ReadinessService(s).for_rounds(uid, ["ml_depth"])
        r = result["ml_depth"]
        # One topic tested of many -> small but non-zero readiness; coverage = 1/total.
        assert 0.0 < r.score < 1.0
        assert r.tested == 1 and r.total == len(topics)
        assert r.gaps[0].status == "untested"  # most topics untested, ordered first
    finally:
        await engine.dispose()
