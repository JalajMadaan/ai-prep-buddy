"""Quality panel API (M4-T9): online monitoring signals for the dashboard."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Principal, get_current_user
from app.db.session import get_session
from app.services.quality import QualityService

router = APIRouter(prefix="/v1/quality", tags=["quality"])


@router.get("/summary")
async def summary(
    _user: Annotated[Principal, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
    days: Annotated[int, Query(ge=1, le=90)] = 7,
) -> dict[str, Any]:
    return await QualityService(session).summary(days=days)
