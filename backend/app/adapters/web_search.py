"""Web search adapter — Tier 2 of the study fallback router (ADR 0013).

When the knowledge base can't answer a question, the study service grounds its
answer on *live* web results instead of dead-ending. The provider sits behind a
small :class:`WebSearchAdapter` Protocol so it's swappable by config and easy to
fake in tests. :func:`build_web_search` returns ``None`` when the web tier is off
or unconfigured — the router then falls through to the model-knowledge tier.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from app.config import Settings, get_settings
from app.core.logging import get_logger

logger = get_logger("adapters.web_search")


@dataclass(frozen=True)
class WebResult:
    """One search result: enough to ground and cite an answer."""

    title: str
    url: str
    snippet: str


class WebSearchAdapter(Protocol):
    async def search(self, query: str, *, limit: int) -> list[WebResult]: ...


class NullWebSearch:
    """No-op adapter used when the web tier is disabled; always returns nothing."""

    async def search(self, query: str, *, limit: int) -> list[WebResult]:
        return []


class TavilyWebSearch:
    """Tavily Search API — LLM-friendly snippets, free tier, no credit card.

    Docs: POST ``https://api.tavily.com/search`` with Bearer auth; each result
    carries ``title`` / ``url`` / ``content`` (the snippet we ground on).
    """

    _URL = "https://api.tavily.com/search"

    def __init__(self, api_key: str, *, timeout_s: float) -> None:
        self._api_key = api_key
        self._timeout_s = timeout_s

    async def search(self, query: str, *, limit: int) -> list[WebResult]:
        payload: dict[str, Any] = {
            "query": query,
            "max_results": limit,
            "search_depth": "basic",
        }
        headers = {"Authorization": f"Bearer {self._api_key}"}
        async with httpx.AsyncClient(timeout=self._timeout_s) as client:
            resp = await client.post(self._URL, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()

        results: list[WebResult] = []
        for item in data.get("results", [])[:limit]:
            url = str(item.get("url", "")).strip()
            snippet = str(item.get("content", "")).strip()
            title = str(item.get("title", "")).strip() or url
            if url and snippet:
                results.append(WebResult(title=title, url=url, snippet=snippet))
        return results


def build_web_search(settings: Settings | None = None) -> WebSearchAdapter | None:
    """Construct the configured web-search adapter, or ``None`` if the tier is off.

    Returns ``None`` when disabled *or* enabled-but-unconfigured (e.g. no API key),
    so the study router transparently falls back to the model-knowledge tier.
    """
    settings = settings or get_settings()
    if not settings.web_search_enabled:
        return None
    if settings.web_search_provider == "tavily" and settings.tavily_api_key:
        return TavilyWebSearch(settings.tavily_api_key, timeout_s=settings.web_search_timeout_s)
    logger.warning("web_search_enabled but no usable provider/key; web tier disabled")
    return None
