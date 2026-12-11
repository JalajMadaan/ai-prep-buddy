"""Plan generator (M6-T5): a deterministic week-by-week prep schedule.

The schedule is built by pure, deterministic logic from the user's gaps against a
target job's required topics (reuses M6-T4 readiness) — no LLM decides *what* or
*when*, so a plan is reproducible and cheap. The LLM only writes the human
``summary`` (wording), and that's optional: a template is used when no gateway is
configured or the call fails.

Shape (docs/03): ``items = [{day, kind: study|quiz|mock, topic_ids, round}]``.
Study front-loads the weakest/untested topics; a daily quiz drills the week's
topics; one mock per week cycles the rounds the job most tests.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.logging import get_logger
from app.db.models.plan import Plan
from app.llm.gateway import Gateway
from app.prompts.registry import render_prompt
from app.services.readiness import ReadinessService
from app.services.rounds import load_rounds
from app.services.taxonomy import load_taxonomy

logger = get_logger("services.planner")

_KIND_ORDER = {"study": 0, "quiz": 1, "mock": 2}
_FOCUS_STATUSES = {"untested", "weak"}


def _chunk(seq: list[str], n: int) -> list[list[str]]:
    """Split ``seq`` into ``n`` buckets, front-loading extras (week 1 = top priority)."""
    if n <= 0:
        return []
    k, m = divmod(len(seq), n)
    out: list[list[str]] = []
    idx = 0
    for i in range(n):
        size = k + (1 if i < m else 0)
        out.append(seq[idx : idx + size])
        idx += size
    return out


def rank_rounds_for_job(required_topics: list[dict[str, Any]], *, max_rounds: int) -> list[str]:
    """Rounds the job most tests, by how much of its topic weight each round covers."""
    weights = {t["topic_id"]: float(t.get("weight", 0.0)) for t in required_topics}
    scored: list[tuple[str, float]] = []
    for rid, rnd in load_rounds().items():
        coverage = sum(weights.get(t, 0.0) for t in rnd.topics)
        if coverage > 0.0:
            scored.append((rid, coverage))
    scored.sort(key=lambda x: (-x[1], x[0]))
    return [rid for rid, _ in scored[:max_rounds]]


def build_plan_items(
    focus_topics: list[str], relevant_rounds: list[str], weeks: int
) -> list[dict[str, Any]]:
    """Deterministically schedule study/quiz/mock items across ``weeks`` (7 days each)."""
    weeks = max(1, weeks)
    buckets = _chunk(focus_topics, weeks)
    items: list[dict[str, Any]] = []

    for w in range(weeks):
        start = w * 7 + 1
        week_topics = buckets[w] if w < len(buckets) else []

        # Study: each focus topic gets an early-in-the-week slot.
        for i, topic in enumerate(week_topics):
            items.append(
                {"day": start + min(i, 4), "kind": "study", "topic_ids": [topic], "round": None}
            )

        # Quiz: daily drills on the week's focus topics (skip if there's nothing to drill).
        quiz_topics = week_topics or focus_topics[:5]
        if quiz_topics:
            for d in range(7):
                items.append(
                    {
                        "day": start + d,
                        "kind": "quiz",
                        "topic_ids": list(quiz_topics),
                        "round": None,
                    }
                )

        # Mock: one at the end of the week, cycling the rounds the job most tests.
        if relevant_rounds:
            rid = relevant_rounds[w % len(relevant_rounds)]
            items.append({"day": start + 6, "kind": "mock", "topic_ids": [], "round": rid})

    items.sort(key=lambda it: (it["day"], _KIND_ORDER[it["kind"]]))
    return items


class PlannerService:
    def __init__(self, session: AsyncSession, gateway: Gateway | None = None) -> None:
        self._session = session
        self._gateway = gateway
        self._max_rounds = get_settings().plan_max_rounds
        self._readiness = ReadinessService(session)

    @staticmethod
    def _job_weights(required_topics: list[dict[str, Any]]) -> dict[str, float]:
        return {t["topic_id"]: float(t.get("weight", 0.0)) for t in required_topics}

    async def _summary(self, weeks: int, focus: list[str], rounds: list[str], score: float) -> str:
        labels = {t.id: t.label for t in load_taxonomy()}
        round_labels = {rid: r.label for rid, r in load_rounds().items()}
        focus_names = [labels.get(t, t) for t in focus[:6]]
        round_names = [round_labels.get(r, r) for r in rounds]
        if self._gateway is not None:
            try:
                prompt = render_prompt(
                    "plan_summary",
                    1,
                    weeks=weeks,
                    readiness_pct=round(score * 100),
                    focus=", ".join(focus_names) or "none",
                    rounds=", ".join(round_names) or "none",
                )
                result = await self._gateway.complete(
                    [{"role": "user", "content": prompt}], alias="fast"
                )
                if result.text.strip():
                    return result.text.strip()
            except Exception as exc:  # wording must never break plan creation
                logger.warning("plan_summary_failed", error=str(exc))
        # Deterministic fallback.
        focus_bit = f" focusing on {', '.join(focus_names)}" if focus_names else ""
        round_bit = f" with mock rounds in {', '.join(round_names)}" if round_names else ""
        return (
            f"A {weeks}-week plan to lift your readiness from {round(score * 100)}%{focus_bit}"
            f"{round_bit}. Start with your weakest topics and build up to full mocks."
        )

    async def create(
        self,
        user_id: uuid.UUID,
        *,
        job_post_id: uuid.UUID | None,
        required_topics: list[dict[str, Any]],
        weeks: int,
    ) -> Plan:
        """Build and persist a plan from the job's required topics + the user's gaps."""
        weights = self._job_weights(required_topics)
        readiness = await self._readiness.for_topics(user_id, weights)
        focus = [g.topic_id for g in readiness.gaps if g.status in _FOCUS_STATUSES]
        rounds = rank_rounds_for_job(required_topics, max_rounds=self._max_rounds)
        items = build_plan_items(focus, rounds, weeks)
        round_scores = await self._readiness.for_rounds(user_id, rounds)

        snapshot = {
            "job": {
                "score": readiness.score,
                "coverage": readiness.coverage,
                "tested": readiness.tested,
                "total": readiness.total,
            },
            "rounds": {rid: r.score for rid, r in round_scores.items()},
        }
        summary = await self._summary(weeks, focus, rounds, readiness.score)

        plan = Plan(
            user_id=user_id,
            job_post_id=job_post_id,
            weeks=weeks,
            items=items,
            readiness=snapshot,
            summary=summary,
        )
        self._session.add(plan)
        await self._session.flush()
        logger.info(
            "plan_created", user_id=str(user_id), weeks=weeks, items=len(items), rounds=len(rounds)
        )
        return plan

    async def live_readiness(self, user_id: uuid.UUID, plan: Plan) -> dict[str, Any]:
        """Recompute readiness now, for progress vs the plan's stored snapshot."""
        round_ids = list(plan.readiness.get("rounds", {}).keys())
        round_scores = await self._readiness.for_rounds(user_id, round_ids)
        return {rid: r.score for rid, r in round_scores.items()}
