"""Unit tests for the token-bucket limiter + daily quota (M7-T2)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.adapters import ratelimit as ratelimit_mod
from app.adapters.ratelimit import DailyQuota, RateLimiter
from app.core.ratelimit import refill_and_consume, seconds_until_utc_midnight

# ---- pure token bucket ----


def test_full_bucket_allows() -> None:
    allowed, tokens, retry = refill_and_consume(
        tokens=3, last_refill=100.0, now=100.0, capacity=3, refill_per_sec=0.05
    )
    assert allowed and tokens == 2 and retry == 0.0


def test_empty_bucket_denies_with_retry_after() -> None:
    allowed, tokens, retry = refill_and_consume(
        tokens=0.0, last_refill=100.0, now=100.0, capacity=3, refill_per_sec=0.05
    )
    assert not allowed and tokens == 0.0
    assert retry == pytest.approx(20.0)  # 1 token at 0.05/s


def test_refill_is_capped_and_time_based() -> None:
    # 10s at 0.05/s = 0.5 tokens added on top of 0 -> still < 1, denied.
    allowed, tokens, _ = refill_and_consume(
        tokens=0.0, last_refill=100.0, now=110.0, capacity=3, refill_per_sec=0.05
    )
    assert not allowed and tokens == pytest.approx(0.5)
    # Way in the future -> refills but never past capacity.
    allowed2, tokens2, _ = refill_and_consume(
        tokens=0.0, last_refill=100.0, now=10_000.0, capacity=3, refill_per_sec=0.05
    )
    assert allowed2 and tokens2 == pytest.approx(2.0)  # capped at 3, minus 1 consumed


def test_zero_refill_rate_is_infinite_wait() -> None:
    allowed, _, retry = refill_and_consume(
        tokens=0.0, last_refill=0.0, now=0.0, capacity=1, refill_per_sec=0.0
    )
    assert not allowed and retry == float("inf")


def test_seconds_until_midnight_in_range() -> None:
    assert 1 <= seconds_until_utc_midnight() <= 86_400


# ---- fake Redis applying the same algorithm ----


class _FakeRedis:
    def __init__(self) -> None:
        self.buckets: dict[str, tuple[float, float]] = {}
        self.counters: dict[str, int] = {}
        self.expires: dict[str, int] = {}

    async def eval(self, script: str, numkeys: int, *args: Any) -> Any:
        key = args[0]
        capacity, refill, now, cost = (
            float(args[1]),
            float(args[2]),
            float(args[3]),
            float(args[4]),
        )
        tokens, ts = self.buckets.get(key, (capacity, now))
        allowed, new_tokens, retry = refill_and_consume(
            tokens=tokens,
            last_refill=ts,
            now=now,
            capacity=capacity,
            refill_per_sec=refill,
            cost=cost,
        )
        self.buckets[key] = (new_tokens, now)
        return [1 if allowed else 0, str(retry)]

    async def get(self, name: str) -> Any:
        v = self.counters.get(name)
        return str(v).encode() if v is not None else None

    async def incrby(self, name: str, amount: int) -> Any:
        self.counters[name] = self.counters.get(name, 0) + amount
        return self.counters[name]

    async def expire(self, name: str, seconds: int) -> Any:
        self.expires[name] = seconds
        return True


async def test_rate_limiter_depletes_then_refills(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = {"t": 1000.0}
    monkeypatch.setattr(ratelimit_mod.time, "time", lambda: clock["t"])
    limiter = RateLimiter.per_minute(_FakeRedis(), limit=3)  # capacity 3, 0.05 tokens/s

    for _ in range(3):
        assert (await limiter.allow("k")).allowed
    denied = await limiter.allow("k")
    assert not denied.allowed and denied.retry_after == pytest.approx(20.0, abs=1.0)

    clock["t"] += 21  # enough to refill ~1 token
    assert (await limiter.allow("k")).allowed


async def test_rate_limiter_is_per_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ratelimit_mod.time, "time", lambda: 1000.0)
    limiter = RateLimiter.per_minute(_FakeRedis(), limit=1)
    assert (await limiter.allow("user:a")).allowed
    assert not (await limiter.allow("user:a")).allowed
    assert (await limiter.allow("user:b")).allowed  # a different key has its own bucket


async def test_daily_quota_counts_and_sets_expiry() -> None:
    fake = _FakeRedis()
    quota = DailyQuota(fake)
    assert await quota.used("voice_minutes", "u1") == 0
    assert await quota.add("voice_minutes", "u1", 20) == 20
    assert await quota.used("voice_minutes", "u1") == 25 - 5  # 20
    assert await quota.add("voice_minutes", "u1", 5) == 25
    assert any(v > 0 for v in fake.expires.values())  # TTL set so it self-cleans


# ---- the dependency ----


async def test_enforce_rate_limit_noops_when_disabled() -> None:
    from app.api.limits import enforce_rate_limit

    request = SimpleNamespace(client=SimpleNamespace(host="1.2.3.4"))
    principal = SimpleNamespace(id="u1", display_name="x")
    # rate_limit_enabled defaults False -> returns without touching Redis.
    assert await enforce_rate_limit(request, principal) is None  # type: ignore[arg-type]


async def test_enforce_rate_limit_raises_when_bucket_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.api import limits
    from app.core.errors import RateLimitedError

    settings = limits.get_settings()
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    limiter = RateLimiter.per_minute(_FakeRedis(), limit=1)  # one shared instance (keeps state)
    monkeypatch.setattr(limits, "_limiter", lambda: limiter)

    request = SimpleNamespace(client=SimpleNamespace(host="1.2.3.4"))
    principal = SimpleNamespace(id="u1", display_name="x")
    await limits.enforce_rate_limit(request, principal)  # type: ignore[arg-type]  # first ok
    with pytest.raises(RateLimitedError):
        await limits.enforce_rate_limit(request, principal)  # type: ignore[arg-type]  # second denied
