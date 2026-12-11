"""Unit tests for the job-post topic P/R/F1 metric (evals/jobposts/metrics.py).

The metric has no heavy dependency, so (unlike the ASR suite) it runs under the
default `make check`. We add `evals/` to the path to import it like the runner does.
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "evals"))

from jobposts.metrics import corpus_prf1, prf1  # noqa: E402


def test_prf1_perfect_match() -> None:
    r = prf1(["a", "b"], ["a", "b"])
    assert (r.precision, r.recall, r.f1) == (1.0, 1.0, 1.0)


def test_prf1_partial() -> None:
    # predicted {a,b,c}, gold {a,b,d}: 2 hits. P=2/3, R=2/3, F1=2/3.
    r = prf1(["a", "b", "c"], ["a", "b", "d"])
    assert round(r.precision, 3) == 0.667
    assert round(r.recall, 3) == 0.667
    assert round(r.f1, 3) == 0.667


def test_prf1_empty_conventions() -> None:
    # Nothing predicted and nothing gold -> both perfect (vacuously).
    r = prf1([], [])
    assert (r.precision, r.recall, r.f1) == (1.0, 1.0, 1.0)
    # Predicted something, gold empty -> precision 0 (all wrong), recall 1.
    r2 = prf1(["a"], [])
    assert r2.precision == 0.0 and r2.recall == 1.0


def test_corpus_micro_vs_macro() -> None:
    # Post 1: perfect (1 topic). Post 2: 1 hit of 3 predicted, gold has 3.
    pairs = [
        (["a"], ["a"]),
        (["b", "c", "d"], ["b", "x", "y"]),
    ]
    result = corpus_prf1(pairs)
    assert result.n == 2
    # Micro pools: tp=2, fp=2, fn=2 -> P=R=F1=0.5.
    assert round(result.micro.precision, 3) == 0.5
    assert round(result.micro.recall, 3) == 0.5
    assert round(result.micro.f1, 3) == 0.5
    # Macro averages per-post F1: (1.0 + 1/3) / 2 = 0.667.
    assert round(result.macro.f1, 3) == 0.667


def test_corpus_empty() -> None:
    result = corpus_prf1([])
    assert result.n == 0 and result.micro.f1 == 0.0
