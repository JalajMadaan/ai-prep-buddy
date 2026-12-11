"""Topic taxonomy + free-text → topic mapping (M6-T3).

The canonical v1 taxonomy lives in ``content/taxonomy.yaml`` (mirrors docs/01 §4):
each topic has an id, a human label and aliases. ``label + aliases`` is the text we
embed, so a free-text skill from a job post ("vector databases", "LLM fine-tuning")
maps to the nearest taxonomy topic by cosine similarity.

The embedder is **injected** (default = the RAG bge-small model) so unit tests run
without downloading a model, and so the mapper is reusable with any embedding
backend. Cosine NN + threshold is pure math here; computing vectors is CPU-bound,
so callers run :meth:`TaxonomyMapper.map_phrases` off the event loop.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

# backend/app/services/taxonomy.py -> parents[3] is the repo root.
_ROOT = Path(__file__).resolve().parents[3]
TAXONOMY_FILE = _ROOT / "content" / "taxonomy.yaml"

EmbedDocs = Callable[[list[str]], list[list[float]]]
EmbedQuery = Callable[[str], list[float]]


@dataclass(frozen=True)
class Topic:
    id: str
    area: str
    label: str
    aliases: tuple[str, ...]

    def embed_text(self) -> str:
        """The text we embed for matching: label plus aliases."""
        return ", ".join([self.label, *self.aliases])


@dataclass(frozen=True)
class MappedTopic:
    """A phrase mapped to a taxonomy topic (or ``None`` when below threshold)."""

    topic_id: str | None
    score: float


@lru_cache
def load_taxonomy(path: Path = TAXONOMY_FILE) -> tuple[Topic, ...]:
    """Load the taxonomy from YAML (cached). Returns topics in file order."""
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    topics: list[Topic] = []
    for row in data.get("topics", []):
        topics.append(
            Topic(
                id=str(row["id"]),
                area=str(row.get("area", "")),
                label=str(row.get("label", row["id"])),
                aliases=tuple(str(a) for a in row.get("aliases", [])),
            )
        )
    return tuple(topics)


@lru_cache
def canonical_ids(path: Path = TAXONOMY_FILE) -> frozenset[str]:
    """The set of valid topic ids — used to validate an LLM's suggested id."""
    return frozenset(t.id for t in load_taxonomy(path))


@lru_cache
def topic_catalog(path: Path = TAXONOMY_FILE) -> str:
    """A compact ``id — label`` listing to show the extractor which ids exist."""
    return "\n".join(f"{t.id} — {t.label}" for t in load_taxonomy(path))


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


class TaxonomyMapper:
    """Maps free-text skill phrases to the nearest taxonomy topic by embedding.

    Topic vectors are computed once (on first map) via the injected ``embed_docs``.
    A phrase maps to its argmax-cosine topic, or to ``None`` when the best score is
    below ``threshold`` (so a genuinely off-taxonomy skill isn't force-fit).
    """

    def __init__(
        self,
        embed_docs: EmbedDocs,
        embed_query: EmbedQuery,
        *,
        topics: tuple[Topic, ...] | None = None,
        threshold: float = 0.45,
    ) -> None:
        self._embed_docs = embed_docs
        self._embed_query = embed_query
        self._topics = topics if topics is not None else load_taxonomy()
        self._threshold = threshold
        self._vectors: list[list[float]] | None = None

    def _topic_vectors(self) -> list[list[float]]:
        if self._vectors is None:
            self._vectors = self._embed_docs([t.embed_text() for t in self._topics])
        return self._vectors

    def map_phrase(self, phrase: str) -> MappedTopic:
        if not phrase.strip():
            return MappedTopic(None, 0.0)
        query = self._embed_query(phrase)
        vectors = self._topic_vectors()
        best_id: str | None = None
        best_score = -1.0
        for topic, vector in zip(self._topics, vectors, strict=True):
            score = _cosine(query, vector)
            if score > best_score:
                best_score, best_id = score, topic.id
        if best_score < self._threshold:
            return MappedTopic(None, best_score)
        return MappedTopic(best_id, best_score)

    def map_phrases(self, phrases: list[str]) -> list[MappedTopic]:
        """Map several phrases (CPU-bound; run off the event loop)."""
        return [self.map_phrase(p) for p in phrases]

    @classmethod
    def from_settings(cls, *, threshold: float | None = None) -> TaxonomyMapper:
        """Build a mapper backed by the RAG bge-small embeddings (lazy import)."""
        from app.config import get_settings
        from app.rag.embeddings import embed_dense, embed_query_dense

        t = get_settings().jobpost_topic_match_threshold if threshold is None else threshold
        return cls(embed_dense, embed_query_dense, threshold=t)


@lru_cache
def default_mapper() -> TaxonomyMapper:
    """Process-wide mapper (topic vectors computed once). Not used in unit tests."""
    return TaxonomyMapper.from_settings()
