"""Tests for barge-in helpers (app/voice/barge_in.py)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.voice.barge_in import (
    interruption_log_fields,
    interruption_settings,
    spoken_text_from_chat_items,
)


@dataclass
class _FakeItem:
    role: str
    text_content: str | None


@dataclass
class _FakeHandle:
    interrupted: bool
    chat_items: list[Any] = field(default_factory=list)


def test_interruption_settings_defaults_enabled_vad() -> None:
    opts = interruption_settings(min_words=2, min_duration=0.5)
    assert opts == {
        "enabled": True,
        "mode": "vad",
        "min_words": 2,
        "min_duration": 0.5,
    }


def test_interruption_settings_clamps_negatives_and_honours_disable() -> None:
    opts = interruption_settings(min_words=-5, min_duration=-1.0, enabled=False)
    assert opts["enabled"] is False
    assert opts["min_words"] == 0
    assert opts["min_duration"] == 0.0


def test_spoken_text_joins_assistant_only() -> None:
    items = [
        _FakeItem(role="assistant", text_content="Design a RAG"),
        _FakeItem(role="user", text_content="wait, hold on"),  # must be ignored
        _FakeItem(role="assistant", text_content="system for"),
    ]
    assert spoken_text_from_chat_items(items) == "Design a RAG system for"


def test_spoken_text_skips_empty_and_strips() -> None:
    items = [
        _FakeItem(role="assistant", text_content="  Hello  "),
        _FakeItem(role="assistant", text_content=None),
        _FakeItem(role="assistant", text_content=""),
    ]
    assert spoken_text_from_chat_items(items) == "Hello"


def test_log_fields_none_when_not_interrupted() -> None:
    handle = _FakeHandle(interrupted=False, chat_items=[_FakeItem("assistant", "unused")])
    assert interruption_log_fields(handle) is None


def test_log_fields_reports_spoken_words_and_text_on_interrupt() -> None:
    # The committed message is already trimmed by the framework to played audio;
    # here it is "Design a low-latency" (3 whitespace tokens — the hyphenated
    # word counts once) before the candidate cut in.
    handle = _FakeHandle(
        interrupted=True,
        chat_items=[_FakeItem("assistant", "Design a low-latency")],
    )
    fields = interruption_log_fields(handle)
    assert fields == {"spoken_words": 3, "spoken_text": "Design a low-latency"}


def test_log_fields_handles_missing_chat_items() -> None:
    handle = _FakeHandle(interrupted=True, chat_items=[])
    assert interruption_log_fields(handle) == {"spoken_words": 0, "spoken_text": ""}
