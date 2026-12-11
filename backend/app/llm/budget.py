"""LLM budget + token-quota enforcement (M7-T3).

Accumulates spend in Redis per **user/day** and **globally/day**, plus tokens per
user/day, so a runaway user (or a bug) can't blow the free-tier budget across
replicas. The gateway calls :meth:`check` before a call (refuse when already over)
and :meth:`record` after (add the actual cost/tokens). Keys expire after the day.

Redis client injected (unit-tests use a fake); ``from_settings`` wires the real one.
Gated by ``budgets_enabled`` at the gateway, so it's inert locally/in tests.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Protocol, cast

from app.config import Settings, get_settings
from app.core.errors import BudgetExceededError, QuotaExceededError
from app.core.ratelimit import seconds_until_utc_midnight

_TTL = 2 * 24 * 3600


class _RedisLike(Protocol):
    async def get(self, name: str) -> Any: ...
    async def incrbyfloat(self, name: str, amount: float) -> Any: ...
    async def incrby(self, name: str, amount: int) -> Any: ...
    async def expire(self, name: str, seconds: int) -> Any: ...


class BudgetGuard:
    def __init__(
        self, client: _RedisLike, *, per_user_usd: float, global_usd: float, tokens_per_user: int
    ) -> None:
        self._r = client
        self._per_user = per_user_usd
        self._global = global_usd
        self._tokens = tokens_per_user

    @staticmethod
    def _day() -> str:
        return datetime.now(UTC).strftime("%Y%m%d")

    def _keys(self, user_id: str) -> tuple[str, str, str]:
        day = self._day()
        return (
            f"budget:user:{user_id}:{day}",
            f"budget:global:{day}",
            f"budget:tokens:{user_id}:{day}",
        )

    async def _getf(self, key: str) -> float:
        raw = await self._r.get(key)
        return float(raw) if raw is not None else 0.0

    async def check(self, user_id: str) -> None:
        """Raise if the user or global daily budget, or the token quota, is spent."""
        user_key, global_key, tokens_key = self._keys(user_id)
        if await self._getf(user_key) >= self._per_user:
            raise BudgetExceededError(
                "Daily budget exceeded", retry_after=seconds_until_utc_midnight()
            )
        if await self._getf(global_key) >= self._global:
            raise BudgetExceededError(
                "Service daily budget exceeded", retry_after=seconds_until_utc_midnight()
            )
        if await self._getf(tokens_key) >= self._tokens:
            raise QuotaExceededError(
                "Daily token quota exceeded", retry_after=seconds_until_utc_midnight()
            )

    async def record(self, user_id: str, cost_usd: float, tokens: int) -> None:
        """Add this call's cost + tokens to the user and global daily counters."""
        user_key, global_key, tokens_key = self._keys(user_id)
        for key, amount in ((user_key, cost_usd), (global_key, cost_usd)):
            await self._r.incrbyfloat(key, amount)
            await self._r.expire(key, _TTL)
        await self._r.incrby(tokens_key, tokens)
        await self._r.expire(tokens_key, _TTL)

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> BudgetGuard:
        settings = settings or get_settings()
        from redis.asyncio import Redis

        client = cast(_RedisLike, Redis.from_url(settings.redis_url, decode_responses=False))
        return cls(
            client,
            per_user_usd=settings.budget_usd_per_user_day,
            global_usd=settings.budget_usd_global_day,
            tokens_per_user=settings.quota_tokens_per_user_day,
        )
