"""Tests for the DSPy judge-optimisation data helpers (evals/dspy/judge_data.py).

Import the module directly from its folder (not via the `evals.dspy` package) so
we never shadow the real `dspy` library on sys.path. No dspy needed."""

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "evals" / "dspy"))

from judge_data import (  # noqa: E402
    consensus,
    per_example_agreement,
    split_by_session,
)


def test_consensus_rounds_mean() -> None:
    assert consensus({"a": 4, "b": 4, "c": 3}) == 4
    assert consensus({"a": 1, "b": 2}) == 2  # mean 1.5 -> 2


def test_per_example_agreement() -> None:
    assert per_example_agreement(4, 4) == 1.0
    assert per_example_agreement(1, 5) == 0.0
    assert per_example_agreement(3, 4) == 1 - 1 / 16  # 0.9375


def test_split_by_session_has_no_leak() -> None:
    rows = []
    for s in ("s1", "s2", "s3", "s4"):
        rows.append({"session_id": s, "dimension": "estimation", "grades": {"a": 3}})
        rows.append({"session_id": s, "dimension": "architecture", "grades": {"a": 4}})
    train, dev, test = split_by_session(rows, train=0.5, dev=0.25, seed=0)

    def sessions(rs: list[dict]) -> set[str]:
        return {str(r["session_id"]) for r in rs}

    s_train, s_dev, s_test = sessions(train), sessions(dev), sessions(test)
    # 4 sessions -> 2 train / 1 dev / 1 test, and disjoint (no session leak).
    assert len(s_train) == 2 and len(s_dev) == 1 and len(s_test) == 1
    assert s_train.isdisjoint(s_dev) and s_train.isdisjoint(s_test) and s_dev.isdisjoint(s_test)
    assert len(train) == 4 and len(dev) == 2 and len(test) == 2  # 2 items per session
