"""CI eval gate (M4-T8): fail a PR when evals regress.

Two kinds of failure, read from ``evals/thresholds.yaml``:

- **absolute** — a metric violates its ``{min:}``/``{max:}`` bound (e.g. a bad
  prompt drives faithfulness below 0.90, or the citation-invalid rate above 2%).
- **regression** — a gated metric dropped vs the last run on ``main`` by a
  margin that is *significant on the same items*. Per docs/05 §9 the rule is
  strict: a drop counts only if the paired-bootstrap 95% CI of (current - main)
  is entirely below ``-max_drop_vs_main``. Noise (a CI that straddles the bar)
  does not trip the gate.

The gate is pure logic over ``thresholds.yaml`` + the committed run-log
(``evals/reports/eval_runs.jsonl``) — no live LLM, no secrets, no DB — so it
runs on every PR and is unit-tested directly (that is where the AC "a bad prompt
fails the gate" lives). Exit code 1 on any violation.

    python evals/gate.py --thresholds evals/thresholds.yaml
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import yaml

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))  # sibling import when run as a script

from paired_bootstrap import paired_bootstrap  # noqa: E402
from runner import latest_run, load_runs  # noqa: E402

_ROOT = _HERE.parent
THRESHOLDS = _ROOT / "evals" / "thresholds.yaml"

# A violation: {kind, metric, group, detail}.
Violation = dict[str, Any]


def load_thresholds(path: Path = THRESHOLDS) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def flatten_thresholds(thresholds: dict[str, Any]) -> dict[str, tuple[str, dict[str, float]]]:
    """Map each gated metric name -> (group, rule), skipping the ``regression`` block.

    Metric names are unique across groups in the spec, so flattening is safe and
    lets a run's flat ``metrics`` dict be checked without knowing its suite.
    """
    flat: dict[str, tuple[str, dict[str, float]]] = {}
    for group, rules in thresholds.items():
        if group == "regression" or not isinstance(rules, dict):
            continue
        for metric, rule in rules.items():
            if isinstance(rule, dict):
                flat[metric] = (group, rule)
    return flat


def check_thresholds(
    metrics: dict[str, float], thresholds: dict[str, Any]
) -> tuple[list[Violation], list[str], list[str]]:
    """Return (violations, checked_metrics, not_evaluated_metrics).

    A gated metric absent from ``metrics`` is "not evaluated" (reported, never a
    failure): a PR running only a subset of suites must still be able to pass.
    """
    violations: list[Violation] = []
    checked: list[str] = []
    missing: list[str] = []
    for metric, (group, rule) in flatten_thresholds(thresholds).items():
        if metric not in metrics:
            missing.append(metric)
            continue
        checked.append(metric)
        value = float(metrics[metric])
        lo = rule.get("min")
        hi = rule.get("max")
        if lo is not None and value < lo:
            violations.append(
                {
                    "kind": "threshold",
                    "metric": metric,
                    "group": group,
                    "detail": f"{value:.3f} < min {lo}",
                }
            )
        if hi is not None and value > hi:
            violations.append(
                {
                    "kind": "threshold",
                    "metric": metric,
                    "group": group,
                    "detail": f"{value:.3f} > max {hi}",
                }
            )
    return violations, checked, missing


def check_regression(
    current_per_item: dict[str, list[float]],
    baseline_per_item: dict[str, list[float]],
    *,
    max_drop: float,
    n: int = 2000,
) -> list[Violation]:
    """Flag metrics whose paired drop vs main is significant (CI entirely below -max_drop).

    Only metrics present in BOTH runs with equal item counts are tested (a
    changed dataset size means the items aren't comparable, so we skip).
    """
    violations: list[Violation] = []
    for metric, current in current_per_item.items():
        baseline = baseline_per_item.get(metric)
        if not baseline or len(baseline) != len(current) or not current:
            continue
        result = paired_bootstrap(current, baseline, n=n)  # current - baseline
        if result["ci_high"] < -max_drop:
            violations.append(
                {
                    "kind": "regression",
                    "metric": metric,
                    "group": "regression",
                    "detail": (
                        f"mean {result['mean_diff']:+.3f}, "
                        f"CI [{result['ci_low']:+.3f}, {result['ci_high']:+.3f}] "
                        f"entirely below -{max_drop}"
                    ),
                }
            )
    return violations


def evaluate(
    *,
    metrics: dict[str, float],
    thresholds: dict[str, Any],
    current_per_item: dict[str, list[float]] | None = None,
    baseline_per_item: dict[str, list[float]] | None = None,
) -> dict[str, Any]:
    """Run both checks. Returns {ok, violations, checked, not_evaluated}."""
    violations, checked, missing = check_thresholds(metrics, thresholds)
    if current_per_item and baseline_per_item:
        max_drop = float(thresholds.get("regression", {}).get("max_drop_vs_main", 0.02))
        violations += check_regression(
            current_per_item, baseline_per_item, max_drop=max_drop
        )
    return {
        "ok": not violations,
        "violations": violations,
        "checked": checked,
        "not_evaluated": missing,
    }


def render_report(result: dict[str, Any]) -> str:
    """ASCII markdown summary (safe for Windows + GitHub PR comments)."""
    lines = ["# Eval gate", ""]
    lines.append("Result: PASS" if result["ok"] else "Result: FAIL")
    if result["violations"]:
        lines += ["", "## Violations"]
        for v in result["violations"]:
            lines.append(f"- [{v['kind']}] {v['metric']} ({v['group']}): {v['detail']}")
    lines += ["", f"Checked: {', '.join(result['checked']) or '(none)'}"]
    if result["not_evaluated"]:
        lines.append(f"Not evaluated (no run emitted them): {', '.join(result['not_evaluated'])}")
    return "\n".join(lines) + "\n"


# ---- CLI: assemble current + baseline from the run-log ---------------------


def _collect(runs: list[dict[str, Any]], *, ref: str | None) -> tuple[dict, dict]:
    """Merge metrics/per_item across the latest run per suite (optionally pinned to ref)."""
    suites = {r["suite"] for r in runs}
    metrics: dict[str, float] = {}
    per_item: dict[str, list[float]] = {}
    for suite in sorted(suites):
        rec = latest_run(runs, suite, ref=ref)
        if rec is None:
            continue
        metrics.update(rec.get("metrics", {}))
        per_item.update(rec.get("per_item", {}))
    return metrics, per_item


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CI eval gate.")
    parser.add_argument("--thresholds", default=str(THRESHOLDS))
    parser.add_argument("--runs", default=None, help="path to eval_runs.jsonl (default: reports/)")
    args = parser.parse_args(argv)

    thresholds = load_thresholds(Path(args.thresholds))
    runs = load_runs(Path(args.runs)) if args.runs else load_runs()
    if not runs:
        print("no eval runs recorded yet; nothing to gate (pass)")
        return 0

    metrics, current_per_item = _collect(runs, ref=None)  # latest run per suite
    _, baseline_per_item = _collect(runs, ref="main")  # latest main run per suite
    result = evaluate(
        metrics=metrics,
        thresholds=thresholds,
        current_per_item=current_per_item,
        baseline_per_item=baseline_per_item,
    )
    print(render_report(result))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
