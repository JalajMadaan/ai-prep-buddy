"""Voice API (M5-T1): mint a LiveKit room-join token for a session.

A token is a capability, so we only mint one for the caller's own interview:
404 if the session doesn't exist, 403 if it isn't theirs.
"""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.ratelimit import DailyQuota
from app.api.deps import Principal, get_current_user
from app.config import get_settings
from app.core.errors import ForbiddenError, NotFoundError, QuotaExceededError
from app.core.ratelimit import seconds_until_utc_midnight
from app.db.models.interview_session import InterviewSession
from app.db.session import get_session
from app.services.voice import VoiceService
from app.services.voice_latency import VoiceLatencyStore

router = APIRouter(prefix="/v1/voice", tags=["voice"])


class TokenRequest(BaseModel):
    session_id: UUID


class TokenResponse(BaseModel):
    token: str
    url: str
    room: str
    identity: str
    ttl_seconds: int


@router.post("/token", response_model=TokenResponse)
async def token(
    req: TokenRequest,
    user: Annotated[Principal, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> TokenResponse:
    interview = await session.get(InterviewSession, req.session_id)
    if interview is None:
        raise NotFoundError(f"Interview {req.session_id} not found")
    if interview.user_id != user.id:
        raise ForbiddenError("Not your interview session")

    settings = get_settings()
    if settings.quota_enabled:
        # A voice token authorises a room-join, so this is where we meter minutes.
        quota = DailyQuota.from_settings(settings)
        used = await quota.used("voice_minutes", str(user.id))
        if used + interview.planned_minutes > settings.quota_voice_minutes_per_user_day:
            raise QuotaExceededError(
                "Daily voice-minute quota exceeded",
                retry_after=seconds_until_utc_midnight(),
            )
        await quota.add("voice_minutes", str(user.id), interview.planned_minutes)

    minted = VoiceService().mint(
        session_id=req.session_id, identity=str(user.id), display_name=user.display_name
    )
    return TokenResponse(
        token=minted.token,
        url=minted.url,
        room=minted.room,
        identity=minted.identity,
        ttl_seconds=minted.ttl_seconds,
    )


@router.get("/latency/summary")
async def latency_summary(
    _user: Annotated[Principal, Depends(get_current_user)],
) -> dict[str, Any]:
    """p50/p95/p99 end-of-speech-to-first-audio over the recent-turns window."""
    return await VoiceLatencyStore.from_settings().summary()
