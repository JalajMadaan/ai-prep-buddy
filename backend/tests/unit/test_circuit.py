"""Unit tests for the LLM circuit breaker (M7-T3)."""

from __future__ import annotations

from app.llm.circuit import CircuitBreaker, CircuitBreakerRegistry


def test_opens_after_threshold_consecutive_failures() -> None:
    b = CircuitBreaker(threshold=2, cooldown=10)
    assert b.allow(0.0)
    b.record_failure(0.0)
    assert b.allow(0.0) and b.state(0.0) == "closed"  # 1 failure, still closed
    b.record_failure(0.0)
    assert not b.allow(0.0) and b.state(0.0) == "open"  # 2 -> open


def test_half_open_after_cooldown_then_success_closes() -> None:
    b = CircuitBreaker(threshold=1, cooldown=10)
    b.record_failure(0.0)
    assert not b.allow(5.0)  # still within cooldown
    assert b.allow(10.0)  # cooldown elapsed -> one trial allowed
    assert b.state(10.0) == "half_open"
    b.record_success()
    assert b.state(10.0) == "closed" and b.allow(10.0)


def test_half_open_failure_reopens() -> None:
    b = CircuitBreaker(threshold=1, cooldown=10)
    b.record_failure(0.0)
    assert b.allow(10.0)  # half-open trial
    b.record_failure(10.0)  # trial fails -> reopen at t=10
    assert not b.allow(11.0)
    assert b.allow(20.0)  # cooldown from the reopen time


def test_success_resets_consecutive_failures() -> None:
    b = CircuitBreaker(threshold=2, cooldown=10)
    b.record_failure(0.0)
    b.record_success()
    b.record_failure(0.0)
    assert b.allow(0.0)  # only 1 consecutive since the reset -> still closed


def test_registry_is_per_key() -> None:
    reg = CircuitBreakerRegistry(threshold=1, cooldown=10)
    reg.record_failure("model-a", 0.0)
    assert not reg.allow("model-a", 0.0)  # a is open
    assert reg.allow("model-b", 0.0)  # b has its own breaker
    assert reg.state("model-a", 0.0) == "open"
