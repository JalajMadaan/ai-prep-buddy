"""Keep eval items out of training data (CLAUDE.md rule; docs/05 §2).

Fine-tuning on an example that also appears in an eval set inflates the metrics
and hides overfitting. This tool flags any candidate *training* text whose
nearest *eval* text is too similar, using the SAME dense embedding model the
retriever uses (bge-small) so "similar" means what the product thinks it means.

Library use (testable, inject ``embed_fn``):

    from tools.dedupe import find_near_duplicates
    dups = find_near_duplicates(train_texts, eval_texts, embed_fn=my_embed)

CLI (uses the real embedder; run from the repo root):

    uv run --project backend python evals/tools/dedupe.py \
        --train training.jsonl --field text --out training.clean.jsonl
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
DATASETS_DIR = _ROOT / "evals" / "datasets"
# Cosine >= this against the nearest eval item is treated as leakage. Slightly
# stricter than the quiz dedup (0.92) because paraphrased leakage is the risk.
DEFAULT_THRESHOLD = 0.90
# Eval fields that hold candidate text an answer/question could leak from.
_TEXT_FIELDS = ("question", "reference_answer", "transcript_segment")

EmbedFn = Callable[[list[str]], list[list[float]]]


@dataclass(frozen=True)
class Duplicate:
    index: int  # position in the training list
    text: str
    similarity: float
    nearest_eval: str


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _default_embed(texts: list[str]) -> list[list[float]]:
    # Imported lazily so the library is usable (and testable) without loading the
    # ONNX model or requiring the backend import to resolve.
    sys.path.insert(0, str(_ROOT / "backend"))
    from app.rag.embeddings import embed_dense

    return embed_dense(texts)


def find_near_duplicates(
    train_texts: Sequence[str],
    eval_texts: Sequence[str],
    *,
    embed_fn: EmbedFn | None = None,
    threshold: float = DEFAULT_THRESHOLD,
) -> list[Duplicate]:
    """Return the training texts whose nearest eval text has cosine >= threshold."""
    train = [t for t in train_texts if t and t.strip()]
    evals = [t for t in eval_texts if t and t.strip()]
    if not train or not evals:
        return []

    embed = embed_fn or _default_embed
    train_vecs = embed(list(train))
    eval_vecs = embed(list(evals))

    dups: list[Duplicate] = []
    for i, tv in enumerate(train_vecs):
        best_sim = -1.0
        best_j = 0
        for j, ev in enumerate(eval_vecs):
            sim = _cosine(tv, ev)
            if sim > best_sim:
                best_sim, best_j = sim, j
        if best_sim >= threshold:
            dups.append(Duplicate(i, train[i], best_sim, evals[best_j]))
    return dups


def eval_texts_from_datasets(datasets_dir: Path = DATASETS_DIR) -> list[str]:
    """Collect candidate text from every ``*.jsonl`` eval dataset."""
    texts: list[str] = []
    for path in sorted(datasets_dir.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(obj, dict):
                continue
            for field in _TEXT_FIELDS:
                value = obj.get(field)
                if isinstance(value, str) and value.strip():
                    texts.append(value)
    return texts


def _load_jsonl(path: Path, field: str) -> tuple[list[dict], list[str]]:
    rows: list[dict] = []
    texts: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        obj = json.loads(line)
        rows.append(obj)
        texts.append(str(obj.get(field, "")))
    return rows, texts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Flag training items that leak eval content.")
    parser.add_argument("--train", required=True, help="training JSONL to check")
    parser.add_argument("--field", default="text", help="field holding the training text")
    parser.add_argument("--eval-dir", default=str(DATASETS_DIR), help="dir of eval *.jsonl files")
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    parser.add_argument("--out", default=None, help="if set, write the de-duplicated rows here")
    args = parser.parse_args(argv)

    rows, train_texts = _load_jsonl(Path(args.train), args.field)
    eval_texts = eval_texts_from_datasets(Path(args.eval_dir))
    dups = find_near_duplicates(train_texts, eval_texts, threshold=args.threshold)

    flagged = {d.index for d in dups}
    print(f"{len(dups)} of {len(rows)} training items flagged as eval leakage:")
    for d in dups:
        print(f"  [{d.index}] sim={d.similarity:.3f}  {d.text[:70]!r}  ~  {d.nearest_eval[:70]!r}")

    if args.out:
        kept = [row for i, row in enumerate(rows) if i not in flagged]
        with Path(args.out).open("w", encoding="utf-8") as fh:
            for row in kept:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"wrote {len(kept)} clean rows to {args.out}")
    return 1 if dups and not args.out else 0


if __name__ == "__main__":
    raise SystemExit(main())
