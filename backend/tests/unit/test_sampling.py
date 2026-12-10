"""Tests for deterministic sampling (app/core/sampling.py)."""

from __future__ import annotations

import uuid

from app.core.sampling import sample_fraction, should_sample


def test_fraction_is_in_unit_interval_and_stable() -> None:
    key = "session-abc"
    f = sample_fraction(key)
    assert 0.0 <= f < 1.0
    assert sample_fraction(key) == f  # deterministic for the same key


def test_edges_never_and_always() -> None:
    assert should_sample("anything", 0.0) is False
    assert should_sample("anything", -1.0) is False
    assert should_sample("anything", 1.0) is True
    assert should_sample("anything", 2.0) is True


def test_decision_is_deterministic_per_key() -> None:
    keys = [str(uuid.uuid4()) for _ in range(50)]
    first = {k: should_sample(k, 0.5) for k in keys}
    second = {k: should_sample(k, 0.5) for k in keys}
    assert first == second


def test_hit_rate_converges_to_rate() -> None:
    # blake2b is uniform, so ~10% of many distinct keys should sample at rate 0.1.
    keys = [f"session-{i}" for i in range(5000)]
    hits = sum(should_sample(k, 0.10) for k in keys)
    assert 0.085 <= hits / len(keys) <= 0.115


def test_monotone_in_rate() -> None:
    # A key sampled at a lower rate must also be sampled at a higher rate.
    keys = [f"k{i}" for i in range(500)]
    assert all(should_sample(k, 0.5) for k in keys if should_sample(k, 0.2))
