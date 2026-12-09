"""Tests for the LangGraph interview engine: transitions, cap, time, resume."""

from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from app.agents.interview.engine import build_interview_graph, make_decider
from app.agents.interview.state import Assessment, InterviewState, PlanItem, build_initial_state


class FakeLLM:
    """Returns queued assessments; records the interviewer line intents."""

    def __init__(self, assessments: list[Assessment]) -> None:
        self._assessments = list(assessments)
        self.intents: list[str] = []

    async def assess(self, *, question: str, required_points: list[str], answer: str) -> Assessment:
        return self._assessments.pop(0)

    async def say(self, *, intent: str, question: str, note: str = "") -> str:
        self.intents.append(intent)
        return f"[{intent}] {question}"


def _plan(n: int = 1) -> list[PlanItem]:
    return [
        PlanItem(
            question_id=f"q{i}",
            text=f"Question {i}?",
            required_points=["a", "b"],
            rubric="interview_ml_fundamentals",
        )
        for i in range(n)
    ]


def _state(plan: list[PlanItem], *, minutes: int = 20, now: float = 0.0) -> InterviewState:
    return build_initial_state(plan=plan, persona="strict", planned_minutes=minutes, now_epoch=now)


def _cfg(thread: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": thread}}


# ---------- decide() rules (direct) ----------


def _decider(now: float = 0.0):
    return make_decider(lambda: now)


def _decide_state(**over: Any) -> InterviewState:
    base = _state(_plan(1))
    base.update(over)  # type: ignore[typeddict-item]
    return base


def test_decide_wraps_up_near_time_limit() -> None:
    decide = _decider(now=19 * 60)  # 19 min into a 20 min session (buffer 2)
    assert decide(_decide_state(coverage={0: []})) == "wrap_up"


def test_decide_next_when_covered() -> None:
    decide = _decider()
    assert decide(_decide_state(coverage={0: ["a", "b"]})) == "next"


def test_decide_follow_up_when_missing_with_budget() -> None:
    decide = _decider()
    assert decide(_decide_state(coverage={0: ["a"]}, followups={0: 0})) == "follow_up"


def test_decide_next_after_followup_cap() -> None:
    decide = _decider()
    assert decide(_decide_state(coverage={0: ["a"]}, followups={0: 2})) == "next"


def test_decide_hint_when_stuck() -> None:
    decide = _decider()
    assert decide(_decide_state(coverage={0: []}, last_quality="stuck", followups={0: 0})) == "hint"


# ---------- graph (end to end with a fake LLM) ----------


async def test_covered_answer_finishes_interview() -> None:
    llm = FakeLLM([Assessment(covered=["a", "b"], missing=[], quality="strong")])
    graph = build_interview_graph(llm, checkpointer=MemorySaver(), now_fn=lambda: 0.0)
    cfg = _cfg("t-cov")

    first = await graph.ainvoke(_state(_plan(1)), cfg)
    assert "__interrupt__" in first  # paused awaiting the answer

    final = await graph.ainvoke(Command(resume="my answer"), cfg)
    assert final["done"] is True
    assert "ask" in llm.intents and "wrap_up" in llm.intents


async def test_missing_points_trigger_followup() -> None:
    llm = FakeLLM([Assessment(covered=["a"], missing=["b"], quality="partial")])
    graph = build_interview_graph(llm, checkpointer=MemorySaver(), now_fn=lambda: 0.0)
    cfg = _cfg("t-fu")

    await graph.ainvoke(_state(_plan(1)), cfg)
    resumed = await graph.ainvoke(Command(resume="partial answer"), cfg)
    assert "__interrupt__" in resumed  # a follow-up re-prompts, pausing again
    assert "follow_up" in llm.intents


async def test_resume_after_restart_with_shared_checkpointer() -> None:
    saver = MemorySaver()
    llm = FakeLLM([Assessment(covered=["a", "b"], missing=[], quality="strong")])
    cfg = _cfg("t-resume")

    graph1 = build_interview_graph(llm, checkpointer=saver, now_fn=lambda: 0.0)
    await graph1.ainvoke(_state(_plan(1)), cfg)

    # A fresh graph sharing the same checkpointer resumes the paused thread.
    graph2 = build_interview_graph(llm, checkpointer=saver, now_fn=lambda: 0.0)
    final = await graph2.ainvoke(Command(resume="answer after restart"), cfg)
    assert final["done"] is True
    assert any(t["text"] == "answer after restart" for t in final["transcript"])
