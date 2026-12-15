"""Tiered study router (ADR 0013): KB -> web -> model -> abstain.

All tiers are driven with fakes (no network). The gateway returns a fixed text;
each test shapes the inputs so a specific tier wins, and asserts ``meta.source``.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Sequence
from typing import Any

import pytest

from app.adapters.web_search import WebResult
from app.config import Settings
from app.rag.retriever import RetrievedChunk
from app.services import study as study_module
from app.services.study import StudyEvent, StudyService


def _chunk(score: float) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=uuid.uuid4(),
        score=score,
        source_key="notes/llm_attention.md",
        text="Attention scales scores by 1/sqrt(d_k).",
        title="Attention",
        url=None,
        section_path="",
        topic_ids=["llm.attention"],
    )


class _FakeRetriever:
    def __init__(self, chunks: list[RetrievedChunk]) -> None:
        self._chunks = chunks

    async def retrieve(
        self, question: str, *, top_k: int | None = None, topic_ids: list[str] | None = None
    ) -> list[RetrievedChunk]:
        return self._chunks


class _FakeReranker:
    def __init__(self, chunks: list[RetrievedChunk]) -> None:
        self._chunks = chunks

    def rerank(
        self, query: str, chunks: Sequence[RetrievedChunk], *, top_n: int | None = None
    ) -> list[RetrievedChunk]:
        return self._chunks


class _FakeResult:
    def __init__(self, text: str) -> None:
        self.text = text
        self.model = "fake/model"
        self.cost_usd = 0.0001
        self.latency_ms = 12.0


class _FakeGateway:
    def __init__(self, text: str) -> None:
        self._text = text

    async def complete(self, messages: Any, *, alias: str, **kw: Any) -> _FakeResult:
        return _FakeResult(self._text)


class _FakeWebSearch:
    """Returns canned results, or raises, to exercise the web tier + its fallback."""

    def __init__(self, results: list[WebResult] | None = None, *, raises: bool = False) -> None:
        self._results = results or []
        self._raises = raises

    async def search(self, query: str, *, limit: int) -> list[WebResult]:
        if self._raises:
            raise RuntimeError("provider down")
        return self._results


async def _collect(agen: AsyncIterator[StudyEvent]) -> list[StudyEvent]:
    return [event async for event in agen]


def _service(
    chunks: list[RetrievedChunk], answer: str, *, web: _FakeWebSearch | None = None
) -> StudyService:
    return StudyService(
        _FakeRetriever(chunks),  # type: ignore[arg-type]
        _FakeReranker(chunks),  # type: ignore[arg-type]
        _FakeGateway(answer),  # type: ignore[arg-type]
        web_search=web,  # type: ignore[arg-type]
    )


def _meta(events: list[StudyEvent]) -> dict[str, Any]:
    return events[0][1]


async def test_kb_miss_falls_back_to_model(monkeypatch: pytest.MonkeyPatch) -> None:
    # KB chunks exist but the model's answer carries no citation -> treated as a KB
    # miss; with no web tier, the model-knowledge tier answers.
    monkeypatch.setattr(
        study_module, "get_settings", lambda: Settings(parametric_fallback_enabled=True)
    )
    svc = _service([_chunk(5.0)], "CLIP aligns images and text in a shared embedding space.")
    events = await _collect(svc.ask("what is CLIP?"))
    assert _meta(events) == {"abstained": False, "source": "model"}
    assert not any(kind == "citation" for kind, _ in events)
    assert events[-1][1]["source"] == "model"


async def test_web_tier_grounds_and_cites(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        study_module, "get_settings", lambda: Settings(parametric_fallback_enabled=True)
    )
    results = [
        WebResult(
            title="CLIP paper", url="https://arxiv.org/abs/2103.00020", snippet="contrastive"
        ),
        WebResult(title="OpenAI blog", url="https://openai.com/clip", snippet="zero-shot"),
    ]
    # No KB chunks -> Tier 1 skipped; the web answer cites [1].
    svc = _service([], "CLIP uses contrastive pretraining [1].", web=_FakeWebSearch(results))
    events = await _collect(svc.ask("what is CLIP?"))
    assert _meta(events) == {"abstained": False, "source": "web"}
    citations = [data for kind, data in events if kind == "citation"]
    assert citations and citations[0]["source_key"] == "web"
    assert citations[0]["url"] == "https://arxiv.org/abs/2103.00020"


async def test_web_failure_falls_to_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        study_module, "get_settings", lambda: Settings(parametric_fallback_enabled=True)
    )
    svc = _service([], "A general explanation of CLIP.", web=_FakeWebSearch(raises=True))
    events = await _collect(svc.ask("what is CLIP?"))
    assert _meta(events)["source"] == "model"


async def test_web_empty_falls_to_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        study_module, "get_settings", lambda: Settings(parametric_fallback_enabled=True)
    )
    svc = _service([], "A general explanation of CLIP.", web=_FakeWebSearch([]))
    events = await _collect(svc.ask("what is CLIP?"))
    assert _meta(events)["source"] == "model"
