"""Tests for streaming sentence aggregation (app/voice/sentences.py)."""

from __future__ import annotations

from app.voice.sentences import SentenceAggregator, tts_safe


def test_emits_sentences_as_they_complete() -> None:
    agg = SentenceAggregator()
    # Partial chunk: no complete sentence yet.
    assert agg.push("Let's design ") == []
    # Completing the first sentence and starting a second.
    out = agg.push("a RAG system. First, ")
    assert out == ["Let's design a RAG system."]
    # "First, " is still buffered, so it leads the next completed sentence.
    out = agg.push("clarify requirements. Then estimate load! Next?")
    assert out == ["First, clarify requirements.", "Then estimate load!"]
    # "Next?" has no trailing whitespace yet, so it waits for flush.
    assert agg.flush() == "Next?"


def test_flush_returns_unterminated_tail_once() -> None:
    agg = SentenceAggregator()
    assert agg.push("no terminator here") == []
    assert agg.flush() == "no terminator here"
    assert agg.flush() is None  # consumed


def test_question_and_exclamation_are_boundaries() -> None:
    agg = SentenceAggregator()
    assert agg.push("Why hybrid retrieval? Because BM25 helps. ") == [
        "Why hybrid retrieval?",
        "Because BM25 helps.",
    ]


def test_decimal_numbers_do_not_split_mid_sentence() -> None:
    # "1.2s" has a period but no following whitespace, so it is not a boundary.
    agg = SentenceAggregator()
    assert agg.push("Target 1.2s to first audio. ") == ["Target 1.2s to first audio."]


def test_tts_safe_spells_out_xml_special_chars() -> None:
    # The `<` would break Azure's SSML (400); it must be spelled out.
    assert tts_safe("Target < 1.2s") == "Target less than 1.2s"
    assert tts_safe("a > b & c") == "a greater than b and c"
    assert "<" not in tts_safe("x<y") and ">" not in tts_safe("x>y")
    assert tts_safe("no specials here") == "no specials here"
