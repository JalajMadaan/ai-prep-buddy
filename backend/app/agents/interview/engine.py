"""The LangGraph interview engine: a state machine with deterministic rules.

Flow: plan -> ask -> await_answer (human interrupt) -> assess -> decide ->
{follow_up | hint | next | wrap_up}. Deterministic ``decide`` rules wrap the LLM
(docs/02 §3.4): move on at >=80% rubric coverage, at most 2 re-prompts per
question, hint only when the candidate is stuck, wrap up near the time limit.
The checkpointer persists state per ``thread_id`` so a session survives restarts.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any, Literal

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from app.agents.interview.state import InterviewLLM, InterviewState

COVERAGE_THRESHOLD = 0.8
MAX_FOLLOWUPS = 2
WRAP_UP_BUFFER_MIN = 2

Decision = Literal["follow_up", "hint", "next", "wrap_up"]


def make_decider(now_fn: Callable[[], float]) -> Callable[[InterviewState], Decision]:
    """Build the deterministic decision function (closes over a clock for testing)."""

    def decide(state: InterviewState) -> Decision:
        elapsed_min = (now_fn() - state["started_epoch"]) / 60.0
        if elapsed_min >= state["planned_minutes"] - WRAP_UP_BUFFER_MIN:
            return "wrap_up"

        idx = state["current"]
        required = state["plan"][idx]["required_points"]
        covered = set(state["coverage"].get(idx, []))
        ratio = len(covered & set(required)) / len(required) if required else 1.0
        used = state["followups"].get(idx, 0)

        if state["last_quality"] == "stuck":
            return "hint" if used < MAX_FOLLOWUPS else "next"
        if ratio >= COVERAGE_THRESHOLD:
            return "next"
        if used < MAX_FOLLOWUPS:
            return "follow_up"
        return "next"

    return decide


def build_interview_graph(
    llm: InterviewLLM,
    *,
    checkpointer: Any = None,
    now_fn: Callable[[], float] = time.time,
) -> Any:
    """Compile the interview graph. Inject a checkpointer (MemorySaver in tests,
    a Postgres saver in prod) and a clock."""

    async def plan_node(state: InterviewState) -> dict[str, Any]:
        return {"current": 0, "coverage": {}, "followups": {}, "done": False}

    async def ask_node(state: InterviewState) -> dict[str, Any]:
        item = state["plan"][state["current"]]
        line = await llm.say(intent="ask", question=item["text"])
        entry = {"speaker": "interviewer", "text": line, "q": item["question_id"]}
        return {"transcript": [*state["transcript"], entry]}

    async def await_answer_node(state: InterviewState) -> dict[str, Any]:
        item = state["plan"][state["current"]]
        answer = interrupt({"question": item["text"]})
        entry = {"speaker": "candidate", "text": answer, "q": item["question_id"]}
        return {"pending_answer": answer, "transcript": [*state["transcript"], entry]}

    async def assess_node(state: InterviewState) -> dict[str, Any]:
        item = state["plan"][state["current"]]
        result = await llm.assess(
            question=item["text"],
            required_points=item["required_points"],
            answer=state["pending_answer"],
        )
        coverage = dict(state["coverage"])
        coverage[state["current"]] = result.covered
        return {"coverage": coverage, "last_quality": result.quality}

    async def _reprompt(state: InterviewState, intent: str) -> dict[str, Any]:
        idx = state["current"]
        followups = dict(state["followups"])
        followups[idx] = followups.get(idx, 0) + 1
        item = state["plan"][idx]
        line = await llm.say(intent=intent, question=item["text"])
        entry = {"speaker": "interviewer", "text": line, "q": item["question_id"]}
        return {"followups": followups, "transcript": [*state["transcript"], entry]}

    async def follow_up_node(state: InterviewState) -> dict[str, Any]:
        return await _reprompt(state, "follow_up")

    async def hint_node(state: InterviewState) -> dict[str, Any]:
        return await _reprompt(state, "hint")

    async def next_node(state: InterviewState) -> dict[str, Any]:
        return {"current": state["current"] + 1}

    async def wrap_up_node(state: InterviewState) -> dict[str, Any]:
        line = await llm.say(intent="wrap_up", question="")
        entry = {"speaker": "interviewer", "text": line, "q": ""}
        return {"done": True, "transcript": [*state["transcript"], entry]}

    decide = make_decider(now_fn)

    def route_after_next(state: InterviewState) -> Literal["ask", "wrap_up"]:
        return "ask" if state["current"] < len(state["plan"]) else "wrap_up"

    builder = StateGraph(InterviewState)
    builder.add_node("plan", plan_node)
    builder.add_node("ask", ask_node)
    builder.add_node("await_answer", await_answer_node)
    builder.add_node("assess", assess_node)
    builder.add_node("follow_up", follow_up_node)
    builder.add_node("hint", hint_node)
    builder.add_node("next", next_node)
    builder.add_node("wrap_up", wrap_up_node)

    builder.add_edge(START, "plan")
    builder.add_edge("plan", "ask")
    builder.add_edge("ask", "await_answer")
    builder.add_edge("await_answer", "assess")
    builder.add_conditional_edges(
        "assess",
        decide,
        {"follow_up": "follow_up", "hint": "hint", "next": "next", "wrap_up": "wrap_up"},
    )
    builder.add_edge("follow_up", "await_answer")
    builder.add_edge("hint", "await_answer")
    builder.add_conditional_edges("next", route_after_next, {"ask": "ask", "wrap_up": "wrap_up"})
    builder.add_edge("wrap_up", END)

    return builder.compile(checkpointer=checkpointer or MemorySaver())
