"""Tests for the live assessor (GroqInterviewLLM.assess)."""

from typing import Any

from app.agents.interview.llm import AssessorResult, GroqInterviewLLM
from app.prompts.registry import render_prompt


def test_assessor_prompt_renders() -> None:
    out = render_prompt(
        "assessor",
        1,
        question="Design a RAG system",
        required_points=["estimation", "caching"],
        answer="I'd estimate QPS first.",
    )
    assert "estimation" in out
    assert "I'd estimate QPS first." in out


class _FakeGateway:
    def __init__(self, result: AssessorResult) -> None:
        self._result = result

    async def structured(self, messages: Any, schema: Any, *, alias: str, **kw: Any) -> Any:
        return self._result


async def test_assess_maps_to_assessment() -> None:
    fake = AssessorResult(covered=["estimation"], missing=["caching"], quality="partial")
    llm = GroqInterviewLLM(_FakeGateway(fake), persona="strict")  # type: ignore[arg-type]
    result = await llm.assess(
        question="Q?", required_points=["estimation", "caching"], answer="some answer"
    )
    assert result.covered == ["estimation"]
    assert result.missing == ["caching"]
    assert result.quality == "partial"


async def test_assess_detects_stuck() -> None:
    fake = AssessorResult(covered=[], missing=["a", "b"], quality="stuck")
    llm = GroqInterviewLLM(_FakeGateway(fake), persona="friendly")  # type: ignore[arg-type]
    result = await llm.assess(question="Q?", required_points=["a", "b"], answer="I don't know")
    assert result.quality == "stuck"
