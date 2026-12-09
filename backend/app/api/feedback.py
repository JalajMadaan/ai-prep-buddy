"""Feedback API: capture fairness verdicts + follow-up ratings (DPO signal, M8)."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Principal, get_current_user
from app.db.session import get_session
from app.services.feedback import FeedbackService

router = APIRouter(prefix="/v1", tags=["feedback"])


class FeedbackRequest(BaseModel):
    kind: Literal["fairness", "followup"]
    rating: str = Field(min_length=1, max_length=16)
    session_id: UUID | None = None
    turn_id: UUID | None = None
    comment: str | None = Field(default=None, max_length=2000)


@router.post("/feedback")
async def submit_feedback(
    req: FeedbackRequest,
    user: Annotated[Principal, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, str]:
    feedback = await FeedbackService(session).submit(
        user_id=user.id,
        kind=req.kind,
        rating=req.rating,
        session_id=req.session_id,
        turn_id=req.turn_id,
        comment=req.comment,
    )
    await session.commit()
    return {"id": str(feedback.id)}
