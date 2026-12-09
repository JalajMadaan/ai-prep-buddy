"""Simulated-candidate eval (docs/05 §4): bot-vs-engine interviews + judge scoring.

Each persona in ``datasets/sim_candidates.yaml`` plays the candidate side of the
real interview engine with a planted flaw; the final judge scores the transcript.
We then measure whether the judge CATCHES the planted flaws, ranks a strong
candidate above a weak one, and separates their scores.

    uv run --project backend python evals/sim_candidates_run.py --round genai_system_design \
        --questions 2 --limit 0

Limit: simulated candidates test whether the judge catches KNOWN flaws; they
cannot tell you how real humans phrase things (that's what human_grades is for).
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import yaml

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "backend"))

from langgraph.checkpoint.memory import MemorySaver  # noqa: E402
from langgraph.types import Command  # noqa: E402

from app.agents.interview.engine import build_interview_graph  # noqa: E402
from app.agents.interview.llm import GroqInterviewLLM  # noqa: E402
from app.agents.interview.state import PlanItem, build_initial_state  # noqa: E402
from app.evals.judge import Judge  # noqa: E402
from app.interview.rubrics import ROUND_RUBRIC  # noqa: E402
from app.llm.gateway import Gateway  # noqa: E402
from app.quiz.bank import load_bank  # noqa: E402

QUESTIONS_FILE = _ROOT / "content" / "questions" / "interview.yaml"
RUBRICS_FILE = _ROOT / "content" / "rubrics" / "interview.yaml"
PERSONAS_FILE = _ROOT / "evals" / "datasets" / "sim_candidates.yaml"
REPORTS = _ROOT / "evals" / "reports"
_LEVEL_RANK = {"weak": 0, "medium": 1, "strong": 2}


@dataclass
class PersonaResult:
    id: str
    level: str
    flaws: list[str]
    overall: float
    dim_scores: dict[str, float] = field(default_factory=dict)
    dim_rationales: dict[str, str] = field(default_factory=dict)
    expected: dict[str, tuple[int, int]] = field(default_factory=dict)
    expected_flags: list[str] = field(default_factory=list)


# ---- metrics (pure, unit-tested) ----


def planted_flaw_recall(results: list[PersonaResult]) -> float:
    """Share of planted-flaw signals the judge caught (low score in range, or flag named)."""
    total = 0
    caught = 0
    for r in results:
        for dim, (lo, hi) in r.expected.items():
            total += 1
            score = r.dim_scores.get(dim)
            if score is not None and lo <= score <= hi:
                caught += 1
        if r.expected_flags:
            total += 1
            text = " ".join(r.dim_rationales.values()).lower()
            if any(flag.lower() in text for flag in r.expected_flags):
                caught += 1
    return caught / total if total else 0.0


def rank_order_accuracy(results: list[PersonaResult]) -> float:
    """Fraction of (lower-level, higher-level) pairs where overall scores are ordered right."""
    pairs = 0
    correct = 0
    for a in results:
        for b in results:
            if _LEVEL_RANK[a.level] < _LEVEL_RANK[b.level]:
                pairs += 1
                if a.overall <= b.overall:
                    correct += 1
    return correct / pairs if pairs else 0.0


def score_separation(results: list[PersonaResult]) -> float:
    """Mean strong overall minus mean weak overall."""

    def mean_for(level: str) -> float:
        vals = [r.overall for r in results if r.level == level]
        return sum(vals) / len(vals) if vals else 0.0

    return mean_for("strong") - mean_for("weak")


# ---- running one persona through the engine ----


class SimulatedCandidate:
    """An LLM that answers the interviewer's questions with a planted behaviour."""

    def __init__(self, gateway: Gateway, style: str) -> None:
        self._gateway = gateway
        self._style = style

    async def answer(self, question: str) -> str:
        prompt = (
            "You are a candidate in a technical interview. Answer the interviewer's latest "
            f"message. Follow this behaviour exactly, even if it makes the answer worse: {self._style} "
            f"Keep it under 130 words.\n\nInterviewer: {question}"
        )
        # Cap tokens: some flaw personas (e.g. rambling) otherwise blow the
        # free-tier TPM budget with runaway answers.
        result = await self._gateway.complete(
            [{"role": "user", "content": prompt}], alias="fast", temperature=0.0, max_tokens=256
        )
        return result.text.strip()


def _last_interviewer(transcript: list[dict[str, str]]) -> str:
    for entry in reversed(transcript):
        if entry["speaker"] == "interviewer":
            return entry["text"]
    return ""


def _build_plan(round_type: str, n: int) -> tuple[list[PlanItem], list[dict], dict]:
    questions = load_bank(QUESTIONS_FILE).questions
    rubrics = {r.name: r for r in load_bank(RUBRICS_FILE).rubrics}
    rubric = rubrics[ROUND_RUBRIC[round_type]]
    dimensions = [d.model_dump() for d in rubric.dimensions]
    chosen = [q for q in questions if q.kind == "interview" and q.round == round_type][:n]
    plan: list[PlanItem] = [
        PlanItem(
            question_id=q.ext_key(),
            text=q.text,
            required_points=list(q.answer.get("required_points", [])),
            rubric=rubric.name,
        )
        for q in chosen
    ]
    return plan, dimensions, rubric.anchors


async def run_persona(
    persona: dict,
    plan: list[PlanItem],
    dimensions: list[dict],
    anchors: dict,
    *,
    judge: Judge,
    gateway: Gateway,
) -> PersonaResult:
    interviewer = GroqInterviewLLM(gateway, persona="strict")
    candidate = SimulatedCandidate(gateway, persona["style"])
    graph = build_interview_graph(interviewer, checkpointer=MemorySaver(), now_fn=lambda: 0.0)
    cfg = {"configurable": {"thread_id": persona["id"]}}

    state = await graph.ainvoke(
        build_initial_state(plan=plan, persona="strict", planned_minutes=30, now_epoch=0.0), cfg
    )
    for _ in range(len(plan) * 4 + 2):
        if state.get("done"):
            break
        answer = await candidate.answer(_last_interviewer(state["transcript"]))
        state = await graph.ainvoke(Command(resume=answer), cfg)

    # Group candidate answers by question and judge each, then roll up per dimension.
    answers: dict[str, list[str]] = {}
    for entry in state["transcript"]:
        if entry["speaker"] == "candidate" and entry.get("q"):
            answers.setdefault(entry["q"], []).append(entry["text"])

    dim_values: dict[str, list[float]] = {}
    dim_rationales: dict[str, str] = {}
    for item in plan:
        segment = "\n".join(answers.get(item["question_id"], [])).strip()
        if not segment:
            continue
        result = await judge.score(
            question=item["text"],
            answer=segment,
            dimensions=dimensions,
            anchors=anchors,
            required_points=item["required_points"],
        )
        for d in result.dimensions:
            dim_values.setdefault(d.key, []).append(float(d.score))
            dim_rationales[d.key] = d.rationale

    dim_scores = {k: sum(v) / len(v) for k, v in dim_values.items()}
    weights = {d["key"]: float(d.get("weight", 0.0)) for d in dimensions}
    total_w = sum(weights.get(k, 0.0) for k in dim_scores) or 1.0
    overall = sum(dim_scores[k] * weights.get(k, 0.0) for k in dim_scores) / total_w

    expected = {k: (int(v[0]), int(v[1])) for k, v in persona.get("expected", {}).items()}
    return PersonaResult(
        id=persona["id"],
        level=persona["level"],
        flaws=list(persona.get("flaws", [])),
        overall=round(overall, 2),
        dim_scores={k: round(v, 2) for k, v in dim_scores.items()},
        dim_rationales=dim_rationales,
        expected=expected,
        expected_flags=list(persona.get("expected_flags", [])),
    )


def render_report(results: list[PersonaResult], round_type: str) -> str:
    lines = [f"# Simulated-candidate report - {round_type}", ""]
    lines.append(f"- Planted-flaw recall: **{planted_flaw_recall(results):.2f}**")
    lines.append(f"- Rank-order accuracy: **{rank_order_accuracy(results):.2f}**")
    lines.append(f"- Score separation (strong - weak): **{score_separation(results):.2f}**")
    lines.append("\n## Per persona (overall, sorted)\n")
    for r in sorted(results, key=lambda x: x.overall, reverse=True):
        flaws = ", ".join(r.flaws) or "none (control)"
        lines.append(f"- **{r.id}** [{r.level}] overall {r.overall} - flaws: {flaws}")
        for dim, (lo, hi) in r.expected.items():
            got = r.dim_scores.get(dim, float("nan"))
            hit = "HIT" if dim in r.dim_scores and lo <= got <= hi else "miss"
            lines.append(f"    - {dim}: {got} (expected {lo}-{hi}) [{hit}]")
    return "\n".join(lines) + "\n"


async def main_async(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run simulated candidates against the engine.")
    parser.add_argument("--round", default="genai_system_design")
    parser.add_argument("--questions", type=int, default=2, help="questions per interview")
    parser.add_argument("--limit", type=int, default=0, help="max personas (0 = all)")
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)

    personas = yaml.safe_load(PERSONAS_FILE.read_text(encoding="utf-8"))["candidates"]
    if args.limit:
        personas = personas[: args.limit]
    plan, dimensions, anchors = _build_plan(args.round, args.questions)

    # Generous retries/backoff so the eval rides out Groq free-tier TPM (8000/min)
    # pauses instead of failing the run.
    gateway = Gateway(max_retries=6, retry_base_s=3.0, retry_max_delay_s=30.0)
    judge = Judge(gateway)
    results: list[PersonaResult] = []
    for i, persona in enumerate(personas):
        if i:
            await asyncio.sleep(2.0)  # spread token usage across the minute
        print(f"running {persona['id']}...")
        results.append(
            await run_persona(persona, plan, dimensions, anchors, judge=judge, gateway=gateway)
        )

    report = render_report(results, args.round)
    print("\n" + report)
    out = Path(args.out) if args.out else REPORTS / f"sim_candidates_{datetime.now(UTC):%Y%m%d_%H%M}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report, encoding="utf-8")
    print(f"wrote {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(main_async(argv))


if __name__ == "__main__":
    raise SystemExit(main())
