"""Job-post API (M6-T3): paste a job description, get mapped taxonomy topics.

Synchronous (one LLM call + a small embedding step): returns
``{id, required_topics, seniority}`` directly. The embedding runs off the event
loop inside the service. The job post is masked before anything persists.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Principal, get_current_user
from app.api.limits import enforce_rate_limit
from app.core.errors import ValidationError
from app.db.repositories.users import UserRepository
from app.db.session import get_session
from app.llm.gateway import Gateway
from app.services.jobpost import JobPostService

router = APIRouter(prefix="/v1/job-posts", tags=["planner"])

_MAX_CHARS = 20_000  # a generous ceiling for a pasted job description


class JobPostRequest(BaseModel):
    text: str
    company: str | None = None
    title: str | None = None


@router.post("", dependencies=[Depends(enforce_rate_limit)])
async def create_job_post(
    body: JobPostRequest,
    user: Annotated[Principal, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    text = body.text.strip()
    if not text:
        raise ValidationError("empty job post")
    if len(text) > _MAX_CHARS:
        raise ValidationError("job post too large (max 20000 chars)")

    await UserRepository(session).ensure(user.id, display_name=user.display_name)
    job_post = await JobPostService(session, Gateway()).create(
        user.id, company=body.company, title=body.title, text=text
    )
    await session.commit()
    return {
        "id": str(job_post.id),
        "required_topics": job_post.required_topics,
        "seniority": job_post.seniority,
        "industry": job_post.industry,
    }
