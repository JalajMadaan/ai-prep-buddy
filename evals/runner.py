"""Eval runner: record each run and report deltas vs the last run on `main`.

Every eval suite (ragas, retrieval, sim-candidates, ...) can call
:func:`record_run` after it computes its metrics. That does three things:

1. appends one line to ``evals/reports/eval_runs.jsonl`` — the canonical,
   DB-free record (suite, git sha/ref, prompt + model + dataset versions,
   metrics, and optional per-item scores). CI reads this; no Postgres needed.
2. writes a markdown report to ``evals/reports/`` with a Δ column comparing
   each metric to the last run of the same suite *on main*.
3. optionally inserts the specced ``eval_runs`` Postgres row (``--db``), which
   the quality dashboard (M4-T9) queries. Best-effort: offline/CI runs skip it.

Pure helpers (git refs, JSONL load/append, delta maths, report rendering) are
stdlib-only so they unit-test without the backend or a database.

CLI:
    # record a run from a metrics JSON file
    python evals/runner.py record --suite ragas \
        --metrics metrics.json --dataset-version rag_golden@v1
    # paired-bootstrap compare the two latest runs of a suite on shared items
    python evals/runner.py compare --suite ragas --metric faithfulness
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
REPORTS = _ROOT / "evals" / "reports"
RUNS_LOG = REPORTS / "eval_runs.jsonl"


# ---- git context -----------------------------------------------------------


def _git(args: list[str]) -> str | None:
    try:
        out = subprocess.run(
            ["git", *args], cwd=_ROOT, capture_output=True, text=True, timeout=5, check=True
        )
    except (OSError, subprocess.SubprocessError):
        return None
    value = out.stdout.strip()
    return value or None


def git_sha() -> str:
    """Current commit SHA; falls back to $GIT_SHA (CI) then ``unknown``."""
    return _git(["rev-parse", "HEAD"]) or os.environ.get("GIT_SHA") or "unknown"


def git_ref() -> str:
    """Current branch; falls back to CI env ($GITHUB_REF_NAME / $GIT_REF)."""
    ref = _git(["rev-parse", "--abbrev-ref", "HEAD"])
    if ref and ref != "HEAD":
        return ref
    return os.environ.get("GITHUB_REF_NAME") or os.environ.get("GIT_REF") or ref or "unknown"


# ---- run records (JSONL) ---------------------------------------------------


def build_record(
    *,
    suite: str,
    metrics: dict[str, float],
    per_item: dict[str, list[float]] | None = None,
    prompt_versions: dict[str, Any] | None = None,
    models: dict[str, Any] | None = None,
    dataset_version: str | None = None,
    report_blob_key: str | None = None,
    sha: str | None = None,
    ref: str | None = None,
    created_at: str | None = None,
) -> dict[str, Any]:
    """Assemble one run record (the JSONL line and the eval_runs row share it)."""
    return {
        "suite": suite,
        "git_sha": sha if sha is not None else git_sha(),
        "git_ref": ref if ref is not None else git_ref(),
        "dataset_version": dataset_version,
        "report_blob_key": report_blob_key,
        "prompt_versions": prompt_versions or {},
        "models": models or {},
        "metrics": {k: float(v) for k, v in metrics.items()},
        "per_item": per_item or {},
        "created_at": created_at or datetime.now(UTC).isoformat(),
    }


def load_runs(path: Path = RUNS_LOG) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    runs: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            runs.append(json.loads(line))
    return runs


def append_run(record: dict[str, Any], path: Path = RUNS_LOG) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")


def latest_run(
    runs: list[dict[str, Any]], suite: str, *, ref: str | None = "main"
) -> dict[str, Any] | None:
    """Most recent prior run for a suite (optionally pinned to a branch).

    Records are appended in time order, so the last match scanning in reverse
    is the newest. ``ref=None`` ignores the branch.
    """
    for record in reversed(runs):
        if record.get("suite") != suite:
            continue
        if ref is not None and record.get("git_ref") != ref:
            continue
        return record
    return None


# ---- deltas + report -------------------------------------------------------


def metric_deltas(
    current: dict[str, float], previous: dict[str, float] | None
) -> dict[str, dict[str, float | None]]:
    """Per-metric {current, previous, delta}. previous/delta are None if absent."""
    out: dict[str, dict[str, float | None]] = {}
    prev = previous or {}
    for key in sorted(current):
        cur = float(current[key])
        if key in prev:
            pv = float(prev[key])
            out[key] = {"current": cur, "previous": pv, "delta": cur - pv}
        else:
            out[key] = {"current": cur, "previous": None, "delta": None}
    return out


def _fmt(value: float | None) -> str:
    return "-" if value is None else f"{value:+.3f}" if value else "0.000"


def render_report(record: dict[str, Any], previous: dict[str, Any] | None) -> str:
    """Markdown report: context header + a Current/Prev(main)/Δ metrics table.

    ASCII only (Windows consoles choke on unicode). Δ is current - previous; a
    metric new since the baseline shows ``-`` in the Prev and Δ columns.
    """
    deltas = metric_deltas(record["metrics"], (previous or {}).get("metrics"))
    stamp = record.get("created_at", "")
    lines = [
        f"# Eval run: {record['suite']} ({stamp})",
        "",
        f"- git: {record.get('git_sha', '?')[:12]} ({record.get('git_ref', '?')})",
        f"- dataset: {record.get('dataset_version') or '-'}",
        f"- models: {record.get('models') or '-'}",
        f"- prompts: {record.get('prompt_versions') or '-'}",
    ]
    if previous:
        base_sha = str(previous.get("git_sha", "?"))[:12]
        lines.append(f"- baseline (last main run): {base_sha} @ {previous.get('created_at', '?')}")
    else:
        lines.append("- baseline: none found (first run on this suite)")
    lines += ["", "| Metric | Current | Prev (main) | Delta |", "|---|---|---|---|"]
    for key, d in deltas.items():
        cur = f"{d['current']:.3f}" if d["current"] is not None else "-"
        prev = f"{d['previous']:.3f}" if d["previous"] is not None else "-"
        lines.append(f"| {key} | {cur} | {prev} | {_fmt(d['delta'])} |")
    return "\n".join(lines) + "\n"


# ---- orchestration ---------------------------------------------------------


def record_run(
    *,
    suite: str,
    metrics: dict[str, float],
    per_item: dict[str, list[float]] | None = None,
    prompt_versions: dict[str, Any] | None = None,
    models: dict[str, Any] | None = None,
    dataset_version: str | None = None,
    runs_log: Path = RUNS_LOG,
    reports_dir: Path = REPORTS,
    to_db: bool = False,
) -> tuple[dict[str, Any], Path]:
    """Record a run: write the delta report + JSONL line, optionally the DB row.

    Returns the record and the report path. The report compares against the last
    run of this suite on ``main`` found in ``runs_log`` *before* this one is
    appended (so re-running on main compares to the previous main run).
    """
    reports_dir.mkdir(parents=True, exist_ok=True)
    history = load_runs(runs_log)
    previous = latest_run(history, suite, ref="main")

    # Microseconds in the stamp so two runs of the same suite in one second
    # don't collide on the report filename.
    stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S_%f")
    report_path = reports_dir / f"{suite}_run_{stamp}.md"
    record = build_record(
        suite=suite,
        metrics=metrics,
        per_item=per_item,
        prompt_versions=prompt_versions,
        models=models,
        dataset_version=dataset_version,
        report_blob_key=report_path.name,
    )
    report_path.write_text(render_report(record, previous), encoding="utf-8")
    append_run(record, runs_log)
    if to_db:
        _persist_db(record)
    return record, report_path


def _persist_db(record: dict[str, Any]) -> None:
    """Best-effort insert of the eval_runs row (needs backend + Postgres)."""
    import asyncio
    import sys

    sys.path.insert(0, str(_ROOT / "backend"))
    from app.db.repositories.eval_runs import EvalRunRepository
    from app.db.session import get_sessionmaker

    async def _go() -> None:
        async with get_sessionmaker()() as session:
            EvalRunRepository(session).insert(
                suite=record["suite"],
                git_sha=record["git_sha"],
                git_ref=record.get("git_ref"),
                dataset_version=record.get("dataset_version"),
                report_blob_key=record.get("report_blob_key"),
                prompt_versions=record.get("prompt_versions") or {},
                models=record.get("models") or {},
                metrics=record.get("metrics") or {},
            )
            await session.commit()

    asyncio.run(_go())


# ---- CLI -------------------------------------------------------------------


def _cmd_record(args: argparse.Namespace) -> int:
    metrics = json.loads(Path(args.metrics).read_text(encoding="utf-8"))
    per_item = metrics.pop("per_item", None) if isinstance(metrics, dict) else None
    record, path = record_run(
        suite=args.suite,
        metrics=metrics,
        per_item=per_item,
        dataset_version=args.dataset_version,
        to_db=args.db,
    )
    print(f"wrote {path}")
    print(render_report(record, latest_run(load_runs()[:-1], args.suite, ref="main")))
    return 0


def _cmd_compare(args: argparse.Namespace) -> int:
    from paired_bootstrap import paired_bootstrap, summarize  # type: ignore[import-not-found]

    runs = [r for r in load_runs() if r.get("suite") == args.suite]
    if len(runs) < 2:
        print(f"need >= 2 runs for suite {args.suite!r}; found {len(runs)}")
        return 1
    older, newer = runs[-2], runs[-1]
    a = older.get("per_item", {}).get(args.metric)
    b = newer.get("per_item", {}).get(args.metric)
    if not a or not b:
        print(f"both runs need per_item[{args.metric!r}]; cannot compare")
        return 1
    result = paired_bootstrap(b, a, n=args.n)  # newer - older
    print(f"{args.suite} / {args.metric}: newer vs older")
    print(summarize(result))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Eval run recorder + comparator.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    rec = sub.add_parser("record", help="record a run from a metrics JSON file")
    rec.add_argument("--suite", required=True)
    rec.add_argument("--metrics", required=True, help="path to a {metric: value} JSON file")
    rec.add_argument("--dataset-version", default=None)
    rec.add_argument("--db", action="store_true", help="also insert the eval_runs Postgres row")
    rec.set_defaults(func=_cmd_record)

    cmp_ = sub.add_parser("compare", help="paired-bootstrap compare the two latest runs")
    cmp_.add_argument("--suite", required=True)
    cmp_.add_argument("--metric", required=True)
    cmp_.add_argument("--n", type=int, default=10000)
    cmp_.set_defaults(func=_cmd_compare)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))  # for `compare`'s import
    raise SystemExit(main())
