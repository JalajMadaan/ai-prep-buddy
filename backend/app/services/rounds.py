"""Interview round taxonomy + role→rounds map (M6-T4).

Loads ``content/rounds.yaml``: each round lists the taxonomy topics it tests (exact
ids or ``prefix.*`` globs expanded against ``content/taxonomy.yaml``), and each role
lists the rounds that matter for it. Rounds may overlap — a topic can belong to
several rounds (ML system design shares ``sd.*`` with GenAI system design).

Readiness (``app/services/readiness.py``) consumes ``round_topics`` to know which
topics to score for a round. Pure loading + glob expansion; cached.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from app.services.taxonomy import canonical_ids

# backend/app/services/rounds.py -> parents[3] is the repo root.
_ROOT = Path(__file__).resolve().parents[3]
ROUNDS_FILE = _ROOT / "content" / "rounds.yaml"


@dataclass(frozen=True)
class Round:
    id: str
    label: str
    topics: tuple[str, ...]  # expanded, validated taxonomy ids


@dataclass(frozen=True)
class Role:
    id: str
    label: str
    rounds: tuple[str, ...]


def _expand(entry: str, ids: frozenset[str]) -> list[str]:
    """Expand one topics entry: a ``prefix.*`` glob, or an exact id."""
    if entry.endswith(".*"):
        prefix = entry[:-1]  # keep the dot: "cml." matches "cml.trees_boosting"
        return sorted(i for i in ids if i.startswith(prefix))
    return [entry] if entry in ids else []


@lru_cache
def load_rounds(path: Path = ROUNDS_FILE) -> dict[str, Round]:
    """Load rounds with their topic globs expanded against the taxonomy (cached)."""
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    ids = canonical_ids()
    rounds: dict[str, Round] = {}
    for row in data.get("rounds", []):
        expanded: list[str] = []
        for entry in row.get("topics", []):
            expanded.extend(_expand(str(entry), ids))
        # dedupe, keep deterministic order
        topics = tuple(dict.fromkeys(expanded))
        rounds[str(row["id"])] = Round(id=str(row["id"]), label=str(row["label"]), topics=topics)
    return rounds


@lru_cache
def load_roles(path: Path = ROUNDS_FILE) -> dict[str, Role]:
    """Load roles and the rounds that matter for each (cached)."""
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    roles: dict[str, Role] = {}
    for row in data.get("roles", []):
        roles[str(row["id"])] = Role(
            id=str(row["id"]),
            label=str(row["label"]),
            rounds=tuple(str(r) for r in row.get("rounds", [])),
        )
    return roles


def round_topics(round_id: str) -> tuple[str, ...]:
    """The expanded taxonomy topics a round tests ( empty tuple if unknown)."""
    r = load_rounds().get(round_id)
    return r.topics if r else ()


def rounds_for_role(role_id: str) -> tuple[str, ...]:
    """The round ids that matter for a role (empty tuple if unknown)."""
    role = load_roles().get(role_id)
    return role.rounds if role else ()
