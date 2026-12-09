"""Pure data helpers for the DSPy judge optimisation (no dspy import).

Kept dspy-free so they're unit-testable without the heavy dependency. The DSPy
program (``judge_program.py``) builds on these.
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from statistics import fmean

_ROOT = Path(__file__).resolve().parents[2]
GRADES_FILE = _ROOT / "evals" / "datasets" / "human_grades.jsonl"
MIN_RATING = 1
MAX_RATING = 5


def load_grade_rows(path: Path = GRADES_FILE) -> list[dict]:
    """Load human_grades.jsonl rows that carry grades (skips the header line)."""
    rows: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        obj = json.loads(line)
        if isinstance(obj, dict) and isinstance(obj.get("grades"), dict) and obj.get("dimension"):
            rows.append(obj)
    return rows


def consensus(grades: dict[str, int]) -> int:
    """The rounded mean of the graders' scores — the training target."""
    return round(fmean(grades.values()))


def per_example_agreement(
    pred_score: int, human_score: int, *, min_rating: int = MIN_RATING, max_rating: int = MAX_RATING
) -> float:
    """Quadratic closeness in [0,1]: 1 - (distance / scale)^2. The per-example
    analogue of quadratic-weighted kappa, used as the DSPy metric per prediction."""
    scale = max_rating - min_rating
    if scale <= 0:
        return 1.0 if pred_score == human_score else 0.0
    dist = pred_score - human_score
    return max(0.0, 1.0 - (dist * dist) / (scale * scale))


def split_by_session(
    rows: list[dict], *, train: float = 0.5, dev: float = 0.25, seed: int = 0
) -> tuple[list[dict], list[dict], list[dict]]:
    """Split rows into (train, dev, test) by SESSION so no session leaks across
    splits (two answers from one session share context). Default 50/25/25."""
    by_session: dict[str, list[dict]] = {}
    for row in rows:
        by_session.setdefault(str(row.get("session_id")), []).append(row)
    sessions = list(by_session)
    random.Random(seed).shuffle(sessions)

    n = len(sessions)
    n_train = int(n * train)
    n_dev = int(n * dev)
    train_s = set(sessions[:n_train])
    dev_s = set(sessions[n_train : n_train + n_dev])

    train_rows = [r for s in train_s for r in by_session[s]]
    dev_rows = [r for s in dev_s for r in by_session[s]]
    test_rows = [r for s in sessions[n_train + n_dev :] for r in by_session[s]]
    return train_rows, dev_rows, test_rows
