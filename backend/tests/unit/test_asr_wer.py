"""Tests for the ASR WER tooling (evals/asr/wer.py + dataset.py).

jiwer lives in the ``evals`` dependency group, so these are skipped under the
default ``make check`` env and run when that group is installed (CI / locally
after ``uv sync --group evals``).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

pytest.importorskip("jiwer")

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "evals"))

from asr.dataset import parse_examples  # noqa: E402
from asr.wer import corpus_wer, keyterm_comparison, wer  # noqa: E402


def test_wer_identical_is_zero() -> None:
    assert wer("hello world", "hello world") == 0.0


def test_wer_single_substitution() -> None:
    assert wer("hello world", "hello there") == pytest.approx(0.5)  # 1 sub / 2 words


def test_wer_deletion() -> None:
    assert wer("a b c d", "a b c") == pytest.approx(0.25)  # 1 deletion / 4 words


def test_wer_ignores_case_and_punctuation() -> None:
    assert wer("QLoRA.", "qlora") == 0.0


def test_corpus_wer_pools_errors_over_pairs() -> None:
    # one error ("d"->"x") across four total words
    assert corpus_wer(["a b", "c d"], ["a b", "c x"]) == pytest.approx(0.25)


def test_corpus_wer_empty_is_zero() -> None:
    assert corpus_wer([], []) == 0.0


def test_corpus_wer_length_mismatch_raises() -> None:
    with pytest.raises(ValueError):
        corpus_wer(["a"], ["a", "b"])


def test_keyterm_comparison_shows_improvement() -> None:
    refs = ["qlora", "hnsw index"]
    with_kt = ["qlora", "hnsw index"]  # perfect
    without_kt = ["q laura", "hns w index"]  # mis-heard jargon
    cmp = keyterm_comparison(refs, with_kt, without_kt)
    assert cmp.n_with == 2 and cmp.n_without == 2
    assert cmp.wer_with_keyterms == 0.0
    assert cmp.wer_without_keyterms is not None and cmp.wer_without_keyterms > 0.0
    assert cmp.improvement is not None and cmp.improvement > 0.0  # keyterms helped


def test_keyterm_comparison_skips_untranscribed() -> None:
    refs = ["a", "b", "c"]
    with_kt = ["a", None, "c"]  # middle not transcribed with keyterms
    without_kt = ["a", "b", None]
    cmp = keyterm_comparison(refs, with_kt, without_kt)
    assert cmp.n_with == 2 and cmp.n_without == 2


def test_parse_examples_ignores_comments_and_optional_fields() -> None:
    lines = [
        "# a comment",
        "",
        '{"id": "x", "audio": "a.wav", "reference": "hello", "domain": "d"}',
        '{"id": "y", "audio": "b.wav", "reference": "world"}',
    ]
    examples = parse_examples(lines)
    assert [e.id for e in examples] == ["x", "y"]
    assert examples[0].domain == "d"
    assert examples[1].domain == ""
    assert examples[0].hyp_with_keyterms is None
