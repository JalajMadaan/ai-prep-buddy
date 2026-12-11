"""Circuit breaker for LLM providers (M7-T3).

A breaker guards each model: if it fails repeatedly we stop sending traffic to it
for a cooldown (fail fast, fall back to the next model) rather than hammering a
dead provider and stalling every request on timeouts.

States:
- **closed** — normal; count consecutive failures. At ``threshold`` → open.
- **open** — for ``cooldown`` seconds, skip the model entirely.
- **half-open** — after cooldown, allow ONE trial; success closes it, failure
  reopens it (so a still-broken provider isn't flooded).

Pure and time-injected (the caller passes a monotonic ``now``), so it unit-tests
without sleeping. State is per-process — each replica tracks its own view of
provider health, which is what we want (instant, no shared round trip).
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class CircuitBreaker:
    threshold: int
    cooldown: float
    failures: int = 0
    opened_at: float | None = None
    half_open: bool = False

    def allow(self, now: float) -> bool:
        """Should we attempt the model now? (Moves open→half-open after cooldown.)"""
        if self.opened_at is None:
            return True
        if now - self.opened_at >= self.cooldown:
            self.half_open = True  # let one trial through
            return True
        return False

    def record_success(self) -> None:
        self.failures = 0
        self.opened_at = None
        self.half_open = False

    def record_failure(self, now: float) -> None:
        if self.half_open:  # the trial failed → straight back to open
            self.opened_at = now
            self.half_open = False
            return
        self.failures += 1
        if self.failures >= self.threshold:
            self.opened_at = now

    def state(self, now: float) -> str:
        if self.opened_at is None:
            return "closed"
        if now - self.opened_at >= self.cooldown:
            return "half_open"
        return "open"


@dataclass
class CircuitBreakerRegistry:
    """One :class:`CircuitBreaker` per model key."""

    threshold: int
    cooldown: float
    _breakers: dict[str, CircuitBreaker] = field(default_factory=dict)

    def get(self, key: str) -> CircuitBreaker:
        breaker = self._breakers.get(key)
        if breaker is None:
            breaker = CircuitBreaker(threshold=self.threshold, cooldown=self.cooldown)
            self._breakers[key] = breaker
        return breaker

    def allow(self, key: str, now: float) -> bool:
        return self.get(key).allow(now)

    def record_success(self, key: str) -> None:
        self.get(key).record_success()

    def record_failure(self, key: str, now: float) -> None:
        self.get(key).record_failure(now)

    def state(self, key: str, now: float) -> str:
        return self.get(key).state(now)
