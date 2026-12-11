"""Plans API (M6-T5): generate a study plan for a job and read it back with progress.

``POST /v1/plans`` builds a deterministic schedule from the user's gaps against a
job post's required topics (the LLM only words the summary). ``GET /v1/plans/{id}``
returns the plan plus live readiness, so the user sees progress vs the snapshot
taken when the plan was created.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Principal, get_current_user
from app.api.limits import enforce_rate_limit
from app.config import get_settings
from app.core.errors import NotFoundError, ValidationError
from app.db.models.job_post import JobPost
from app.db.models.plan import Plan
from app.db.session import get_session
from app.llm.gateway import Gateway
from app.services.planner import PlannerService

router = APIRouter(prefix="/v1/plans", tags=["planner"])


class PlanRequest(BaseModel):
    job_post_id: uuid.UUID
    weeks: int | None = None


def _plan_payload(plan: Plan) -> dict[str, Any]:
    return {
        "plan_id": str(plan.id),
        "job_post_id": str(plan.job_post_id) if plan.job_post_id else None,
        "weeks": plan.weeks,
        "summary": plan.summary,
        "items": plan.items,
        "readiness": plan.readiness,
    }


@router.post("", dependencies=[Depends(enforce_rate_limit)])
async def create_plan(
    body: PlanRequest,
    user: Annotated[Principal, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    settings = get_settings()
    weeks = body.weeks or settings.plan_default_weeks
    if not 1 <= weeks <= settings.plan_max_weeks:
        raise ValidationError(f"weeks must be between 1 and {settings.plan_max_weeks}")

    job = await session.get(JobPost, body.job_post_id)
    if job is None or job.user_id != user.id:
        raise NotFoundError("job post not found")

    plan = await PlannerService(session, Gateway()).create(
        user.id, job_post_id=job.id, required_topics=job.required_topics, weeks=weeks
    )
    await session.commit()
    return _plan_payload(plan)


@router.get("/{plan_id}")
async def get_plan(
    plan_id: uuid.UUID,
    user: Annotated[Principal, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    plan = await session.get(Plan, plan_id)
    if plan is None or plan.user_id != user.id:
        raise NotFoundError("plan not found")
    live = await PlannerService(session).live_readiness(user.id, plan)
    payload = _plan_payload(plan)
    payload["readiness_now"] = {"rounds": live}  # progress: compare to readiness snapshot
    return payload
