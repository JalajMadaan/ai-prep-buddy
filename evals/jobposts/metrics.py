"""Topic precision / recall / F1 for job-post mapping (M6-T3 [YOU-WRITE]).

We compare the *set* of taxonomy topic ids the mapper predicts for a job post
against the hand-labelled gold set. Set-based because order and weight aren't what
this eval judges — only "did we identify the right required topics".

- Per-post: precision = |pred ∩ gold| / |pred|, recall = |pred ∩ gold| / |gold|,
  F1 = harmonic mean.
- **Micro** pools true/false positives/negatives across all posts (weights posts by
  how many topics they have) — the headline number.
- **Macro** averages the per-post F1 (every post counts equally regardless of size).

Pure functions over sets of ids; no LLM, no I/O — fully unit-testable.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class PRF1:
    precision: float
    recall: float
    f1: float


def _f1(precision: float, recall: float) -> float:
    if precision + recall == 0.0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


def prf1(predicted: Iterable[str], gold: Iterable[str]) -> PRF1:
    """Precision/recall/F1 of a predicted topic set against a gold set.

    Conventions on empty sets: if gold is empty, recall is 1.0 (nothing to find);
    if predicted is empty, precision is 1.0 (nothing wrongly claimed).
    """
    pred_set, gold_set = set(predicted), set(gold)
    tp = len(pred_set & gold_set)
    precision = tp / len(pred_set) if pred_set else 1.0
    recall = tp / len(gold_set) if gold_set else 1.0
    return PRF1(precision, recall, _f1(precision, recall))


@dataclass(frozen=True)
class CorpusPRF1:
    micro: PRF1
    macro: PRF1
    n: int


def corpus_prf1(pairs: Sequence[tuple[Iterable[str], Iterable[str]]]) -> CorpusPRF1:
    """Micro (pooled TP/FP/FN) and macro (mean per-post F1) over (predicted, gold) pairs."""
    if not pairs:
        return CorpusPRF1(PRF1(0.0, 0.0, 0.0), PRF1(0.0, 0.0, 0.0), 0)

    tp = fp = fn = 0
    per_post: list[PRF1] = []
    for predicted, gold in pairs:
        pred_set, gold_set = set(predicted), set(gold)
        tp += len(pred_set & gold_set)
        fp += len(pred_set - gold_set)
        fn += len(gold_set - pred_set)
        per_post.append(prf1(pred_set, gold_set))

    micro_p = tp / (tp + fp) if (tp + fp) else 1.0
    micro_r = tp / (tp + fn) if (tp + fn) else 1.0
    micro = PRF1(micro_p, micro_r, _f1(micro_p, micro_r))

    n = len(per_post)
    macro = PRF1(
        sum(p.precision for p in per_post) / n,
        sum(p.recall for p in per_post) / n,
        sum(p.f1 for p in per_post) / n,
    )
    return CorpusPRF1(micro=micro, macro=macro, n=n)
