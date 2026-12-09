"""Interview engine state, plan items, and the injected LLM protocol.

The graph is transport-agnostic (chat now, voice in M5) and LLM-agnostic: the
wording (ask/follow-up/hint) and the live assessment come through ``InterviewLLM``,
so tests drive the engine with a fake and the real personas/assessor (M3-T5/T6)
plug in without touching the graph.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol, TypedDict

Quality = Literal["strong", "partial", "weak", "stuck"]


class PlanItem(TypedDict):
    question_id: str
    text: str
    required_points: list[str]
    rubric: str


class InterviewState(TypedDict):
    plan: list[PlanItem]
    current: int
    coverage: dict[int, list[str]]  # covered required-points per question index
    followups: dict[int, int]  # interviewer re-prompts used per question index
    persona: str
    planned_minutes: int
    started_epoch: float
    transcript: list[dict[str, str]]  # [{speaker, text}]
    pending_answer: str
    last_quality: str
    done: bool


@dataclass(frozen=True)
class Assessment:
    covered: list[str]
    missing: list[str]
    quality: Quality


class InterviewLLM(Protocol):
    async def assess(
        self, *, question: str, required_points: list[str], answer: str
    ) -> Assessment: ...
    async def say(self, *, intent: str, question: str, note: str = "") -> str: ...


def build_initial_state(
    *, plan: list[PlanItem], persona: str, planned_minutes: int, now_epoch: float
) -> InterviewState:
    return InterviewState(
        plan=plan,
        current=0,
        coverage={},
        followups={},
        persona=persona,
        planned_minutes=planned_minutes,
        started_epoch=now_epoch,
        transcript=[],
        pending_answer="",
        last_quality="",
        done=False,
    )
