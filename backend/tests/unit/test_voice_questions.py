"""Tests for the voice plan loader (app/voice/questions.py)."""

from __future__ import annotations

from pathlib import Path

from app.voice.questions import load_voice_plan


def test_loads_real_round_with_required_points() -> None:
    plan = load_voice_plan(round_="genai_system_design", limit=2)
    assert 1 <= len(plan) <= 2
    first = plan[0]
    assert first["text"] and isinstance(first["required_points"], list)
    assert first["required_points"]  # system-design questions carry required points


def test_round_filter_and_limit(tmp_path: Path) -> None:
    yaml_text = """
questions:
  - key: a1
    round: genai_system_design
    text: "Q A"
    answer: {required_points: [x, y]}
  - key: b1
    round: ml_fundamentals
    text: "Q B"
    answer: {required_points: [z]}
  - key: a2
    round: genai_system_design
    text: "Q C"
    answer: {required_points: [w]}
"""
    p = tmp_path / "interview.yaml"
    p.write_text(yaml_text, encoding="utf-8")

    sd = load_voice_plan(round_="genai_system_design", limit=10, path=p)
    assert [q["question_id"] for q in sd] == ["a1", "a2"]  # ml_fundamentals excluded
    assert sd[0]["required_points"] == ["x", "y"]

    limited = load_voice_plan(round_="genai_system_design", limit=1, path=p)
    assert len(limited) == 1
