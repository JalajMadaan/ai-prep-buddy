"""Groq-backed InterviewLLM: persona wording (M3-T5) + live assessment (M3-T6)."""

from __future__ import annotations

from pydantic import BaseModel

from app.agents.interview.state import Assessment, Quality
from app.llm.gateway import Gateway
from app.prompts.registry import render_prompt

PERSONAS = ("strict", "cto", "friendly")
MAX_WORDS = 80


class AssessorResult(BaseModel):
    covered: list[str] = []
    missing: list[str] = []
    quality: Quality = "partial"


def _cap_words(text: str, limit: int = MAX_WORDS) -> str:
    """Safety net for the <=80-words rule, beyond the prompt instruction."""
    words = text.split()
    if len(words) <= limit:
        return text
    return " ".join(words[:limit]) + "…"


class GroqInterviewLLM:
    """Real interviewer: wording via persona prompts; assessment added in M3-T6."""

    def __init__(self, gateway: Gateway, *, persona: str = "strict") -> None:
        if persona not in PERSONAS:
            raise ValueError(f"Unknown persona: {persona}")
        self._gateway = gateway
        self._persona = persona

    async def say(self, *, intent: str, question: str, note: str = "") -> str:
        prompt = render_prompt(
            f"interviewer/{self._persona}", 1, intent=intent, question=question, note=note
        )
        result = await self._gateway.complete([{"role": "user", "content": prompt}], alias="fast")
        return _cap_words(result.text.strip())

    async def assess(self, *, question: str, required_points: list[str], answer: str) -> Assessment:
        prompt = render_prompt(
            "assessor", 1, question=question, required_points=required_points, answer=answer
        )
        result = await self._gateway.structured(
            [{"role": "user", "content": prompt}], AssessorResult, alias="fast"
        )
        return Assessment(covered=result.covered, missing=result.missing, quality=result.quality)
