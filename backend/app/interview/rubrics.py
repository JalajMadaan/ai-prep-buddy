"""Load the interview round-type rubrics into the DB (reuses the bank YAML specs)."""

from __future__ import annotations

import asyncio
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger, setup_logging
from app.db.repositories.questions import RubricRepository
from app.db.session import get_sessionmaker
from app.quiz.bank import load_bank

logger = get_logger("interview.rubrics")

# backend/app/interview/rubrics.py -> parents[3] is the repo root.
_REPO_ROOT = Path(__file__).resolve().parents[3]
RUBRICS_FILE = _REPO_ROOT / "content" / "rubrics" / "interview.yaml"

# Round type -> rubric name (used by the session planner + judge in later tickets).
ROUND_RUBRIC: dict[str, str] = {
    "genai_system_design": "interview_genai_system_design",
    "ml_fundamentals": "interview_ml_fundamentals",
    "project_deep_dive": "interview_project_deep_dive",
    "behavioural": "interview_behavioural",
}


async def import_rubrics(session: AsyncSession, path: Path = RUBRICS_FILE) -> int:
    bank = load_bank(path)
    repo = RubricRepository(session)
    for spec in bank.rubrics:
        await repo.upsert(
            name=spec.name,
            version=spec.version,
            dimensions=[d.model_dump() for d in spec.dimensions],
            anchors=spec.anchors,
        )
    await session.commit()
    logger.info("rubrics_imported", count=len(bank.rubrics))
    return len(bank.rubrics)


async def main() -> None:
    setup_logging()
    async with get_sessionmaker()() as session:
        await import_rubrics(session)


if __name__ == "__main__":
    asyncio.run(main())
