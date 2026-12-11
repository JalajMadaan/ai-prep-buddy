"""Unit tests for the readiness formula + gap classification (M6-T4)."""

from __future__ import annotations

from app.services.difficulty import difficulty_band
from app.services.readiness import compute_readiness


def test_all_topics_strong_and_certain_gives_full_readiness() -> None:
    weights = {"a": 1.0, "b": 1.0}
    mastery = {"a": 1.0, "b": 1.0}
    confidence = {"a": 1.0, "b": 1.0}
    r = compute_readiness(weights, mastery, confidence)
    assert r.score == 1.0 and r.coverage == 1.0
    assert r.tested == 2 and r.total == 2
    assert all(g.status == "strong" for g in r.gaps)


def test_untested_topics_penalise_via_denominator() -> None:
    # One topic mastered perfectly, one never tested: readiness halves.
    weights = {"a": 1.0, "b": 1.0}
    mastery = {"a": 1.0}
    confidence = {"a": 1.0}
    r = compute_readiness(weights, mastery, confidence)
    assert r.score == 0.5  # (1*1*1 + 0) / (1 + 1)
    assert r.coverage == 0.5
    assert r.tested == 1 and r.total == 2
    statuses = {g.topic_id: g.status for g in r.gaps}
    assert statuses == {"a": "strong", "b": "untested"}


def test_confidence_discounts_mastery() -> None:
    # Mastery 1.0 but confidence 0.5 -> contributes half.
    r = compute_readiness({"a": 1.0}, {"a": 1.0}, {"a": 0.5})
    assert r.score == 0.5


def test_weak_classification_below_threshold() -> None:
    r = compute_readiness({"a": 1.0}, {"a": 0.4}, {"a": 1.0}, strong_threshold=0.7)
    assert r.gaps[0].status == "weak"


def test_weights_bias_the_average() -> None:
    # Heavy topic weak, light topic strong -> readiness closer to the weak one.
    weights = {"heavy": 3.0, "light": 1.0}
    mastery = {"heavy": 0.0, "light": 1.0}
    confidence = {"heavy": 1.0, "light": 1.0}
    r = compute_readiness(weights, mastery, confidence)
    assert r.score == 0.25  # (3*0 + 1*1) / (3 + 1)


def test_empty_topics_is_zero() -> None:
    r = compute_readiness({}, {}, {})
    assert r.score == 0.0 and r.total == 0 and r.gaps == []


def test_gaps_ordered_untested_then_weakest_first() -> None:
    weights = {"s": 1.0, "w": 1.0, "u": 1.0}
    r = compute_readiness(weights, {"s": 0.9, "w": 0.2}, {"s": 1.0, "w": 1.0})
    assert [g.status for g in r.gaps] == ["untested", "weak", "strong"]


def test_difficulty_bands() -> None:
    assert difficulty_band(1) == "easy"
    assert difficulty_band(2) == "easy"
    assert difficulty_band(3) == "medium"
    assert difficulty_band(4) == "hard"
    assert difficulty_band(5) == "hard"
