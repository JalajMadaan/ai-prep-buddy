"""Tests for persona prompts and the interviewer wording (say)."""

from typing import Any

import pytest

from app.agents.interview.llm import PERSONAS, GroqInterviewLLM
from app.prompts.registry import render_prompt


@pytest.mark.parametrize("persona", PERSONAS)
def test_persona_prompt_renders_per_intent(persona: str) -> None:
    ask = render_prompt(
        f"interviewer/{persona}", 1, intent="ask", question="Why sqrt(d_k)?", note=""
    )
    assert "Why sqrt(d_k)?" in ask

    follow = render_prompt(
        f"interviewer/{persona}", 1, intent="follow_up", question="Q?", note="estimation"
    )
    assert "estimation" in follow


def test_unknown_persona_rejected() -> None:
    with pytest.raises(ValueError, match="persona"):
        GroqInterviewLLM(gateway=None, persona="nope")  # type: ignore[arg-type]


class _FakeResult:
    def __init__(self, text: str) -> None:
        self.text = text


class _FakeGateway:
    def __init__(self, text: str) -> None:
        self._text = text

    async def complete(self, messages: Any, *, alias: str, **kw: Any) -> _FakeResult:
        return _FakeResult(self._text)


async def test_say_caps_at_80_words() -> None:
    long_line = " ".join(["word"] * 120)
    llm = GroqInterviewLLM(_FakeGateway(long_line), persona="strict")  # type: ignore[arg-type]
    out = await llm.say(intent="ask", question="Q?")
    assert len(out.split()) <= 80


async def test_say_returns_model_text() -> None:
    llm = GroqInterviewLLM(_FakeGateway("Design it for 10M users."), persona="cto")  # type: ignore[arg-type]
    out = await llm.say(intent="ask", question="Design a RAG system")
    assert out == "Design it for 10M users."
