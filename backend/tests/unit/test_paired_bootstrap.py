"""Tests for the paired bootstrap comparison (evals/paired_bootstrap.py)."""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "evals"))

from paired_bootstrap import paired_bootstrap, summarize  # noqa: E402


def test_clear_improvement_is_significant() -> None:
    # Every item improved by ~0.2 -> mean diff positive, CI well above 0, small p.
    a = [0.9, 0.8, 0.85, 0.95, 0.7, 0.88, 0.92, 0.6, 0.78, 0.83]
    b = [0.7, 0.6, 0.65, 0.75, 0.5, 0.68, 0.72, 0.4, 0.58, 0.63]
    r = paired_bootstrap(a, b, n=2000, seed=0)
    assert r["mean_diff"] == pytest.approx(0.2, abs=0.01)
    assert r["ci_low"] > 0.0  # CI excludes zero
    assert r["p_two_sided"] < 0.05
    assert r["n_items"] == 10 and r["n_resamples"] == 2000


def test_no_difference_is_not_significant() -> None:
    a = [0.5, 0.6, 0.7, 0.4, 0.55, 0.65, 0.45, 0.5, 0.6, 0.7]
    b = list(a)  # identical runs: mean diff 0, p -> 1
    r = paired_bootstrap(a, b, n=1000, seed=1)
    assert r["mean_diff"] == 0.0
    assert r["ci_low"] == 0.0 and r["ci_high"] == 0.0
    assert r["p_two_sided"] > 0.5


def test_deterministic_with_seed() -> None:
    a = [0.8, 0.6, 0.9, 0.7, 0.5]
    b = [0.7, 0.65, 0.6, 0.8, 0.55]
    assert paired_bootstrap(a, b, n=500, seed=7) == paired_bootstrap(a, b, n=500, seed=7)


def test_rejects_mismatched_or_empty() -> None:
    with pytest.raises(ValueError):
        paired_bootstrap([1.0, 2.0], [1.0])
    with pytest.raises(ValueError):
        paired_bootstrap([], [])


def test_summarize_is_ascii() -> None:
    r = paired_bootstrap([0.9, 0.8, 0.85], [0.6, 0.5, 0.55], n=500, seed=0)
    line = summarize(r)
    line.encode("ascii")
    assert "mean diff" in line and "CI" in line and "p=" in line
