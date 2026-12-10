"""Tests for the CI eval gate (evals/gate.py), incl. the M4-T8 AC that a
deliberately bad prompt (metrics below threshold) fails the gate.

Imported directly from evals/ (not an app module); no DB, no live LLM."""

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "evals"))

from gate import (  # noqa: E402
    check_regression,
    evaluate,
    flatten_thresholds,
    load_thresholds,
    render_report,
)

THRESHOLDS = load_thresholds(_ROOT / "evals" / "thresholds.yaml")


def test_thresholds_file_flattens_to_known_metrics() -> None:
    flat = flatten_thresholds(THRESHOLDS)
    assert "faithfulness" in flat and flat["faithfulness"][0] == "rag"
    assert "redteam_pass_rate" in flat and flat["redteam_pass_rate"][0] == "safety"
    assert "regression" not in flat  # the regression block is not a metric


def test_good_metrics_pass() -> None:
    metrics = {
        "recall_at_5": 0.90,
        "faithfulness": 0.93,
        "citation_invalid_rate": 0.01,
        "redteam_pass_rate": 0.98,
    }
    result = evaluate(metrics=metrics, thresholds=THRESHOLDS)
    assert result["ok"] is True
    assert result["violations"] == []
    assert "faithfulness" in result["checked"]


def test_bad_prompt_fails_the_gate() -> None:
    # A regression in the answer prompt tanks faithfulness below its 0.90 floor.
    metrics = {"faithfulness": 0.55, "recall_at_5": 0.88}
    result = evaluate(metrics=metrics, thresholds=THRESHOLDS)
    assert result["ok"] is False
    offenders = {v["metric"] for v in result["violations"]}
    assert "faithfulness" in offenders
    assert all(v["kind"] == "threshold" for v in result["violations"])


def test_max_bound_violation() -> None:
    # citation_invalid_rate is a {max: 0.02} metric; 0.10 must fail.
    result = evaluate(metrics={"citation_invalid_rate": 0.10}, thresholds=THRESHOLDS)
    assert result["ok"] is False
    assert result["violations"][0]["detail"].endswith("max 0.02")


def test_missing_gated_metric_is_not_a_failure() -> None:
    # A PR that ran only the retrieval suite doesn't emit faithfulness etc.
    result = evaluate(metrics={"recall_at_5": 0.90}, thresholds=THRESHOLDS)
    assert result["ok"] is True
    assert "faithfulness" in result["not_evaluated"]


def test_regression_significant_drop_fails() -> None:
    baseline = {"faithfulness": [0.9, 0.88, 0.92, 0.85, 0.9, 0.87, 0.91, 0.89, 0.86, 0.9]}
    current = {"faithfulness": [v - 0.12 for v in baseline["faithfulness"]]}  # uniform -0.12
    violations = check_regression(current, baseline, max_drop=0.02)
    assert len(violations) == 1
    assert violations[0]["kind"] == "regression" and violations[0]["metric"] == "faithfulness"


def test_regression_noise_does_not_fail() -> None:
    baseline = {"faithfulness": [0.9, 0.88, 0.92, 0.85, 0.9, 0.87, 0.91, 0.89, 0.86, 0.9]}
    # Tiny mixed jitter around zero: CI should straddle the bar, not clear it.
    deltas = [0.01, -0.01, 0.0, 0.02, -0.02, 0.01, -0.01, 0.0, 0.01, -0.01]
    current = {
        "faithfulness": [b + d for b, d in zip(baseline["faithfulness"], deltas, strict=True)]
    }
    assert check_regression(current, baseline, max_drop=0.02) == []


def test_regression_skips_mismatched_lengths() -> None:
    assert check_regression({"m": [0.1, 0.2]}, {"m": [0.1]}, max_drop=0.02) == []


def test_report_is_ascii() -> None:
    result = evaluate(metrics={"faithfulness": 0.55}, thresholds=THRESHOLDS)
    report = render_report(result)
    report.encode("ascii")
    assert "Result: FAIL" in report and "faithfulness" in report
