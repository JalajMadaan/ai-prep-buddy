"""Web search adapter (Tier 2): Tavily parsing, null adapter, and the factory."""

from __future__ import annotations

from typing import Any

import pytest

from app.adapters import web_search
from app.adapters.web_search import NullWebSearch, TavilyWebSearch, build_web_search
from app.config import Settings


class _Resp:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict[str, Any]:
        return self._payload


def _fake_async_client(payload: dict[str, Any]) -> Any:
    class _Client:
        def __init__(self, *a: Any, **k: Any) -> None:
            pass

        async def __aenter__(self) -> _Client:
            return self

        async def __aexit__(self, *a: Any) -> bool:
            return False

        async def post(self, *a: Any, **k: Any) -> _Resp:
            return _Resp(payload)

    return _Client


async def test_null_adapter_returns_nothing() -> None:
    assert await NullWebSearch().search("anything", limit=5) == []


async def test_tavily_parses_results(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = {
        "results": [
            {"title": "CLIP", "url": "https://arxiv.org/abs/2103.00020", "content": "contrastive"},
            {"title": "", "url": "https://openai.com/clip", "content": "zero-shot"},
            {"title": "no url", "url": "", "content": "skip me"},  # dropped: no url
        ]
    }
    monkeypatch.setattr(web_search.httpx, "AsyncClient", _fake_async_client(payload))
    results = await TavilyWebSearch("tvly-key", timeout_s=8.0).search("what is CLIP?", limit=5)
    assert [r.url for r in results] == [
        "https://arxiv.org/abs/2103.00020",
        "https://openai.com/clip",
    ]
    assert results[1].title == "https://openai.com/clip"  # title falls back to url


def test_factory_disabled_returns_none() -> None:
    assert build_web_search(Settings(web_search_enabled=False)) is None


def test_factory_enabled_without_key_returns_none() -> None:
    assert build_web_search(Settings(web_search_enabled=True, tavily_api_key="")) is None


def test_factory_enabled_with_key_builds_tavily() -> None:
    adapter = build_web_search(Settings(web_search_enabled=True, tavily_api_key="tvly-key"))
    assert isinstance(adapter, TavilyWebSearch)
