"""Tests for the STT keyterm glossary (app/voice/glossary.py)."""

from __future__ import annotations

from pathlib import Path

from app.voice.glossary import build_keyterms


def test_real_glossary_merges_seed_and_question_bank() -> None:
    terms = build_keyterms()
    lower = {t.casefold() for t in terms}
    # Curated seed terms present (STT-mangled acronyms/names).
    assert "qlora" in lower and "hnsw" in lower and "qdrant" in lower
    # Derived from question-bank topic_ids: ret.hybrid_fusion -> "hybrid fusion".
    assert "hybrid fusion" in lower
    assert "chunking" in lower  # rag.chunking tail
    # No raw slugs leaked through.
    assert not any("." in t for t in terms)
    assert len(terms) <= 100


def test_dedup_is_case_insensitive_seed_casing_wins(tmp_path: Path) -> None:
    qdir = tmp_path / "questions"
    qdir.mkdir()
    # A topic_id whose phrase collides with a seed term in different casing.
    (qdir / "q.yaml").write_text(
        "questions:\n  - topic_ids: [x.qlora, y.custom_term]\n", encoding="utf-8"
    )
    seed = tmp_path / "seed.yaml"
    seed.write_text("terms:\n  - QLoRA\n", encoding="utf-8")

    terms = build_keyterms(questions_dir=qdir, seed_file=seed)
    # "QLoRA" (seed casing) kept once; derived "qlora" deduped away.
    assert terms.count("QLoRA") == 1
    assert "qlora" not in terms
    assert "custom term" in terms  # y.custom_term -> "custom term"


def test_limit_is_respected(tmp_path: Path) -> None:
    seed = tmp_path / "seed.yaml"
    seed.write_text("terms:\n" + "".join(f"  - term{i}\n" for i in range(50)), encoding="utf-8")
    terms = build_keyterms(questions_dir=tmp_path / "none", seed_file=seed, limit=10)
    assert len(terms) == 10


def test_missing_sources_yield_empty() -> None:
    terms = build_keyterms(questions_dir=Path("nope"), seed_file=Path("nope.yaml"))
    assert terms == []
