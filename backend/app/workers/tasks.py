"""arq task bodies. Thin wrappers that open a DB session and call a service."""

from __future__ import annotations

import uuid
from functools import lru_cache
from typing import Any

from app.core.logging import get_logger
from app.db.session import get_sessionmaker
from app.evals.judge import Judge
from app.llm.gateway import Gateway
from app.services.interview_scoring import InterviewScoringService
from app.services.study import StudyService, build_study_service

logger = get_logger("workers.tasks")


@lru_cache
def _study() -> StudyService:
    # Built once per worker process (loads the reranker model); reused per task.
    return build_study_service()


def _scoring_service(session: Any) -> InterviewScoringService:
    study = _study()

    async def model_answer(question: str) -> str:
        parts: list[str] = []
        async for kind, data in study.ask(question, style="interview"):
            if kind == "token":
                parts.append(str(data.get("text", "")))
        return "".join(parts)

    return InterviewScoringService(session, Judge(Gateway()), model_answer_fn=model_answer)


async def score_session(ctx: dict[str, Any], session_id: str) -> str:
    """Score a finished interview and persist its report (idempotent)."""
    sid = uuid.UUID(session_id)
    async with get_sessionmaker()() as session:
        report = await _scoring_service(session).score(sid)
        await session.commit()
        report_id = str(report.id)
        overall = report.overall
    logger.info("interview_scored", session_id=session_id, overall=overall)
    return report_id
