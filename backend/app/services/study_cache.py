"""Semantic cache for study answers (M7-T4).

A study question that's a paraphrase of one we've already answered shouldn't cost
another retrieve + rerank + LLM call. This cache stores answered questions by their
embedding and returns the stored (citation-verified) answer when a new question is
cosine ≥ threshold to one of them.

Redis isn't a vector DB, so per ``(kb_version, style)`` we keep a **capped list** of
entries and scan them with a pure cosine ``best_match`` (bge-small is 384-dim and the
list is capped, so the scan is sub-millisecond). The ``kb_version`` in the key means a
knowledge-base rebuild moves to a fresh bucket — instant invalidation. Gated by
``study_cache_enabled``; the embedder + Redis client are injected so it unit-tests
against fakes.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol, cast

from app.config import Settings, get_settings

EmbedQuery = Callable[[str], list[float]]


class _RedisLike(Protocol):
    async def lpush(self, name: str, *values: Any) -> Any: ...
    async def ltrim(self, name: str, start: int, end: int) -> Any: ...
    async def lrange(self, name: str, start: int, end: int) -> Any: ...
    async def expire(self, name: str, seconds: int) -> Any: ...


@dataclass(frozen=True)
class CachedAnswer:
    answer: str
    citations: list[dict[str, Any]]
    abstained: bool


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def best_match(query_vec: list[float], vectors: list[list[float]], threshold: float) -> int | None:
    """Index of the nearest vector by cosine, or ``None`` if the best is below threshold."""
    best_idx: int | None = None
    best_score = -1.0
    for i, vec in enumerate(vectors):
        if len(vec) != len(query_vec):
            continue
        score = _cosine(query_vec, vec)
        if score > best_score:
            best_score, best_idx = score, i
    if best_idx is None or best_score < threshold:
        return None
    return best_idx


class StudyCache:
    def __init__(
        self,
        client: _RedisLike,
        embed_query: EmbedQuery,
        *,
        threshold: float,
        cap: int,
        ttl: int,
    ) -> None:
        self._r = client
        self._embed = embed_query
        self._threshold = threshold
        self._cap = cap
        self._ttl = ttl

    @staticmethod
    def _key(kb_version: int, style: str) -> str:
        return f"studycache:{kb_version}:{style}"

    async def lookup(self, query: str, style: str, kb_version: int) -> CachedAnswer | None:
        raw = await self._r.lrange(self._key(kb_version, style), 0, -1)
        if not raw:
            return None
        entries = [json.loads(e) for e in raw]
        query_vec = self._embed(query)
        idx = best_match(query_vec, [e["embedding"] for e in entries], self._threshold)
        if idx is None:
            return None
        hit = entries[idx]
        return CachedAnswer(
            answer=hit["answer"], citations=hit["citations"], abstained=hit["abstained"]
        )

    async def store(
        self,
        query: str,
        style: str,
        kb_version: int,
        *,
        answer: str,
        citations: list[dict[str, Any]],
        abstained: bool,
    ) -> None:
        key = self._key(kb_version, style)
        entry = {
            "embedding": self._embed(query),
            "answer": answer,
            "citations": citations,
            "abstained": abstained,
            "q": query,
        }
        await self._r.lpush(key, json.dumps(entry))
        await self._r.ltrim(key, 0, self._cap - 1)
        await self._r.expire(key, self._ttl)

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> StudyCache:
        settings = settings or get_settings()
        from redis.asyncio import Redis

        from app.rag.embeddings import embed_query_dense

        client = cast(_RedisLike, Redis.from_url(settings.redis_url, decode_responses=True))
        return cls(
            client,
            embed_query_dense,
            threshold=settings.study_cache_similarity_threshold,
            cap=settings.study_cache_max_entries,
            ttl=settings.study_cache_ttl_seconds,
        )
