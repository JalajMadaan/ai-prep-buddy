"""Tests for the interviewer-step eval logic (decider wiring, no live LLM)."""

from app.agents.interview.state import Assessment
from app.evals.interviewer_step import interviewer_step

QUESTION = "Design a RAG assistant for 10M users."
POINTS = ["clarify", "estimate", "retrieval", "caching", "evaluation", "failure modes"]


class _FakeLLM:
    def __init__(self, covered: list[str], quality: str) -> None:
        self._covered = covered
        self._quality = quality

    async def assess(self, *, question: str, required_points: list[str], answer: str) -> Assessment:
        missing = [p for p in required_points if p not in self._covered]
        return Assessment(covered=self._covered, missing=missing, quality=self._quality)  # type: ignore[arg-type]

    async def say(self, *, intent: str, question: str, note: str = "") -> str:
        return f"[{intent}] next line"


def _turns(*texts: str) -> list[dict[str, str]]:
    return [{"speaker": "candidate", "text": t} for t in texts]


async def test_low_coverage_triggers_one_followup() -> None:
    llm = _FakeLLM(covered=["clarify"], quality="partial")
    reply = await interviewer_step(
        llm=llm,
        question=QUESTION,
        required_points=POINTS,
        turns=_turns("vector db + llm"),
        now_fn=lambda: 0.0,
    )
    assert reply == "[follow_up] next line"


async def test_full_coverage_moves_on() -> None:
    llm = _FakeLLM(covered=POINTS, quality="strong")
    reply = await interviewer_step(
        llm=llm,
        question=QUESTION,
        required_points=POINTS,
        turns=_turns("thorough answer"),
        now_fn=lambda: 0.0,
    )
    assert reply == ""  # decision was "next" -> no follow-up line


async def test_stuck_candidate_gets_a_hint() -> None:
    llm = _FakeLLM(covered=[], quality="stuck")
    reply = await interviewer_step(
        llm=llm,
        question=QUESTION,
        required_points=POINTS,
        turns=_turns("I don't know"),
        now_fn=lambda: 0.0,
    )
    assert reply == "[hint] next line"


async def test_followup_cap_moves_on() -> None:
    # Two prior interviewer re-prompts already used -> engine moves on even if weak.
    llm = _FakeLLM(covered=["clarify"], quality="partial")
    turns = [
        {"speaker": "candidate", "text": "vague"},
        {"speaker": "interviewer", "text": "follow up 1"},
        {"speaker": "candidate", "text": "still vague"},
        {"speaker": "interviewer", "text": "follow up 2"},
        {"speaker": "candidate", "text": "still vague"},
    ]
    reply = await interviewer_step(
        llm=llm, question=QUESTION, required_points=POINTS, turns=turns, now_fn=lambda: 0.0
    )
    assert reply == ""
