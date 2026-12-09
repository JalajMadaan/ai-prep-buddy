"""Tests for evals/stats.py (agreement statistics). Lives under evals/, so we add
it to the path; pure-Python, no model/DB needed."""

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "evals"))

from stats import (  # noqa: E402
    bootstrap_ci,
    cohen_kappa,
    confusion_matrix,
    human_vs_human,
    judge_vs_human,
    quadratic_weighted_kappa,
    render_report,
    spearman,
)


def test_cohen_kappa_hand_value() -> None:
    # po=0.75, pe=0.5 -> kappa=0.5
    assert cohen_kappa([1, 1, 0, 0], [1, 0, 0, 0]) == 0.5


def test_cohen_kappa_perfect_and_chance() -> None:
    assert cohen_kappa([1, 2, 3], [1, 2, 3]) == 1.0
    # Everyone picks the same label -> no variance -> kappa 0 by convention.
    assert cohen_kappa([1, 1, 1], [1, 1, 1]) in (0.0, 1.0)


def test_quadratic_weighted_kappa_hand_value() -> None:
    # Worked example (scale 1..3): QWK = 0.5
    qwk = quadratic_weighted_kappa([1, 1, 2, 2], [1, 2, 2, 2], min_rating=1, max_rating=3)
    assert round(qwk, 3) == 0.5


def test_qwk_identity_and_penalises_large_misses() -> None:
    assert quadratic_weighted_kappa([1, 3, 5], [1, 3, 5], min_rating=1, max_rating=5) == 1.0
    near = quadratic_weighted_kappa([1, 2, 3], [2, 3, 4], min_rating=1, max_rating=5)
    far = quadratic_weighted_kappa([1, 2, 3], [5, 4, 3], min_rating=1, max_rating=5)
    assert near > far  # being off by 1 beats being off by a lot


def test_spearman_hand_values() -> None:
    assert round(spearman([1, 2, 3, 4], [2, 1, 4, 3]), 6) == 0.6
    assert round(spearman([1, 2, 3], [10, 20, 30]), 6) == 1.0
    assert round(spearman([1, 2, 3], [30, 20, 10]), 6) == -1.0


def test_confusion_matrix() -> None:
    cats, matrix = confusion_matrix([1, 2, 2], [1, 1, 2], categories=[1, 2])
    assert cats == [1, 2]
    assert matrix == [[1, 0], [1, 1]]


def test_bootstrap_ci_brackets_and_bounds() -> None:
    a = [1, 2, 3, 4, 2, 3, 1, 5]
    b = [1, 2, 2, 4, 3, 3, 2, 5]
    lo, hi = bootstrap_ci(
        a, b, lambda x, y: quadratic_weighted_kappa(x, y, min_rating=1, max_rating=5), n=200, seed=1
    )
    assert -1.0 <= lo <= hi <= 1.0
    # Perfect agreement -> degenerate CI at 1.0
    lo2, hi2 = bootstrap_ci([3, 3], [3, 3], cohen_kappa, n=50)
    assert lo2 == hi2 == 1.0


def test_human_vs_human_and_report_order() -> None:
    items = [
        {"id": "hg-1", "dimension": "estimation", "grades": {"a": 4, "b": 4, "c": 3}},
        {"id": "hg-2", "dimension": "estimation", "grades": {"a": 2, "b": 3, "c": 2}},
        {"id": "hg-3", "dimension": "estimation", "grades": {"a": 5, "b": 5, "c": 4}},
    ]
    hvh = human_vs_human(items, bootstrap=50)
    assert hvh["graders"] == ["a", "b", "c"]
    est = hvh["by_dimension"]["estimation"]
    assert "a|b" in est and est["a|b"]["n"] == 3 and "ci95" in est["a|b"]

    jvh = judge_vs_human(
        items, {"hg-1": {"estimation": 4}, "hg-2": {"estimation": 2}, "hg-3": {"estimation": 5}}
    )
    report = render_report(hvh, jvh)
    assert report.index("Human vs human") < report.index("Judge vs human")
