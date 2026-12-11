"""Job-post topic-mapping eval runner (M6-T3 [YOU-WRITE]).

Two modes:

- default — compute precision/recall/F1 over whatever ``predicted_topics`` are
  already stored in the manifest (fully offline/deterministic).
- ``--predict`` — run the real pipeline (``JobPostService.extract`` +
  ``map_topics``) over each post, write the predictions back into the manifest,
  then score. Needs a configured LLM gateway (GROQ) + the bge-small embeddings.

Run:  python evals/jobposts/run.py [--predict]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parents[1]
sys.path.insert(0, str(_HERE))  # local: dataset, metrics
sys.path.insert(0, str(_ROOT / "backend"))  # app.services.jobpost

from dataset import JobPostExample, load_manifest  # noqa: E402
from metrics import corpus_prf1  # noqa: E402

_MANIFEST = _ROOT / "evals" / "datasets" / "jobposts" / "manifest.jsonl"
_REPORTS = _ROOT / "evals" / "reports"


async def _predict(examples: list[JobPostExample]) -> list[JobPostExample]:
    """Fill predicted_topics by running the real extraction + mapping pipeline."""
    from app.llm.gateway import Gateway  # noqa: PLC0415
    from app.services.jobpost import JobPostService  # noqa: PLC0415

    service = JobPostService(gateway=Gateway())
    updated: list[JobPostExample] = []
    for ex in examples:
        try:
            extracted = await service.extract(ex.text)
            mapped = await service.map_topics(extracted)
            predicted = tuple(t["topic_id"] for t in mapped)
        except Exception as exc:  # noqa: BLE001 - don't crash the batch on one post
            print(f"prediction failed for {ex.id}: {exc}")
            predicted = ex.predicted_topics or ()
        updated.append(
            JobPostExample(
                id=ex.id,
                text=ex.text,
                gold_topics=ex.gold_topics,
                company=ex.company,
                title=ex.title,
                seniority=ex.seniority,
                predicted_topics=predicted,
            )
        )
    return updated


def _write_manifest(examples: list[JobPostExample], path: Path) -> None:
    rows = []
    for ex in examples:
        row: dict[str, object] = {"id": ex.id, "text": ex.text, "gold_topics": list(ex.gold_topics)}
        if ex.company:
            row["company"] = ex.company
        if ex.title:
            row["title"] = ex.title
        if ex.seniority:
            row["seniority"] = ex.seniority
        if ex.predicted_topics is not None:
            row["predicted_topics"] = list(ex.predicted_topics)
        rows.append(json.dumps(row))
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")


def _render(scored: int, total: int, result: object) -> str:
    from metrics import CorpusPRF1  # noqa: PLC0415

    assert isinstance(result, CorpusPRF1)
    return "\n".join(
        [
            "# Job-post topic-mapping report",
            "",
            f"- posts scored (with predictions): {scored} / {total}",
            "",
            "| aggregate | precision | recall | F1 |",
            "|---|---|---|---|",
            f"| micro | {result.micro.precision:.3f} | {result.micro.recall:.3f} | {result.micro.f1:.3f} |",  # noqa: E501
            f"| macro | {result.macro.precision:.3f} | {result.macro.recall:.3f} | {result.macro.f1:.3f} |",  # noqa: E501
            "",
            "Micro pools topic hits across posts (the headline); macro weights every",
            "post equally. Gold topics are hand-labelled against the v1 taxonomy.",
        ]
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Job-post topic-mapping eval (topic P/R/F1)")
    parser.add_argument("--manifest", type=Path, default=_MANIFEST)
    parser.add_argument("--predict", action="store_true", help="run the pipeline to fill predictions")
    args = parser.parse_args()

    examples = load_manifest(args.manifest)
    if args.predict:
        examples = asyncio.run(_predict(examples))
        _write_manifest(examples, args.manifest)

    scored = [e for e in examples if e.predicted_topics is not None]
    result = corpus_prf1([(e.predicted_topics or (), e.gold_topics) for e in scored])
    report = _render(len(scored), len(examples), result)
    print(report)

    _REPORTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    (_REPORTS / f"jobposts_{stamp}.md").write_text(report, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
