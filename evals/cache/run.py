"""Study semantic-cache eval runner (M7-T4).

Embeds the paraphrase groups with the same bge-small model the product uses, then
reports intra-group hit rate and cross-group false-hit rate at the configured
similarity threshold. Offline/deterministic (embeddings only, no LLM/keys).

Run:  python evals/cache/run.py
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parents[1]
sys.path.insert(0, str(_HERE))  # local: metrics
sys.path.insert(0, str(_ROOT / "backend"))  # app.rag.embeddings, app.config

from metrics import evaluate_cache  # noqa: E402

_MANIFEST = _ROOT / "evals" / "datasets" / "cache" / "paraphrases.jsonl"
_REPORTS = _ROOT / "evals" / "reports"


def _load_groups(path: Path) -> list[list[str]]:
    groups: list[list[str]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        groups.append(list(json.loads(line)["paraphrases"]))
    return groups


def main() -> int:
    from app.config import get_settings  # noqa: PLC0415
    from app.rag.embeddings import embed_dense  # noqa: PLC0415

    threshold = get_settings().study_cache_similarity_threshold
    text_groups = _load_groups(_MANIFEST)
    vector_groups = [embed_dense(group) for group in text_groups]
    result = evaluate_cache(vector_groups, threshold)

    report = "\n".join(
        [
            "# Study semantic-cache report",
            "",
            f"- threshold: {threshold}",
            f"- groups: {int(result['n_groups'])}",
            f"- intra-group hit rate (paraphrases served): {result['intra_hit_rate'] * 100:.1f}%",
            f"- cross-group false-hit rate (wrong answer): {result['cross_false_rate'] * 100:.1f}%",
            "",
            "Faithfulness is unchanged on a hit: the cache returns the byte-identical,",
            "already-citation-verified answer from the original miss.",
        ]
    )
    print(report)
    _REPORTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    (_REPORTS / f"study_cache_{stamp}.md").write_text(report, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
