"""Unit tests for the study semantic cache (M7-T4)."""

from __future__ import annotations

from typing import Any

from app.services.study import StudyService
from app.services.study_cache import CachedAnswer, StudyCache, best_match


def _embed(text: str) -> list[float]:
    # Toy embedder: QLoRA-ish questions point one way, everything else the other.
    return [1.0, 0.0] if "qlora" in text.lower() else [0.0, 1.0]


class _FakeRedis:
    def __init__(self) -> None:
        self.lists: dict[str, list[str]] = {}
        self.expires: dict[str, int] = {}

    async def lpush(self, name: str, *values: str) -> int:
        lst = self.lists.setdefault(name, [])
        for v in values:
            lst.insert(0, v)
        return len(lst)

    async def ltrim(self, name: str, start: int, end: int) -> bool:
        lst = self.lists.get(name, [])
        stop = len(lst) if end == -1 else end + 1
        self.lists[name] = lst[start:stop]
        return True

    async def lrange(self, name: str, start: int, end: int) -> list[str]:
        lst = self.lists.get(name, [])
        stop = len(lst) if end == -1 else end + 1
        return lst[start:stop]

    async def expire(self, name: str, seconds: int) -> bool:
        self.expires[name] = seconds
        return True


def test_best_match_threshold() -> None:
    assert best_match([1.0, 0.0], [[1.0, 0.0], [0.0, 1.0]], 0.95) == 0
    assert best_match([0.1, 0.99], [[1.0, 0.0]], 0.95) is None  # too dissimilar
    assert best_match([1.0, 0.0], [], 0.95) is None


async def test_cache_hit_on_paraphrase_miss_otherwise() -> None:
    cache = StudyCache(_FakeRedis(), _embed, threshold=0.95, cap=500, ttl=100)
    assert await cache.lookup("q", "concise", 1) is None  # empty bucket

    await cache.store(
        "What is QLoRA?", "concise", 1, answer="A", citations=[{"n": 1}], abstained=False
    )
    hit = await cache.lookup("explain qlora please", "concise", 1)
    assert hit is not None and hit.answer == "A" and hit.abstained is False
    assert hit.citations == [{"n": 1}]

    assert await cache.lookup("totally unrelated thing", "concise", 1) is None  # dissimilar
    assert await cache.lookup("explain qlora", "deep", 1) is None  # different style bucket
    assert await cache.lookup("explain qlora", "concise", 2) is None  # kb_version bump invalidates


async def test_cache_caps_entries() -> None:
    fake = _FakeRedis()
    cache = StudyCache(fake, _embed, threshold=0.95, cap=2, ttl=100)
    for i in range(5):
        await cache.store(f"q{i} qlora", "concise", 1, answer=str(i), citations=[], abstained=False)
    assert len(fake.lists["studycache:1:concise"]) == 2  # LTRIM kept only the cap


# ---- StudyService short-circuits on a cache hit ----


class _BoomRetriever:
    async def retrieve(self, *a: Any, **k: Any) -> Any:
        raise AssertionError("retrieve must not run on a cache hit")


class _BoomReranker:
    def rerank(self, *a: Any, **k: Any) -> Any:
        raise AssertionError("rerank must not run on a cache hit")


class _BoomGateway:
    async def complete(self, *a: Any, **k: Any) -> Any:
        raise AssertionError("LLM must not be called on a cache hit")


class _CacheHit:
    async def lookup(self, query: str, style: str, kb_version: int) -> CachedAnswer:
        return CachedAnswer(answer="cached answer", citations=[{"n": 1}], abstained=False)

    async def store(self, *a: Any, **k: Any) -> None:  # pragma: no cover - not hit here
        raise AssertionError("store must not run on a hit")


async def test_study_service_serves_cache_without_llm() -> None:
    svc = StudyService(
        _BoomRetriever(),  # type: ignore[arg-type]
        _BoomReranker(),  # type: ignore[arg-type]
        _BoomGateway(),  # type: ignore[arg-type]
        cache=_CacheHit(),  # type: ignore[arg-type]
    )
    events = [ev async for ev in svc.ask("what is qlora", style="concise")]

    assert ("meta", {"abstained": False, "cached": True, "source": "kb"}) in events
    assert any(e[0] == "token" and e[1]["text"] == "cached answer" for e in events)
    assert any(e[0] == "citation" for e in events)
    assert events[-1] == ("done", {"cached": True, "abstained": False, "source": "kb"})


class _RefusalCacheHit:
    """Legacy poison: the old code cached the refusal sentence with abstained=False."""

    async def lookup(self, query: str, style: str, kb_version: int) -> CachedAnswer:
        return CachedAnswer(
            answer="This isn't covered in the knowledge base yet.", citations=[], abstained=False
        )

    async def store(self, *a: Any, **k: Any) -> None:  # pragma: no cover
        raise AssertionError("store must not run on a hit")


class _EmptyRetriever:
    async def retrieve(self, *a: Any, **k: Any) -> list[Any]:
        return []


class _EmptyReranker:
    def rerank(self, *a: Any, **k: Any) -> list[Any]:
        return []


class _StubResult:
    def __init__(self, text: str) -> None:
        self.text = text
        self.model = "fake/model"
        self.cost_usd = 0.0
        self.latency_ms = 1.0


class _TextGateway:
    def __init__(self, text: str) -> None:
        self._text = text

    async def complete(self, *a: Any, **k: Any) -> Any:
        return _StubResult(self._text)


async def test_study_service_ignores_cached_refusal() -> None:
    # A stale refusal entry must NOT shadow the fallback router: treat it as a miss
    # and route onward (here: the model-knowledge tier answers).
    svc = StudyService(
        _EmptyRetriever(),  # type: ignore[arg-type]
        _EmptyReranker(),  # type: ignore[arg-type]
        _TextGateway("A general explanation of CLIP."),  # type: ignore[arg-type]
        cache=_RefusalCacheHit(),  # type: ignore[arg-type]
    )
    events = [ev async for ev in svc.ask("what is CLIP?", style="concise")]
    assert events[0] == ("meta", {"abstained": False, "source": "model"})
