"""Unit tests for the job-post service (M6-T3): extraction framing + topic mapping."""

from __future__ import annotations

from typing import Any

from app.services.injection import _InjectionCheck
from app.services.jobpost import ExtractedJobPost, ExtractedSkill, JobPostService
from app.services.taxonomy import MappedTopic


class _FakeGateway:
    """Schema-aware: the guard asks for _InjectionCheck, extraction for the job post."""

    def __init__(self, extracted: ExtractedJobPost) -> None:
        self._extracted = extracted
        self.extract_seen: Any = None

    async def structured(self, messages: Any, schema: Any, *, alias: str) -> Any:
        if schema is _InjectionCheck:
            return _InjectionCheck(injected=False)
        self.extract_seen = messages
        return self._extracted


class _FakeMapper:
    """Returns canned mappings for the phrases it's given, in order."""

    def __init__(self, results: list[MappedTopic]) -> None:
        self._results = results
        self.seen: list[str] | None = None

    def map_phrases(self, phrases: list[str]) -> list[MappedTopic]:
        self.seen = phrases
        return self._results


async def test_extract_masks_and_fences_the_job_post() -> None:
    gw = _FakeGateway(ExtractedJobPost(seniority="senior"))
    svc = JobPostService(gateway=gw)  # type: ignore[arg-type]

    await svc.extract("Email jobs@acme.com. Senior role building RAG with Qdrant.")

    prompt = gw.extract_seen[0]["content"]
    assert "jobs@acme.com" not in prompt and "[EMAIL]" in prompt  # masked
    assert "<<DOCUMENT " in prompt and "<<END DOCUMENT " in prompt  # fenced


async def test_map_topics_uses_valid_suggested_id_and_embeds_the_rest() -> None:
    extracted = ExtractedJobPost(
        skills=[
            ExtractedSkill(name="RAG", importance="must_have", topic_id="rag.chunking"),
            ExtractedSkill(name="vector databases", importance="must_have", topic_id="not.real"),
            ExtractedSkill(name="gibberish", importance="nice_to_have", topic_id=""),
        ],
        seniority="senior",
    )
    # The mapper only sees the two skills with no valid suggested id.
    mapper = _FakeMapper([MappedTopic("ret.dense", 0.8), MappedTopic(None, 0.1)])
    svc = JobPostService(gateway=None, mapper=mapper)  # type: ignore[arg-type]

    topics = await svc.map_topics(extracted)

    assert mapper.seen == ["vector databases", "gibberish"]
    # rag.chunking (valid id) + ret.dense (embedded); gibberish mapped to None -> dropped.
    ids = {t["topic_id"] for t in topics}
    assert ids == {"rag.chunking", "ret.dense"}
    assert abs(sum(t["weight"] for t in topics) - 1.0) < 1e-9  # weights form a distribution


async def test_map_topics_aggregates_duplicate_topics() -> None:
    extracted = ExtractedJobPost(
        skills=[
            ExtractedSkill(name="SQL", importance="must_have", topic_id="data.sql"),
            ExtractedSkill(name="joins", importance="must_have", topic_id="data.sql"),
        ]
    )
    svc = JobPostService(gateway=None)  # type: ignore[arg-type]

    topics = await svc.map_topics(extracted)

    assert topics == [{"topic_id": "data.sql", "weight": 1.0}]  # merged into one, normalised


async def test_map_topics_empty_when_nothing_maps() -> None:
    extracted = ExtractedJobPost(
        skills=[ExtractedSkill(name="x", topic_id="")],
    )
    mapper = _FakeMapper([MappedTopic(None, 0.0)])
    svc = JobPostService(gateway=None, mapper=mapper)  # type: ignore[arg-type]

    assert await svc.map_topics(extracted) == []
