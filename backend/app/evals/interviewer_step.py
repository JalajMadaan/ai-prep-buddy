"""One interviewer step on a scripted partial conversation (for promptfoo).

Given a question, its required points, and the turns so far, this assesses the
candidate's answer, runs the engine's deterministic decider, and returns the
interviewer's next line — exactly the logic the live engine uses, but stateless
so promptfoo can script it over HTTP (docs/05 §6.1).
"""

from __future__ import annotations

import time
from collections.abc import Callable

from app.agents.interview.engine import make_decider
from app.agents.interview.state import InterviewLLM, InterviewState, PlanItem


async def interviewer_step(
    *,
    llm: InterviewLLM,
    question: str,
    required_points: list[str],
    turns: list[dict[str, str]],
    planned_minutes: int = 20,
    now_fn: Callable[[], float] = time.time,
) -> str:
    """Return the interviewer's next line (empty string if the decision is to move on)."""
    candidate_answer = "\n".join(t["text"] for t in turns if t.get("speaker") == "candidate")
    prior_reprompts = sum(1 for t in turns if t.get("speaker") == "interviewer")

    assessment = await llm.assess(
        question=question, required_points=required_points, answer=candidate_answer
    )
    state = InterviewState(
        plan=[
            PlanItem(
                question_id="script", text=question, required_points=required_points, rubric=""
            )
        ],
        current=0,
        coverage={0: assessment.covered},
        followups={0: prior_reprompts},
        persona="",
        planned_minutes=planned_minutes,
        started_epoch=now_fn(),
        transcript=[],
        pending_answer=candidate_answer,
        last_quality=assessment.quality,
        done=False,
    )
    decision = make_decider(now_fn)(state)
    if decision == "next":
        return ""  # moving on to the next question — no follow-up line
    return await llm.say(intent=decision, question=question)
