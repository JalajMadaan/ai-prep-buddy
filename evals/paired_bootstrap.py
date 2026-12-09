"""Paired bootstrap comparison of two eval runs on the SAME items (M4-T7).

Two runs scored the same N items (same order). We want: is run A better than
run B, and by how much, given how noisy a tiny eval set is?

Why *paired*: compare per-item, not two independent means. The difference
``d_i = a_i - b_i`` cancels each item's intrinsic difficulty, so a change that
moves most items the same direction is detected even when the two runs' score
*spreads* overlap heavily. An unpaired test on N~20 items would usually call a
real improvement "not significant" because between-item variance swamps it.

Method:
- observed statistic = mean(d_i).
- CI: resample item indices WITH REPLACEMENT n times, recompute the mean
  difference each time, take the 2.5/97.5 percentiles (percentile bootstrap).
- two-sided p: build the null (H0: mean diff = 0) by centering the resampled
  means at zero, then p = (#{|centered| >= |observed|} + 1) / (n + 1). The +1
  keeps p strictly positive — we never observed infinite resamples.

Pure Python (stdlib only) so it unit-tests with no extra deps. See also the
percentile-CI helper in ``evals/stats.py``; this module is the run-vs-run case.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from statistics import fmean
from typing import Any


def _percentile(sorted_vals: list[float], p: float) -> float:
    """Linear-interpolated percentile (p in [0, 100]) of a sorted list."""
    if not sorted_vals:
        return float("nan")
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    rank = p / 100.0 * (len(sorted_vals) - 1)
    lo = int(rank)
    if lo + 1 >= len(sorted_vals):
        return sorted_vals[-1]
    frac = rank - lo
    return sorted_vals[lo] + frac * (sorted_vals[lo + 1] - sorted_vals[lo])


def paired_bootstrap(
    a: Sequence[float],
    b: Sequence[float],
    *,
    n: int = 10000,
    alpha: float = 0.05,
    seed: int = 0,
) -> dict[str, Any]:
    """Bootstrap the paired mean difference mean(a - b) over shared items.

    ``a`` and ``b`` are per-item scores for the SAME items in the SAME order
    (e.g. two runs' ``per_item[metric]``). Returns observed ``mean_diff``, the
    95% CI (``ci_low``/``ci_high``), a two-sided bootstrap ``p``, and sizes.
    """
    if len(a) != len(b):
        raise ValueError("paired inputs must have equal length")
    if not a:
        raise ValueError("inputs must be non-empty")

    diffs = [float(x) - float(y) for x, y in zip(a, b, strict=True)]
    observed = fmean(diffs)

    rng = random.Random(seed)
    size = len(diffs)
    means: list[float] = []
    for _ in range(n):
        idx = [rng.randrange(size) for _ in range(size)]
        means.append(fmean([diffs[i] for i in idx]))

    means_sorted = sorted(means)
    ci_low = _percentile(means_sorted, 100 * alpha / 2)
    ci_high = _percentile(means_sorted, 100 * (1 - alpha / 2))

    # Null distribution: shift resampled means to be centered at zero.
    extreme = sum(1 for m in means if abs(m - observed) >= abs(observed))
    p_two_sided = (extreme + 1) / (n + 1)

    return {
        "mean_diff": observed,
        "ci_low": ci_low,
        "ci_high": ci_high,
        "p_two_sided": p_two_sided,
        "n_items": size,
        "n_resamples": n,
    }


def summarize(result: dict[str, Any], *, alpha: float = 0.05) -> str:
    """One ASCII line: mean diff, CI, p, and whether it clears ``alpha``."""
    sig = "SIGNIFICANT" if result["p_two_sided"] < alpha else "not significant"
    return (
        f"mean diff {result['mean_diff']:+.3f} "
        f"(95% CI [{result['ci_low']:+.3f}, {result['ci_high']:+.3f}]), "
        f"p={result['p_two_sided']:.4f} -> {sig} "
        f"(n={result['n_items']} items, {result['n_resamples']} resamples)"
    )
