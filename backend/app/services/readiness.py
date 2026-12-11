"""Readiness + gap analysis (M6-T4, [YOU-WRITE] formula).

Readiness for a round is a weighted average of mastery over the topics the round
tests, discounted by how *sure* we are of each mastery (confidence), and penalised
for topics we've never tested:

    readiness = sum_tested(weight * mastery * confidence) / sum_all(weight)

Untested topics contribute 0 to the numerator but still count in the denominator --
that **is** the penalty, no separate term needed. Multiplying by confidence means a
topic seen once (low confidence) counts for less than one with lots of evidence.

The same function serves job-targeted readiness: pass ``job_posts.required_topics``
as the weights instead of a round's uniform weights.

Gap analysis falls out of the same pass: each topic is ``strong`` (tested, mastery
>= threshold), ``weak`` (tested, below) or ``untested`` (no skill state).
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models.skill import SkillState
from app.services.rounds import load_rounds


@dataclass(frozen=True)
class TopicGap:
    topic_id: str
    weight: float
    status: str  # "strong" | "weak" | "untested"
    mastery: float | None  # None when untested
    confidence: float | None


@dataclass(frozen=True)
class Readiness:
    score: float  # 0..1
    coverage: float  # fraction of round weight that is tested
    tested: int
    total: int
    gaps: list[TopicGap]


def compute_readiness(
    topic_weights: dict[str, float],
    mastery: dict[str, float],
    confidence: dict[str, float],
    *,
    strong_threshold: float = 0.7,
) -> Readiness:
    """Pure readiness + gap classification over a set of weighted topics.

    ``mastery``/``confidence`` hold only the topics the user has a skill state for;
    any topic in ``topic_weights`` absent from them is treated as untested.
    """
    numerator = 0.0
    denominator = 0.0
    tested_weight = 0.0
    tested = 0
    gaps: list[TopicGap] = []

    for topic_id, weight in topic_weights.items():
        denominator += weight
        if topic_id in mastery:
            m = mastery[topic_id]
            c = confidence.get(topic_id, 0.0)
            numerator += weight * m * c
            tested_weight += weight
            tested += 1
            status = "strong" if m >= strong_threshold else "weak"
            gaps.append(TopicGap(topic_id, weight, status, round(m, 3), round(c, 3)))
        else:
            gaps.append(TopicGap(topic_id, weight, "untested", None, None))

    score = numerator / denominator if denominator else 0.0
    coverage = tested_weight / denominator if denominator else 0.0
    # Order gaps by how much they cost readiness: untested first, then weakest.
    order = {"untested": 0, "weak": 1, "strong": 2}
    gaps.sort(
        key=lambda g: (order[g.status], g.mastery if g.mastery is not None else -1.0, -g.weight)
    )
    return Readiness(
        score=round(score, 4),
        coverage=round(coverage, 4),
        tested=tested,
        total=len(topic_weights),
        gaps=gaps,
    )


class ReadinessService:
    """Computes readiness for the user's rounds (or an arbitrary topic-weight set)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._strong = get_settings().readiness_strong_threshold

    async def _skill_maps(self, user_id: object) -> tuple[dict[str, float], dict[str, float]]:
        rows = (
            (await self._session.execute(select(SkillState).where(SkillState.user_id == user_id)))
            .scalars()
            .all()
        )
        mastery = {s.topic_id: s.mastery for s in rows}
        confidence = {s.topic_id: s.confidence for s in rows}
        return mastery, confidence

    async def for_topics(self, user_id: object, topic_weights: dict[str, float]) -> Readiness:
        """Readiness against an arbitrary weighted topic set (e.g. a job post)."""
        mastery, confidence = await self._skill_maps(user_id)
        return compute_readiness(topic_weights, mastery, confidence, strong_threshold=self._strong)

    async def for_rounds(
        self, user_id: object, round_ids: list[str] | None = None
    ) -> dict[str, Readiness]:
        """Readiness per round (all rounds by default). Round topics are uniform-weighted."""
        mastery, confidence = await self._skill_maps(user_id)
        rounds = load_rounds()
        ids = round_ids if round_ids is not None else list(rounds)
        out: dict[str, Readiness] = {}
        for rid in ids:
            r = rounds.get(rid)
            if r is None:
                continue
            weights = dict.fromkeys(r.topics, 1.0)
            out[rid] = compute_readiness(
                weights, mastery, confidence, strong_threshold=self._strong
            )
        return out
