"""STT keyterm glossary (M5-T2).

Streaming STT mishears domain jargon ("QLoRA" -> "cue laura", "HNSW" -> "H and S W").
Deepgram accepts a *keyterms* list that biases recognition toward them. We build
that list from two sources, per docs/04 M5-T2:

- the **question bank's** ``topic_ids`` (the topic taxonomy in practice — there
  is no separate taxonomy file; the slugs ARE the taxonomy), expanded into the
  words a candidate actually says: ``ret.hybrid_fusion`` -> "hybrid fusion";
- a **curated seed** of acronyms/names STT mangles (``content/voice_glossary.yaml``),
  kept in their spoken casing (QLoRA, HNSW, BM25, Qdrant, ...).

Deviation from docs noted in ADR 0002: the spec says "from the topic taxonomy and
question bank"; since no standalone taxonomy file exists, we derive from the
question bank's topic_ids and add the curated seed for terms the slugs don't cover.
"""

from __future__ import annotations

from pathlib import Path

import yaml

# backend/app/voice/glossary.py -> parents[3] is the repo root.
_ROOT = Path(__file__).resolve().parents[3]
QUESTIONS_DIR = _ROOT / "content" / "questions"
SEED_FILE = _ROOT / "content" / "voice_glossary.yaml"
MAX_KEYTERMS = 100  # keep the list bounded (Deepgram caps keyterms per request)


def _slug_to_phrase(slug: str) -> str:
    """``ret.hybrid_fusion`` -> "hybrid fusion"; drop the namespace, humanise the tail."""
    tail = slug.split(".", 1)[-1]
    words = tail.replace("_", " ").split()
    # Drop filler joiners like "vs" (cross_vs_bi_encoders -> "cross bi encoders").
    return " ".join(w for w in words if w != "vs").strip()


def _topic_ids_from_questions(questions_dir: Path) -> list[str]:
    ids: list[str] = []
    if not questions_dir.exists():
        return ids
    for path in sorted(questions_dir.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for q in data.get("questions", []):
            ids.extend(str(t) for t in q.get("topic_ids", []))
    return ids


def _load_seed(seed_file: Path) -> list[str]:
    if not seed_file.exists():
        return []
    data = yaml.safe_load(seed_file.read_text(encoding="utf-8")) or {}
    return [str(t) for t in data.get("terms", [])]


def build_keyterms(
    *,
    questions_dir: Path = QUESTIONS_DIR,
    seed_file: Path = SEED_FILE,
    limit: int = MAX_KEYTERMS,
) -> list[str]:
    """Return the deduped STT keyterm list (seed first, then derived), bounded by ``limit``.

    Dedup is case-insensitive; the first-seen spelling wins, so the curated seed's
    casing (QLoRA) beats a derived "qlora". Ordering: seed terms first (highest
    value), then derived phrases, each alphabetised for stability.
    """
    seed = _load_seed(seed_file)
    derived = sorted({_slug_to_phrase(s) for s in _topic_ids_from_questions(questions_dir)})

    out: list[str] = []
    seen: set[str] = set()
    for term in [*seed, *derived]:
        term = term.strip()
        key = term.casefold()
        if term and key not in seen:
            seen.add(key)
            out.append(term)
    return out[:limit]
