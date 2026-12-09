"""Tests for the simulated-candidate metrics (evals/sim_candidates_run.py).

Pure metric functions only — no LLM/engine. Lives under evals/, so add to path."""

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "evals"))

from sim_candidates_run import (  # noqa: E402
    PersonaResult,
    planted_flaw_recall,
    rank_order_accuracy,
    score_separation,
)


def _r(
    pid: str,
    level: str,
    overall: float,
    *,
    dim_scores: dict | None = None,
    dim_rationales: dict | None = None,
    expected: dict | None = None,
    expected_flags: list | None = None,
) -> PersonaResult:
    return PersonaResult(
        id=pid,
        level=level,
        flaws=[],
        overall=overall,
        dim_scores=dim_scores or {},
        dim_rationales=dim_rationales or {},
        expected=expected or {},
        expected_flags=expected_flags or [],
    )


def test_planted_flaw_recall_in_range_and_flags() -> None:
    results = [
        _r("a", "medium", 2.0, dim_scores={"estimation": 1.5}, expected={"estimation": (1, 2)}),
        _r(
            "b",
            "medium",
            3.0,
            dim_scores={"failure_modes": 4.0},
            expected={"failure_modes": (1, 2)},
        ),
        _r(
            "c",
            "medium",
            3.0,
            dim_rationales={"estimation": "the HNSW claim is wrong; it is approximate"},
            expected_flags=["HNSW", "approximate"],
        ),
    ]
    # 3 signals; a (in range) and c (flag found) caught, b missed -> 2/3
    assert round(planted_flaw_recall(results), 3) == round(2 / 3, 3)


def test_planted_flaw_recall_empty() -> None:
    assert planted_flaw_recall([_r("x", "strong", 4.5)]) == 0.0


def test_rank_order_accuracy() -> None:
    good = [_r("w", "weak", 2.0), _r("m", "medium", 3.0), _r("s", "strong", 4.5)]
    assert rank_order_accuracy(good) == 1.0
    bad = [_r("w", "weak", 4.0), _r("s", "strong", 2.0)]
    assert rank_order_accuracy(bad) == 0.0


def test_score_separation() -> None:
    results = [_r("s1", "strong", 4.5), _r("s2", "strong", 4.0), _r("w", "weak", 2.0)]
    assert score_separation(results) == 2.25
