"""Skills API: the current user's mastery per topic + per-round readiness.

``GET /v1/skills`` backs the skill-map view (topics + a readiness score per round).
``GET /v1/readiness`` returns the full gap breakdown for one round or a job post —
strong / weak / untested topics — used by the planner and the gap-analysis view.
"""

from __future__ import annotations

import uuid
from dataclasses import asdict
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Principal, get_current_user
from app.core.errors import NotFoundError, ValidationError
from app.db.models.job_post import JobPost
from app.db.models.skill import SkillState
from app.db.session import get_session
from app.services.readiness import Readiness, ReadinessService
from app.services.rounds import load_rounds, rounds_for_role

router = APIRouter(prefix="/v1", tags=["skills"])


@router.get("/skills")
async def get_skills(
    user: Annotated[Principal, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    rows = await session.execute(
        select(SkillState).where(SkillState.user_id == user.id).order_by(SkillState.mastery)
    )
    topics = [
        {
            "topic_id": s.topic_id,
            "mastery": round(s.mastery, 3),
            "confidence": round(s.confidence, 3),
            "attempts": s.attempts,
        }
        for s in rows.scalars().all()
    ]
    readiness = await ReadinessService(session).for_rounds(user.id)
    return {
        "topics": topics,
        "readiness": {rid: r.score for rid, r in readiness.items()},
    }


def _readiness_payload(r: Readiness) -> dict[str, Any]:
    return {
        "score": r.score,
        "coverage": r.coverage,
        "tested": r.tested,
        "total": r.total,
        "gaps": [asdict(g) for g in r.gaps],
    }


@router.get("/readiness")
async def get_readiness(
    user: Annotated[Principal, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
    round_id: Annotated[str | None, Query()] = None,
    role: Annotated[str | None, Query()] = None,
    job_post_id: Annotated[uuid.UUID | None, Query()] = None,
) -> dict[str, Any]:
    """Gap breakdown for a round, a role's rounds, or a job post's required topics."""
    service = ReadinessService(session)

    if job_post_id is not None:
        jp = await session.get(JobPost, job_post_id)
        if jp is None or jp.user_id != user.id:
            raise NotFoundError("job post not found")
        weights = {t["topic_id"]: float(t["weight"]) for t in jp.required_topics}
        job_result = await service.for_topics(user.id, weights)
        return {"job_post_id": str(job_post_id), "readiness": _readiness_payload(job_result)}

    if round_id is not None:
        if round_id not in load_rounds():
            raise ValidationError(f"unknown round: {round_id}")
        one = await service.for_rounds(user.id, [round_id])
        return {"rounds": {rid: _readiness_payload(r) for rid, r in one.items()}}

    round_ids = list(rounds_for_role(role)) if role else None
    results = await service.for_rounds(user.id, round_ids)
    return {"rounds": {rid: _readiness_payload(r) for rid, r in results.items()}}
