"""Rate-limit primitives (M7-T2): token-bucket math + the atomic Lua script.

A token bucket refills at a steady rate up to a capacity; each request consumes a
token. The refill-and-consume must be **atomic** or concurrent requests race past
the limit — so the production path runs :data:`LUA_TOKEN_BUCKET` inside Redis
(one round trip, executed atomically). :func:`refill_and_consume` is the same
algorithm in pure Python: it's the spec the Lua mirrors and what the unit tests
and the fake-Redis test harness exercise.

Pure, no I/O.
"""

from __future__ import annotations

from datetime import UTC, datetime


def refill_and_consume(
    *,
    tokens: float,
    last_refill: float,
    now: float,
    capacity: float,
    refill_per_sec: float,
    cost: float = 1.0,
) -> tuple[bool, float, float]:
    """Refill the bucket to ``now`` and try to consume ``cost`` tokens.

    Returns ``(allowed, new_tokens, retry_after_seconds)``. The caller stores
    ``new_tokens`` with a timestamp of ``now``. ``retry_after`` is how long until
    enough tokens refill (0.0 when allowed).
    """
    elapsed = now - last_refill
    if elapsed < 0:
        elapsed = 0.0
    tokens = min(capacity, tokens + elapsed * refill_per_sec)
    if tokens >= cost:
        return True, tokens - cost, 0.0
    retry_after = (cost - tokens) / refill_per_sec if refill_per_sec > 0 else float("inf")
    return False, tokens, retry_after


def seconds_until_utc_midnight(now: datetime | None = None) -> int:
    """Seconds from ``now`` to the next 00:00 UTC — used as a daily quota's Retry-After."""
    now = now or datetime.now(UTC)
    tomorrow = now.date().toordinal() + 1
    midnight = datetime.fromordinal(tomorrow).replace(tzinfo=UTC)
    return max(1, int((midnight - now).total_seconds()))


# KEYS[1] = bucket key. ARGV = capacity, refill_per_sec, now, cost, ttl_seconds.
# Returns {allowed (0|1), retry_after_seconds (string, may be fractional)}.
LUA_TOKEN_BUCKET = """
local key = KEYS[1]
local capacity = tonumber(ARGV[1])
local refill = tonumber(ARGV[2])
local now = tonumber(ARGV[3])
local cost = tonumber(ARGV[4])
local ttl = tonumber(ARGV[5])
local data = redis.call('HMGET', key, 'tokens', 'ts')
local tokens = tonumber(data[1])
local ts = tonumber(data[2])
if tokens == nil then
  tokens = capacity
  ts = now
end
local elapsed = now - ts
if elapsed < 0 then elapsed = 0 end
tokens = math.min(capacity, tokens + elapsed * refill)
local allowed = 0
local retry = 0
if tokens >= cost then
  tokens = tokens - cost
  allowed = 1
else
  if refill > 0 then retry = (cost - tokens) / refill else retry = -1 end
end
redis.call('HMSET', key, 'tokens', tokens, 'ts', now)
redis.call('EXPIRE', key, ttl)
return {allowed, tostring(retry)}
"""
