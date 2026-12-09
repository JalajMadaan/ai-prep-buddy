"""The interview judge: score one answer per rubric dimension, with evidence.

The judge is the expensive, calibrated half of the "steer during, score after"
split (the cheap live assessor is in ``agents/interview``). It runs once per
question on the finished transcript using the ``judge`` model alias, and every
score must be backed by a verbatim quote from the candidate (verified later by
``evidence_is_valid``) so a hallucinated justification can be detected.

``JUDGE_VERSION`` is the idempotency key for stored scores: bump it when the
prompt or scoring logic changes so a re-score replaces old rows rather than
mixing versions.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.llm.gateway import Gateway
from app.prompts.registry import render_prompt

JUDGE_VERSION = "judge-v1"


class DimensionScore(BaseModel):
    key: str
    score: int = Field(ge=1, le=5)
    rationale: str = ""
    evidence: str = ""  # verbatim quote from the candidate answer


class JudgeResult(BaseModel):
    dimensions: list[DimensionScore] = []
    summary: str = ""


class Judge:
    """Score a single (question, answer) against a rubric via the judge alias."""

    def __init__(self, gateway: Gateway, *, version: str = JUDGE_VERSION) -> None:
        self._gateway = gateway
        self.version = version

    async def score(
        self,
        *,
        question: str,
        answer: str,
        dimensions: list[dict[str, Any]],
        anchors: dict[str, Any],
        required_points: list[str] | None = None,
    ) -> JudgeResult:
        prompt = render_prompt(
            "judge",
            1,
            question=question,
            answer=answer,
            dimensions=dimensions,
            anchors=anchors,
            required_points=required_points or [],
        )
        return await self._gateway.structured(
            [{"role": "user", "content": prompt}], JudgeResult, alias="judge"
        )
