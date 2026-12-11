"""Rate-limit dependency (M7-T2): per-user and per-IP token buckets on hot routes.

Attach ``Depends(enforce_rate_limit)`` to expensive write endpoints. It limits by
both the authenticated user id and the client IP (either exceeding its bucket
rejects), returning 429 with a ``Retry-After``. No-ops when ``rate_limit_enabled``
is false (local/tests), so no Redis is needed there.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated

from fastapi import Depends, Request

from app.adapters.ratelimit import RateLimiter
from app.api.deps import Principal, get_current_user
from app.config import get_settings
from app.core.errors import RateLimitedError


@lru_cache
def _limiter() -> RateLimiter:
    """Process-wide limiter (one Redis client). Built lazily on first use."""
    return RateLimiter.from_settings()


async def enforce_rate_limit(
    request: Request, user: Annotated[Principal, Depends(get_current_user)]
) -> None:
    settings = get_settings()
    if not settings.rate_limit_enabled:
        return
    limiter = _limiter()
    ip = request.client.host if request.client else "unknown"
    for key in (f"rl:user:{user.id}", f"rl:ip:{ip}"):
        decision = await limiter.allow(key)
        if not decision.allowed:
            raise RateLimitedError(
                "Too many requests", retry_after=max(1, int(decision.retry_after) + 1)
            )
