"""Job-post eval dataset (M6-T3 [YOU-WRITE]).

A JSONL manifest in ``evals/datasets/jobposts/manifest.jsonl``: one hand-labelled
job post per line with the gold set of taxonomy topic ids it should map to (plus
optional company/seniority for reference). Pure parsing, no LLM dependency.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class JobPostExample:
    id: str
    text: str
    gold_topics: tuple[str, ...]
    company: str = ""
    title: str = ""
    seniority: str = ""
    predicted_topics: tuple[str, ...] | None = None  # cached mapper output
    field_note: str = field(default="", repr=False)


def parse_examples(lines: Iterable[str]) -> list[JobPostExample]:
    """Parse JSONL lines (ignoring blanks and ``#`` comments) into examples."""
    examples: list[JobPostExample] = []
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        d = json.loads(line)
        predicted = d.get("predicted_topics")
        examples.append(
            JobPostExample(
                id=d["id"],
                text=d["text"],
                gold_topics=tuple(d.get("gold_topics", [])),
                company=d.get("company", ""),
                title=d.get("title", ""),
                seniority=d.get("seniority", ""),
                predicted_topics=tuple(predicted) if predicted is not None else None,
            )
        )
    return examples


def load_manifest(path: Path) -> list[JobPostExample]:
    """Load the manifest at ``path``."""
    return parse_examples(path.read_text(encoding="utf-8").splitlines())
