"""Tests for filler acknowledgements (app/voice/filler.py)."""

from __future__ import annotations

from app.voice.filler import pick_filler, should_fill


def test_should_fill_at_or_past_threshold() -> None:
    assert should_fill(0.69, threshold=0.7) is False
    assert should_fill(0.70, threshold=0.7) is True
    assert should_fill(1.5, threshold=0.7) is True


def test_pick_filler_rotates_without_immediate_repeats() -> None:
    first_cycle = [pick_filler(i) for i in range(5)]
    assert len(set(first_cycle)) == 5  # all distinct within one cycle
    assert pick_filler(5) == pick_filler(0)  # wraps around
    assert all(phrase.strip() for phrase in first_cycle)  # non-empty
