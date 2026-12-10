"""Tests for the voice interview driver (app/voice/driver.py), with a fake LLM."""

from __future__ import annotations

import pytest

from app.agents.interview.state import Assessment, PlanItem
from app.voice.driver import VoiceInterviewDriver


class _FakeLLM:
    """Covers everything (strong) or nothing (weak), to steer the engine decider."""

    def __init__(self, *, strong: bool) -> None:
        self._strong = strong

    async def assess(self, *, question: str, required_points: list[str], answer: str) -> Assessment:
        covered = list(required_points) if self._strong else []
        return Assessment(covered=covered, missing=[], quality="strong" if self._strong else "weak")

    async def say(self, *, intent: str, question: str, note: str = "") -> str:
        return f"[{intent}] Could you go deeper on that?"


def _plan(n: int) -> list[PlanItem]:
    return [
        PlanItem(
            question_id=f"q{i}",
            text=f"Question {i} text",
            required_points=["a", "b"],
            rubric="",
        )
        for i in range(n)
    ]


def test_opening_asks_first_question() -> None:
    d = VoiceInterviewDriver(_FakeLLM(strong=True), _plan(2), now_fn=lambda: 0.0)
    opening = d.opening()
    assert "Question 0 text" in opening
    assert d.transcript[-1] == {"speaker": "interviewer", "text": opening}
    assert not d.done


async def test_strong_answers_advance_then_close() -> None:
    d = VoiceInterviewDriver(_FakeLLM(strong=True), _plan(2), now_fn=lambda: 0.0)
    d.opening()

    r1 = await d.reply("A thorough answer covering a and b.")
    assert r1 is not None and "Question 1 text" in r1  # moved on to q1
    assert not d.done

    r2 = await d.reply("Another thorough answer.")
    assert r2 is not None and "feedback" in r2.lower()  # closing line
    assert d.done

    assert await d.reply("anything") is None  # nothing left to say


async def test_weak_answer_triggers_followup_not_advance() -> None:
    d = VoiceInterviewDriver(_FakeLLM(strong=False), _plan(2), now_fn=lambda: 0.0)
    d.opening()
    line = await d.reply("um, not sure")
    assert line is not None and line.startswith("[")  # a follow-up/hint line from the engine
    assert not d.done  # still on question 0
    # The candidate turn + the interviewer follow-up are both in the transcript.
    assert d.transcript[-2]["speaker"] == "candidate"
    assert d.transcript[-1]["speaker"] == "interviewer"


async def test_thinking_request_acknowledged_without_scoring() -> None:
    # A weak-LLM driver would emit a "[...]" follow-up if the engine ran; the
    # thinking ack proves it short-circuited before assessing the filler.
    d = VoiceInterviewDriver(_FakeLLM(strong=False), _plan(2), now_fn=lambda: 0.0)
    d.opening()
    before = list(d.transcript)
    line = await d.reply("umm, give me a sec")
    assert line == "Sure, take your time."
    assert not d.done  # still on question 0
    assert d.transcript == before  # filler not recorded as an answer


async def test_candidate_turns_are_tagged_with_question_id() -> None:
    # Scoring groups answers by question_id, so each candidate transcript entry
    # must carry the id of the question it answered.
    d = VoiceInterviewDriver(_FakeLLM(strong=False), _plan(2), now_fn=lambda: 0.0)
    d.opening()
    await d.reply("an answer to the first question")
    candidate_turns = [t for t in d.transcript if t["speaker"] == "candidate"]
    assert candidate_turns and candidate_turns[-1]["q"] == "q0"


def test_empty_plan_rejected() -> None:
    with pytest.raises(ValueError):
        VoiceInterviewDriver(_FakeLLM(strong=True), [])
