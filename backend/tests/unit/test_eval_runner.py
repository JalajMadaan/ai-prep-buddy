"""Tests for the eval runner's pure helpers (evals/runner.py).

Imported directly from the evals/ folder (not an app module); no DB needed."""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "evals"))

from runner import (  # noqa: E402
    build_record,
    latest_run,
    load_runs,
    metric_deltas,
    record_run,
    render_report,
)


def test_metric_deltas_handles_missing_and_new_metrics() -> None:
    cur = {"faithfulness": 0.80, "recall": 0.50}
    prev = {"faithfulness": 0.75}  # recall is new this run
    d = metric_deltas(cur, prev)
    assert d["faithfulness"]["current"] == 0.80
    assert d["faithfulness"]["previous"] == 0.75
    assert d["faithfulness"]["delta"] == pytest.approx(0.05)
    assert d["recall"] == {"current": 0.50, "previous": None, "delta": None}


def test_metric_deltas_no_baseline() -> None:
    d = metric_deltas({"x": 1.0}, None)
    assert d["x"]["previous"] is None and d["x"]["delta"] is None


def test_latest_run_picks_newest_main_run() -> None:
    runs = [
        build_record(suite="ragas", metrics={"f": 0.7}, ref="main", sha="a"),
        build_record(suite="ragas", metrics={"f": 0.6}, ref="feature-x", sha="b"),
        build_record(suite="ragas", metrics={"f": 0.9}, ref="main", sha="c"),
        build_record(suite="retrieval", metrics={"f": 0.1}, ref="main", sha="d"),
    ]
    latest = latest_run(runs, "ragas", ref="main")
    assert latest is not None and latest["git_sha"] == "c"  # newest main ragas run
    assert latest_run(runs, "ragas", ref=None)["git_sha"] == "c"
    assert latest_run(runs, "missing", ref="main") is None


def test_render_report_is_ascii_and_shows_delta() -> None:
    cur = build_record(suite="ragas", metrics={"faithfulness": 0.80}, ref="main", sha="deadbeef")
    prev = build_record(suite="ragas", metrics={"faithfulness": 0.75}, ref="main", sha="cafe")
    report = render_report(cur, prev)
    report.encode("ascii")  # must not raise (Windows console safe)
    assert "| faithfulness | 0.800 | 0.750 | +0.050 |" in report
    assert "baseline (last main run)" in report


def test_record_run_roundtrips_jsonl_and_report(tmp_path: Path) -> None:
    log = tmp_path / "eval_runs.jsonl"
    reports = tmp_path / "reports"

    _rec1, path1 = record_run(suite="ragas", metrics={"f": 0.70}, runs_log=log, reports_dir=reports)
    assert path1.exists()
    runs = load_runs(log)
    assert len(runs) == 1 and runs[0]["metrics"]["f"] == 0.70

    rec2, path2 = record_run(suite="ragas", metrics={"f": 0.90}, runs_log=log, reports_dir=reports)
    assert len(load_runs(log)) == 2
    assert path1 != path2 and rec2["metrics"]["f"] == 0.90
