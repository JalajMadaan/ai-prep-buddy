"""Interview session planner: pick the questions for one mock round.

Pure and seeded so each selection rule is unit-testable. Prioritises job-post
topics (when given), then weak topics, fills ~60% of the round from weak areas
and the rest for coverage (preferring new topics), and skips recently-seen ones.
"""

from __future__ import annotations

import random
import uuid
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class InterviewCandidate:
    id: uuid.UUID
    round: str
    topic_ids: list[str]
    difficulty: int


def plan_interview(
    candidates: Sequence[InterviewCandidate],
    *,
    round_type: str,
    mastery_by_topic: dict[str, float],
    seen_ids: set[uuid.UUID],
    job_post_topics: set[str] | None = None,
    size: int = 5,
    weak_fraction: float = 0.6,
    seed: int = 0,
) -> list[uuid.UUID]:
    job = job_post_topics or set()
    rng = random.Random(seed)

    pool = [c for c in candidates if c.round == round_type and c.id not in seen_ids]

    def weakness(c: InterviewCandidate) -> float:
        return min((mastery_by_topic.get(t, 0.5) for t in c.topic_ids), default=0.5)

    def job_rank(c: InterviewCandidate) -> int:
        return 0 if job.intersection(c.topic_ids) else 1

    # job-post topics first, then weakest, then a seeded tie-break.
    pool.sort(key=lambda c: (job_rank(c), weakness(c), rng.random()))

    weak_count = min(size, max(1, int(size * weak_fraction + 0.5)))
    chosen: list[InterviewCandidate] = []
    taken: set[uuid.UUID] = set()

    for c in pool:  # phase 1: fill the weak quota (pool is weak-first)
        if len(chosen) >= weak_count:
            break
        chosen.append(c)
        taken.add(c.id)

    # phase 2: coverage — prefer questions that add a topic not yet covered.
    covered = {t for c in chosen for t in c.topic_ids}
    remaining = [c for c in pool if c.id not in taken]
    remaining.sort(key=lambda c: 0 if set(c.topic_ids) - covered else 1)
    for c in remaining:
        if len(chosen) >= size:
            break
        chosen.append(c)
        covered.update(c.topic_ids)

    return [c.id for c in chosen]
