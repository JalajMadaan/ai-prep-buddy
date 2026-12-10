"""Load a short interview plan for a voice mock (M5-T2).

Reads the interview question bank and returns a few questions (with their
required points) as engine ``PlanItem``s, so the voice agent drives the same
question/rubric structure as the chat interview.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from app.agents.interview.state import PlanItem

# backend/app/voice/questions.py -> parents[3] is the repo root.
_ROOT = Path(__file__).resolve().parents[3]
INTERVIEW_QUESTIONS = _ROOT / "content" / "questions" / "interview.yaml"


def load_voice_plan(
    *,
    round_: str = "genai_system_design",
    limit: int = 3,
    path: Path = INTERVIEW_QUESTIONS,
) -> list[PlanItem]:
    """Return up to ``limit`` questions for ``round_`` as PlanItems (in file order)."""
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    plan: list[PlanItem] = []
    for q in data.get("questions", []):
        if round_ and q.get("round") != round_:
            continue
        answer = q.get("answer") or {}
        plan.append(
            PlanItem(
                question_id=str(q.get("key", "")),
                text=str(q["text"]),
                required_points=[str(p) for p in answer.get("required_points", [])],
                rubric=str(q.get("rubric", "")),
            )
        )
        if len(plan) >= limit:
            break
    return plan
