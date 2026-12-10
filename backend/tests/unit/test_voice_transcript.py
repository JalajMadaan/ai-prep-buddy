"""Unit tests for the voice-transcript question-id mapping."""

from __future__ import annotations

import uuid

from app.services.voice_transcript import question_uuid


def test_question_uuid_is_deterministic_v5() -> None:
    a = question_uuid("q_rag_design")
    assert a == question_uuid("q_rag_design")  # stable across calls
    assert isinstance(a, uuid.UUID) and a.version == 5


def test_question_uuid_distinct_per_key() -> None:
    assert question_uuid("q_rag_design") != question_uuid("q_eval_harness")
