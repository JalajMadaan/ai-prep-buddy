"""Study service: a tiered retrieval router (ADR 0013).

Instead of a single "KB hit or dead-end" gate, the service degrades gracefully:

1. **KB** — retrieve → rerank → grounded, cited answer from the knowledge base.
2. **Web** — on a KB miss, ground on live web results (if the web tier is wired).
3. **Model** — else answer from the model's own knowledge (clearly labelled).
4. **Abstain** — if everything is off, an honest "not covered".

Each path emits the same event stream (``meta``/``token``/``citation``/``done``);
``meta.source`` is ``"kb" | "web" | "model" | "none"`` so the UI can badge where the
answer came from. With a ``conversation_id`` it also loads the last 6 turns, rewrites
a follow-up into a standalone query (fast model) for retrieval, and persists both
messages. Only KB answers are cached (web/model answers are live and not stored).
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Sequence
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.adapters.vector_store import QdrantVectorStore
from app.adapters.web_search import WebSearchAdapter, build_web_search
from app.config import get_settings
from app.core.logging import get_logger
from app.core.metrics import record_study_cache
from app.db.models.conversation import Message
from app.db.repositories.conversations import ConversationRepository
from app.db.session import get_sessionmaker
from app.llm.gateway import Gateway, LLMResult
from app.prompts.registry import render_prompt
from app.rag.citations import verify_citations
from app.rag.reranker import Reranker
from app.rag.retriever import HybridRetriever, RetrievedChunk
from app.services.study_cache import StudyCache

logger = get_logger("services.study")

Style = Literal["concise", "interview", "deep"]
Source = Literal["kb", "web", "model", "none"]
StudyEvent = tuple[str, dict[str, Any]]
_STYLE_ALIAS: dict[str, str] = {"concise": "fast", "interview": "fast", "deep": "strong"}
_ABSTAIN_MSG = "This isn't covered in the knowledge base yet."


def _format_sources(chunks: Sequence[RetrievedChunk]) -> str:
    return "\n\n".join(f"[{i}] {c.title}: {c.text}" for i, c in enumerate(chunks, start=1))


def _is_kb_refusal(text: str) -> bool:
    """The KB prompts abstain with a fixed phrase; detect it to route onward."""
    return "covered in the knowledge base" in text.lower()


def _is_web_refusal(text: str) -> bool:
    return "don't clearly answer" in text.lower()


class StudyService:
    def __init__(
        self,
        retriever: HybridRetriever,
        reranker: Reranker,
        gateway: Gateway,
        sessionmaker: async_sessionmaker[AsyncSession] | None = None,
        cache: StudyCache | None = None,
        web_search: WebSearchAdapter | None = None,
    ) -> None:
        self._retriever = retriever
        self._reranker = reranker
        self._gateway = gateway
        self._sessionmaker = sessionmaker
        self._cache = cache
        self._web = web_search

    def _sm(self) -> async_sessionmaker[AsyncSession]:
        return self._sessionmaker or get_sessionmaker()

    async def _recent_messages(self, conversation_id: uuid.UUID) -> list[Message]:
        async with self._sm()() as session:
            return await ConversationRepository(session).recent_messages(conversation_id, limit=6)

    async def _rewrite(self, question: str, history: list[Message]) -> str:
        hist_text = "\n".join(f"{m.role}: {m.text_masked}" for m in history)
        prompt = render_prompt("study_rewrite", 1, history=hist_text, question=question)
        result = await self._gateway.complete([{"role": "user", "content": prompt}], alias="fast")
        return result.text.strip() or question

    async def _persist(
        self,
        conversation_id: uuid.UUID,
        *,
        question: str,
        style: Style,
        answer: str,
        citations: list[dict[str, Any]],
        model: str | None,
        cost_usd: float,
        latency_ms: float,
        abstained: bool,
    ) -> None:
        async with self._sm()() as session:
            repo = ConversationRepository(session)
            await repo.add_message(
                conversation_id=conversation_id, role="user", text=question, style=style
            )
            await repo.add_message(
                conversation_id=conversation_id,
                role="assistant",
                text=answer,
                style=style,
                citations=citations,
                model=model,
                cost_usd=cost_usd,
                latency_ms=latency_ms,
                abstained=abstained,
            )
            await session.commit()

    async def _emit(
        self,
        *,
        question: str,
        style: Style,
        conversation_id: uuid.UUID | None,
        source: Source,
        answer: str,
        citations: list[dict[str, Any]],
        abstained: bool,
        model: str | None,
        cost_usd: float,
        latency_ms: float,
        done_extra: dict[str, Any],
    ) -> AsyncIterator[StudyEvent]:
        """Emit one answer as the shared event stream and persist it."""
        yield ("meta", {"abstained": abstained, "source": source})
        yield ("token", {"text": answer})
        for citation in citations:
            yield ("citation", citation)
        if conversation_id:
            await self._persist(
                conversation_id,
                question=question,
                style=style,
                answer=answer,
                citations=citations,
                model=model,
                cost_usd=cost_usd,
                latency_ms=latency_ms,
                abstained=abstained,
            )
        yield ("done", {"source": source, "abstained": abstained, **done_extra})

    async def _emit_cached(
        self,
        hit: Any,
        *,
        question: str,
        style: Style,
        conversation_id: uuid.UUID | None,
    ) -> AsyncIterator[StudyEvent]:
        """Replay a cached KB answer as the normal event stream (no retrieve/LLM)."""
        yield ("meta", {"abstained": hit.abstained, "cached": True, "source": "kb"})
        yield ("token", {"text": hit.answer})
        for citation in hit.citations:
            yield ("citation", citation)
        if conversation_id:
            await self._persist(
                conversation_id,
                question=question,
                style=style,
                answer=hit.answer,
                citations=hit.citations,
                model=None,
                cost_usd=0.0,
                latency_ms=0.0,
                abstained=hit.abstained,
            )
        yield ("done", {"cached": True, "abstained": hit.abstained, "source": "kb"})

    async def _cache_store(
        self,
        query: str,
        style: Style,
        kb_version: int,
        *,
        answer: str,
        citations: list[dict[str, Any]],
        abstained: bool,
    ) -> None:
        if self._cache is not None:
            await self._cache.store(
                query, style, kb_version, answer=answer, citations=citations, abstained=abstained
            )

    async def _answer_from_kb(
        self, query: str, style: Style, reranked: list[RetrievedChunk]
    ) -> tuple[str, list[dict[str, Any]], LLMResult, int] | None:
        """Tier 1: grounded KB answer, or ``None`` if the model abstained/uncited."""
        prompt = render_prompt(
            f"study_answer/{style}", 1, question=query, sources=_format_sources(reranked)
        )
        result = await self._gateway.complete(
            [{"role": "user", "content": prompt}], alias=_STYLE_ALIAS[style]
        )
        clean, invalid = verify_citations(result.text, reranked)
        citations: list[dict[str, Any]] = []
        for i, chunk in enumerate(reranked, start=1):
            if f"[{i}]" in clean:
                citations.append(
                    {
                        "n": i,
                        "chunk_id": str(chunk.chunk_id),
                        "source_key": chunk.source_key,
                        "title": chunk.title,
                        "url": chunk.url,
                    }
                )
        if not citations or _is_kb_refusal(clean):
            return None
        return clean, citations, result, invalid

    async def _answer_from_web(
        self, query: str, style: Style, top_k: int
    ) -> tuple[str, list[dict[str, Any]], LLMResult, int] | None:
        """Tier 2: answer grounded in live web results, or ``None`` to fall through."""
        assert self._web is not None
        try:
            results = await self._web.search(query, limit=top_k)
        except Exception as exc:  # network / provider error — degrade, don't fail
            logger.warning("web_search_failed", error=str(exc))
            return None
        if not results:
            return None
        sources = "\n\n".join(
            f"[{i}] {r.title}: {r.snippet}" for i, r in enumerate(results, start=1)
        )
        prompt = render_prompt("study_answer_web", 1, question=query, sources=sources)
        result = await self._gateway.complete(
            [{"role": "user", "content": prompt}], alias=_STYLE_ALIAS[style]
        )
        clean, invalid = verify_citations(result.text, results)
        if _is_web_refusal(clean):
            return None
        citations: list[dict[str, Any]] = []
        for i, r in enumerate(results, start=1):
            if f"[{i}]" in clean:
                citations.append({"n": i, "source_key": "web", "title": r.title, "url": r.url})
        if not citations:
            return None
        return clean, citations, result, invalid

    async def _answer_from_model(self, query: str, style: Style) -> tuple[str, LLMResult]:
        """Tier 3: answer from the model's own knowledge (no sources, no citations)."""
        prompt = render_prompt("study_answer_general", 1, question=query)
        result = await self._gateway.complete(
            [{"role": "user", "content": prompt}], alias=_STYLE_ALIAS[style]
        )
        clean, _ = verify_citations(result.text, [])  # strip any stray [n]; there are no sources
        return clean, result

    async def ask(
        self,
        question: str,
        *,
        conversation_id: uuid.UUID | None = None,
        style: Style = "interview",
        topic_ids: list[str] | None = None,
    ) -> AsyncIterator[StudyEvent]:
        settings = get_settings()

        history = await self._recent_messages(conversation_id) if conversation_id else []
        query = await self._rewrite(question, history) if history else question

        if self._cache is not None:
            hit = await self._cache.lookup(query, style, settings.kb_version)
            record_study_cache("hit" if hit is not None else "miss")
            # Only KB answers are cached now; ignore legacy entries from before the
            # router existed — abstains, and refusal text the old code stored with
            # abstained=False — so a stale "not covered" can't shadow the fallbacks.
            if hit is not None and not hit.abstained and not _is_kb_refusal(hit.answer):
                async for event in self._emit_cached(
                    hit, question=question, style=style, conversation_id=conversation_id
                ):
                    yield event
                return

        retrieved = await self._retriever.retrieve(
            query, top_k=settings.retrieve_top_k, topic_ids=topic_ids
        )
        reranked = self._reranker.rerank(query, retrieved, top_n=settings.rerank_top_n)

        # Tier 1: knowledge base.
        if reranked and reranked[0].score >= settings.abstain_threshold:
            kb = await self._answer_from_kb(query, style, reranked)
            if kb is not None:
                clean, citations, result, invalid = kb
                await self._cache_store(
                    query,
                    style,
                    settings.kb_version,
                    answer=clean,
                    citations=citations,
                    abstained=False,
                )
                async for event in self._emit(
                    question=question,
                    style=style,
                    conversation_id=conversation_id,
                    source="kb",
                    answer=clean,
                    citations=citations,
                    abstained=False,
                    model=result.model,
                    cost_usd=result.cost_usd,
                    latency_ms=result.latency_ms,
                    done_extra={
                        "cost_usd": result.cost_usd,
                        "latency_ms": round(result.latency_ms, 1),
                        "invalid_citations": invalid,
                    },
                ):
                    yield event
                return

        # Tier 2: live web search.
        if self._web is not None:
            web = await self._answer_from_web(query, style, settings.web_search_top_k)
            if web is not None:
                clean, citations, result, invalid = web
                async for event in self._emit(
                    question=question,
                    style=style,
                    conversation_id=conversation_id,
                    source="web",
                    answer=clean,
                    citations=citations,
                    abstained=False,
                    model=result.model,
                    cost_usd=result.cost_usd,
                    latency_ms=result.latency_ms,
                    done_extra={
                        "cost_usd": result.cost_usd,
                        "latency_ms": round(result.latency_ms, 1),
                        "invalid_citations": invalid,
                    },
                ):
                    yield event
                return

        # Tier 3: model's own knowledge (clearly labelled by source="model").
        if settings.parametric_fallback_enabled:
            clean, result = await self._answer_from_model(query, style)
            async for event in self._emit(
                question=question,
                style=style,
                conversation_id=conversation_id,
                source="model",
                answer=clean,
                citations=[],
                abstained=False,
                model=result.model,
                cost_usd=result.cost_usd,
                latency_ms=result.latency_ms,
                done_extra={
                    "cost_usd": result.cost_usd,
                    "latency_ms": round(result.latency_ms, 1),
                },
            ):
                yield event
            return

        # Tier 4: honest abstain.
        nearest = sorted({t for c in reranked for t in c.topic_ids})
        async for event in self._emit(
            question=question,
            style=style,
            conversation_id=conversation_id,
            source="none",
            answer=_ABSTAIN_MSG,
            citations=[],
            abstained=True,
            model=None,
            cost_usd=0.0,
            latency_ms=0.0,
            done_extra={"nearest_topics": nearest},
        ):
            yield event


def build_study_service() -> StudyService:
    settings = get_settings()
    cache = StudyCache.from_settings(settings) if settings.study_cache_enabled else None
    return StudyService(
        HybridRetriever(QdrantVectorStore()),
        Reranker(),
        Gateway(),
        cache=cache,
        web_search=build_web_search(settings),
    )
