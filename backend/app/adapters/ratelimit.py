"""Redis-backed rate limiter + daily quota (M7-T2).

``RateLimiter`` runs the atomic token-bucket Lua (:data:`app.core.ratelimit.LUA_TOKEN_BUCKET`)
so concurrent requests can't race past the limit. ``DailyQuota`` is a per-user,
per-UTC-day counter (INCRBY + EXPIRE) used for voice-minute (now) and token (T3)
caps. The Redis client is injected (a ``_RedisLike``) so both unit-test against a
fake; ``from_settings`` wires the real ``redis.asyncio`` client.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol, cast

from app.config import Settings, get_settings
from app.core.ratelimit import LUA_TOKEN_BUCKET


class _RedisLike(Protocol):
    async def eval(self, script: str, numkeys: int, *keys_and_args: Any) -> Any: ...
    async def get(self, name: str) -> Any: ...
    async def incrby(self, name: str, amount: int) -> Any: ...
    async def expire(self, name: str, seconds: int) -> Any: ...


@dataclass(frozen=True)
class Decision:
    allowed: bool
    retry_after: float  # seconds until a token frees up (0.0 when allowed)


class RateLimiter:
    """Token-bucket limiter: ``capacity`` tokens, refilling ``refill_per_sec``."""

    def __init__(
        self, client: _RedisLike, *, capacity: float, refill_per_sec: float, ttl_seconds: int
    ) -> None:
        self._r = client
        self._capacity = capacity
        self._refill = refill_per_sec
        self._ttl = ttl_seconds

    async def allow(self, key: str, *, cost: float = 1.0) -> Decision:
        now = time.time()
        res = await self._r.eval(
            LUA_TOKEN_BUCKET, 1, key, self._capacity, self._refill, now, cost, self._ttl
        )
        allowed = bool(int(res[0]))
        retry = res[1]
        retry_after = float(retry.decode() if isinstance(retry, bytes) else retry)
        return Decision(allowed=allowed, retry_after=max(0.0, retry_after))

    @classmethod
    def per_minute(cls, client: _RedisLike, limit: int) -> RateLimiter:
        """A limiter of ``limit`` requests/minute (burst up to ``limit``)."""
        return cls(client, capacity=limit, refill_per_sec=limit / 60.0, ttl_seconds=120)

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> RateLimiter:
        settings = settings or get_settings()
        return cls.per_minute(_redis(settings), settings.rate_limit_per_min)


class DailyQuota:
    """Per-user, per-UTC-day usage counter (e.g. voice minutes, tokens)."""

    def __init__(self, client: _RedisLike) -> None:
        self._r = client

    @staticmethod
    def _key(kind: str, user_id: str, *, day: str | None = None) -> str:
        day = day or datetime.now(UTC).strftime("%Y%m%d")
        return f"quota:{kind}:{user_id}:{day}"

    async def used(self, kind: str, user_id: str) -> int:
        raw = await self._r.get(self._key(kind, user_id))
        return int(raw) if raw is not None else 0

    async def add(self, kind: str, user_id: str, amount: int) -> int:
        key = self._key(kind, user_id)
        total = int(await self._r.incrby(key, amount))
        await self._r.expire(key, 2 * 24 * 3600)  # self-clean after the day passes
        return total

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> DailyQuota:
        return cls(_redis(settings or get_settings()))


def _redis(settings: Settings) -> _RedisLike:
    from redis.asyncio import Redis

    return cast(_RedisLike, Redis.from_url(settings.redis_url, decode_responses=False))
