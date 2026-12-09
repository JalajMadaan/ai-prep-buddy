"""Agreement statistics for calibrating the judge against humans (docs/05 §4).

Pure Python (no scipy) so the formulas are explicit and dependency-free:

- Cohen's kappa — chance-corrected agreement for two raters on nominal labels.
- Quadratic-weighted kappa — the right metric for ORDINAL 1-5 scores: being off
  by 1 is penalised far less than being off by 4 (penalty grows with the square
  of the distance), unlike plain kappa which treats every disagreement equally.
- Spearman rank correlation — monotonic association (ranks, ties averaged).
- Confusion matrix — where two raters disagree, per category.
- Bootstrap CIs — small eval sets are noisy; resample to get a 95% interval.

Rule (AC): always report HUMAN-vs-HUMAN agreement before judge-vs-human. If the
humans don't agree, the rubric is the problem, not the judge.

CLI:
    uv run --project backend python evals/stats.py \
        --grades evals/datasets/human_grades.jsonl --bootstrap 1000
"""

from __future__ import annotations

import argparse
import json
import random
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from statistics import fmean

_ROOT = Path(__file__).resolve().parents[1]
GRADES_FILE = _ROOT / "evals" / "datasets" / "human_grades.jsonl"
REPORTS = _ROOT / "evals" / "reports"

Pairs = tuple[Sequence[float], Sequence[float]]
StatFn = Callable[[Sequence[float], Sequence[float]], float]


def _check(a: Sequence[float], b: Sequence[float]) -> None:
    if len(a) != len(b):
        raise ValueError("paired inputs must have equal length")
    if not a:
        raise ValueError("inputs must be non-empty")


def _categories(a: Sequence[float], b: Sequence[float]) -> list[int]:
    return sorted({int(x) for x in a} | {int(x) for x in b})


def _counts(cats: list[int]) -> dict[int, int]:
    return {c: 0 for c in cats}


def cohen_kappa(a: Sequence[int], b: Sequence[int]) -> float:
    """Unweighted Cohen's kappa for two raters: (po - pe) / (1 - pe)."""
    _check(a, b)
    n = len(a)
    cats = _categories(a, b)
    po = sum(1 for x, y in zip(a, b, strict=True) if x == y) / n
    pa = _counts(cats)
    pb = _counts(cats)
    for x, y in zip(a, b, strict=True):
        pa[int(x)] += 1
        pb[int(y)] += 1
    pe = sum((pa[c] / n) * (pb[c] / n) for c in cats)
    if pe >= 1.0:
        return 1.0 if po >= 1.0 else 0.0
    return (po - pe) / (1.0 - pe)


def quadratic_weighted_kappa(
    a: Sequence[int],
    b: Sequence[int],
    *,
    min_rating: int | None = None,
    max_rating: int | None = None,
) -> float:
    """Quadratic-weighted kappa for ordinal ratings.

    Weight w[i][j] = (i - j)^2 / (K - 1)^2 over the ordered rating scale, so a
    1-point miss costs far less than a 4-point miss. Pass ``min_rating`` and
    ``max_rating`` (e.g. 1 and 5) so the full scale is used even if a rating is
    never observed.
    """
    _check(a, b)
    lo = min_rating if min_rating is not None else int(min(*a, *b))
    hi = max_rating if max_rating is not None else int(max(*a, *b))
    cats = list(range(lo, hi + 1))
    k = len(cats)
    if k <= 1:
        return 1.0 if list(a) == list(b) else 0.0
    idx = {c: i for i, c in enumerate(cats)}
    n = len(a)

    observed = [[0.0] * k for _ in range(k)]
    row = [0.0] * k
    col = [0.0] * k
    for x, y in zip(a, b, strict=True):
        i, j = idx[int(x)], idx[int(y)]
        observed[i][j] += 1
        row[i] += 1
        col[j] += 1

    num = 0.0
    den = 0.0
    denom_w = (k - 1) ** 2
    for i in range(k):
        for j in range(k):
            w = ((i - j) ** 2) / denom_w
            expected = row[i] * col[j] / n
            num += w * observed[i][j]
            den += w * expected
    if den == 0.0:
        return 1.0
    return 1.0 - num / den


def _rank(values: Sequence[float]) -> list[float]:
    """Fractional ranks (ties share the average rank)."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0  # 1-based average rank
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def _pearson(a: Sequence[float], b: Sequence[float]) -> float:
    ma, mb = fmean(a), fmean(b)
    cov = sum((x - ma) * (y - mb) for x, y in zip(a, b, strict=True))
    va = sum((x - ma) ** 2 for x in a)
    vb = sum((y - mb) ** 2 for y in b)
    if va == 0.0 or vb == 0.0:
        return 0.0
    return cov / (va**0.5 * vb**0.5)


def spearman(a: Sequence[float], b: Sequence[float]) -> float:
    """Spearman rank correlation = Pearson correlation of the fractional ranks."""
    _check(a, b)
    return _pearson(_rank(a), _rank(b))


def confusion_matrix(
    a: Sequence[int], b: Sequence[int], *, categories: list[int] | None = None
) -> tuple[list[int], list[list[int]]]:
    """Return (categories, matrix) with matrix[i][j] = count of (a=cat_i, b=cat_j)."""
    _check(a, b)
    cats = categories if categories is not None else _categories(a, b)
    idx = {c: i for i, c in enumerate(cats)}
    matrix = [[0] * len(cats) for _ in cats]
    for x, y in zip(a, b, strict=True):
        matrix[idx[int(x)]][idx[int(y)]] += 1
    return cats, matrix


def _percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return float("nan")
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    rank = p / 100.0 * (len(sorted_vals) - 1)
    lo = int(rank)
    frac = rank - lo
    if lo + 1 >= len(sorted_vals):
        return sorted_vals[-1]
    return sorted_vals[lo] + frac * (sorted_vals[lo + 1] - sorted_vals[lo])


def bootstrap_ci(
    a: Sequence[float],
    b: Sequence[float],
    stat_fn: StatFn,
    *,
    n: int = 1000,
    alpha: float = 0.05,
    seed: int = 0,
) -> tuple[float, float]:
    """Percentile bootstrap CI for a paired statistic (resample item pairs)."""
    _check(a, b)
    rng = random.Random(seed)
    size = len(a)
    samples: list[float] = []
    for _ in range(n):
        idx = [rng.randrange(size) for _ in range(size)]
        sa = [a[i] for i in idx]
        sb = [b[i] for i in idx]
        try:
            samples.append(stat_fn(sa, sb))
        except ValueError:
            continue
    samples.sort()
    return _percentile(samples, 100 * alpha / 2), _percentile(samples, 100 * (1 - alpha / 2))


# ---- Orchestration over the human_grades dataset ----

GradeItem = dict  # {id, dimension, grades: {grader: score}, ...}


def _qwk_15(a: Sequence[int], b: Sequence[int]) -> float:
    return quadratic_weighted_kappa(a, b, min_rating=1, max_rating=5)


def human_vs_human(items: list[GradeItem], *, bootstrap: int = 0) -> dict:
    """Pairwise quadratic-weighted kappa between graders, per dimension + overall."""
    graders = sorted({g for it in items for g in it.get("grades", {})})
    dims = sorted({it["dimension"] for it in items})

    def summarize(subset: list[GradeItem]) -> dict:
        out: dict[str, dict] = {}
        for i in range(len(graders)):
            for j in range(i + 1, len(graders)):
                g1, g2 = graders[i], graders[j]
                a = [it["grades"][g1] for it in subset if g1 in it["grades"] and g2 in it["grades"]]
                b = [it["grades"][g2] for it in subset if g1 in it["grades"] and g2 in it["grades"]]
                if len(a) < 2:
                    continue
                entry = {"n": len(a), "qwk": round(_qwk_15(a, b), 3)}
                if bootstrap:
                    lo, hi = bootstrap_ci(a, b, _qwk_15, n=bootstrap)
                    entry["ci95"] = [round(lo, 3), round(hi, 3)]
                out[f"{g1}|{g2}"] = entry
        return out

    return {
        "graders": graders,
        "by_dimension": {d: summarize([it for it in items if it["dimension"] == d]) for d in dims},
        "overall": summarize(items),
    }


def judge_vs_human(items: list[GradeItem], judge_by_item: dict[str, dict[str, int]]) -> dict:
    """Judge vs the rounded human consensus, per dimension (QWK + confusion)."""
    dims = sorted({it["dimension"] for it in items})
    by_dimension: dict[str, dict] = {}
    for d in dims:
        human: list[int] = []
        judge: list[int] = []
        for it in items:
            if it["dimension"] != d:
                continue
            scores = it.get("grades", {})
            jscore = judge_by_item.get(str(it.get("id")), {}).get(d)
            if not scores or jscore is None:
                continue
            human.append(round(fmean(scores.values())))
            judge.append(int(jscore))
        if len(human) < 2:
            continue
        cats, matrix = confusion_matrix(human, judge, categories=[1, 2, 3, 4, 5])
        by_dimension[d] = {
            "n": len(human),
            "qwk": round(_qwk_15(human, judge), 3),
            "categories": cats,
            "confusion": matrix,
        }
    return {"by_dimension": by_dimension}


def render_report(hvh: dict, jvh: dict | None = None) -> str:
    """Markdown report — human-vs-human first (AC), then judge-vs-human."""
    lines = ["# Agreement report", ""]
    lines.append("## Human vs human (report this first)")
    lines.append(f"Graders: {', '.join(hvh['graders']) or '(none)'}")
    for scope in ("overall", *sorted(hvh["by_dimension"])):
        block = hvh["overall"] if scope == "overall" else hvh["by_dimension"][scope]
        if not block:
            continue
        lines.append(f"\n### {scope}")
        for pair, e in block.items():
            ci = f"  CI95 {e['ci95']}" if "ci95" in e else ""
            lines.append(f"- {pair}: QWK {e['qwk']} (n={e['n']}){ci}")

    if jvh and jvh["by_dimension"]:
        lines.append("\n## Judge vs human consensus")
        for dim, e in jvh["by_dimension"].items():
            lines.append(f"\n### {dim} — QWK {e['qwk']} (n={e['n']})")
            header = "a\\b | " + " | ".join(str(c) for c in e["categories"])
            lines.append(header)
            for i, cat in enumerate(e["categories"]):
                lines.append(f"{cat} | " + " | ".join(str(v) for v in e["confusion"][i]))
    return "\n".join(lines) + "\n"


def load_grades(path: Path = GRADES_FILE) -> list[GradeItem]:
    items: list[GradeItem] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        obj = json.loads(line)
        if isinstance(obj, dict) and isinstance(obj.get("grades"), dict) and obj.get("dimension"):
            items.append(obj)
    return items


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Report human/judge agreement.")
    parser.add_argument("--grades", default=str(GRADES_FILE))
    parser.add_argument("--bootstrap", type=int, default=0, help="bootstrap iterations (0 = off)")
    parser.add_argument("--out", default=None, help="write the markdown report here")
    args = parser.parse_args(argv)

    items = load_grades(Path(args.grades))
    hvh = human_vs_human(items, bootstrap=args.bootstrap)
    report = render_report(hvh)
    print(report)

    out = Path(args.out) if args.out else REPORTS / f"agreement_{datetime.now(UTC):%Y%m%d_%H%M}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report, encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
