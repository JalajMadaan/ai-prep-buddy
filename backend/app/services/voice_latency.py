"""Voice latency store (M5-T5): a Redis rolling window behind the panel.

The voice worker pushes one latency sample per turn; the API reads the window
and computes p50/p95/p99 for the dashboard. We use a capped Redis list rather
than a Postgres table because this telemetry is *ephemeral* (a live "recent
turns" view): no schema/migration, and ``redis.asyncio`` is event-loop-safe from
the worker (unlike psycopg on Windows). Durable long-term monitoring is the
Prometheus histograms in ``core.metrics``.

The client is injected (a ``_RedisLike``) so the record/summary logic unit-tests
against a fake; ``from_settings`` wires the real ``redis.asyncio`` client.
"""

from __future__ import annotations

import json
from typing import Any, Protocol, cast

from app.config import Settings, get_settings
from app.voice.latency import TurnLatency, summarize

_KEY = "voice:latency:samples"


class _RedisLike(Protocol):
    async def lpush(self, name: str, *values: Any) -> Any: ...
    async def ltrim(self, name: str, start: int, end: int) -> Any: ...
    async def lrange(self, name: str, start: int, end: int) -> Any: ...


class VoiceLatencyStore:
    def __init__(
        self,
        client: _RedisLike,
        *,
        cap: int | None = None,
        target_seconds: float | None = None,
    ) -> None:
        settings = get_settings()
        self._r = client
        self._cap = settings.voice_latency_sample_cap if cap is None else cap
        self._target = (
            settings.voice_latency_target_seconds if target_seconds is None else target_seconds
        )

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> VoiceLatencyStore:
        from redis.asyncio import Redis

        settings = settings or get_settings()
        client = Redis.from_url(settings.redis_url, decode_responses=True)
        # redis-py's typed signatures are wider than the ops we use; the protocol
        # documents our contract and keeps the fake in tests honest.
        return cls(
            cast(_RedisLike, client),
            cap=settings.voice_latency_sample_cap,
            target_seconds=settings.voice_latency_target_seconds,
        )

    async def record(self, turn: TurnLatency) -> None:
        """Push one sample and trim to the cap (newest first)."""
        await self._r.lpush(_KEY, json.dumps(turn.to_dict()))
        await self._r.ltrim(_KEY, 0, self._cap - 1)

    async def summary(self) -> dict[str, Any]:
        """Compute the panel payload over the current window."""
        raw = await self._r.lrange(_KEY, 0, self._cap - 1)
        samples = [TurnLatency.from_dict(json.loads(item)) for item in raw]
        return summarize(samples, target_seconds=self._target)
