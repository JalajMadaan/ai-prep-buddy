"""Human grading API (admin): a blind review queue + score submission (M4-T2)."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Principal, get_current_user
from app.db.session import get_session
from app.services.grading import GradingService

router = APIRouter(prefix="/v1/admin/grading", tags=["grading"])


class GradeRequest(BaseModel):
    grader: str = Field(min_length=1, max_length=64)
    score: int = Field(ge=1, le=5)


@router.post("/enqueue/{session_id}")
async def enqueue(
    session_id: UUID,
    _user: Annotated[Principal, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, int]:
    created = await GradingService(session).enqueue_session(session_id)
    await session.commit()
    return {"created": created}


@router.get("/queue")
async def queue(
    _user: Annotated[Principal, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
    grader: Annotated[str, Query(min_length=1, max_length=64)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> dict[str, Any]:
    items = await GradingService(session).queue(grader, limit=limit)
    return {"items": items}


@router.post("/items/{item_id}")
async def grade(
    item_id: UUID,
    req: GradeRequest,
    _user: Annotated[Principal, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, str]:
    await GradingService(session).grade(item_id, req.grader, req.score)
    await session.commit()
    return {"id": str(item_id)}


@router.get("/stats")
async def stats(
    _user: Annotated[Principal, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    return await GradingService(session).stats()


@router.get("/export")
async def export(
    _user: Annotated[Principal, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[dict[str, Any]]:
    return await GradingService(session).export()
