"""Unit test for the semantic-cache eval metric (evals/cache/metrics.py)."""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "evals"))

from cache.metrics import evaluate_cache  # noqa: E402


def test_paraphrases_hit_and_groups_dont_cross() -> None:
    # Two groups: within a group vectors are near-identical; across groups orthogonal.
    groups = [
        [[1.0, 0.0], [0.99, 0.01], [0.98, 0.0]],
        [[0.0, 1.0], [0.01, 0.99], [0.0, 0.98]],
    ]
    result = evaluate_cache(groups, threshold=0.95)
    assert result["n_groups"] == 2.0
    assert result["intra_hit_rate"] == 1.0  # every paraphrase hits its group
    assert result["cross_false_rate"] == 0.0  # no group matches another


def test_low_intra_similarity_misses() -> None:
    groups = [[[1.0, 0.0], [0.0, 1.0]]]  # "paraphrase" is actually orthogonal
    result = evaluate_cache(groups, threshold=0.95)
    assert result["intra_hit_rate"] == 0.0
