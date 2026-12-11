"""Semantic-cache eval metrics (M7-T4).

Given paraphrase groups (each group = embeddings of several ways to ask the same
question), report two numbers at a similarity threshold:

- **intra_hit_rate** — of the paraphrases (all but the first in each group), how many
  land within ``threshold`` of an earlier one in their group. High = the cache
  serves paraphrases (the point).
- **cross_false_rate** — of the group representatives, how many wrongly match a
  *different* group's representative. Low = the cache doesn't serve the wrong answer.

Faithfulness needs no separate run: a cache hit returns the byte-identical,
already-citation-verified answer, so a hit's faithfulness equals the original's.

Pure; takes precomputed vectors so it unit-tests without an embedding model.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

Vector = Sequence[float]


def _cosine(a: Vector, b: Vector) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def evaluate_cache(groups: Sequence[Sequence[Vector]], threshold: float) -> dict[str, float]:
    """Intra-group hit rate and cross-group false-hit rate at ``threshold``."""
    intra_hits = intra_total = 0
    for group in groups:
        for i in range(1, len(group)):
            if any(_cosine(group[i], group[j]) >= threshold for j in range(i)):
                intra_hits += 1
            intra_total += 1

    reps = [group[0] for group in groups if group]
    cross_false = 0
    for i, rep in enumerate(reps):
        others = [reps[j] for j in range(len(reps)) if j != i]
        if any(_cosine(rep, other) >= threshold for other in others):
            cross_false += 1

    return {
        "n_groups": float(len(groups)),
        "intra_hit_rate": intra_hits / intra_total if intra_total else 0.0,
        "cross_false_rate": cross_false / len(reps) if reps else 0.0,
    }
