"""Job-post parsing → taxonomy topics (M6-T3).

Pipeline (reuses M6-T1 masking + M6-T2 injection framing):

    mask → injection guard (telemetry) → fence → LLM structured extract
         → map each skill to a taxonomy topic → aggregate weights → persist

The LLM extracts skills (name, importance, a *suggested* topic_id) and seniority.
We never trust the suggested id: if it's a valid taxonomy id we take it, otherwise
we map the skill phrase to the nearest topic by embedding (:class:`TaxonomyMapper`).
Weights are importance-based, summed per topic and normalised to a distribution,
so M6-T4 readiness can do sum(weight * mastery).
"""

from __future__ import annotations

import uuid
from typing import Any, Literal

import anyio
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.injection import wrap_untrusted
from app.core.logging import get_logger
from app.core.pii import mask_pii
from app.db.models.job_post import JobPost
from app.llm.gateway import Gateway
from app.prompts.registry import render_prompt
from app.services.injection import InjectionGuard
from app.services.taxonomy import TaxonomyMapper, canonical_ids, default_mapper, topic_catalog

logger = get_logger("services.jobpost")

Seniority = Literal["junior", "mid", "senior", "staff", "lead"]
Importance = Literal["must_have", "nice_to_have"]

_IMPORTANCE_WEIGHT: dict[str, float] = {"must_have": 1.0, "nice_to_have": 0.5}


class ExtractedSkill(BaseModel):
    name: str = ""
    importance: Importance = "must_have"
    topic_id: str = ""  # the LLM's suggested id; validated/overridden in code


class ExtractedJobPost(BaseModel):
    skills: list[ExtractedSkill] = []
    seniority: Seniority = "mid"
    industry: str = ""


class JobPostService:
    def __init__(
        self,
        session: AsyncSession | None = None,
        gateway: Gateway | None = None,
        *,
        guard: InjectionGuard | None = None,
        mapper: TaxonomyMapper | None = None,
    ) -> None:
        self._session = session
        self._gateway = gateway
        self._mapper = mapper
        s = get_settings()
        self._injection_enabled = s.injection_check_enabled
        self._max_topics = s.jobpost_max_topics
        self._guard = (
            guard if guard is not None else InjectionGuard(gateway, use_llm=s.injection_llm_enabled)
        )

    async def _extract_from_masked(self, masked: str) -> ExtractedJobPost:
        if self._gateway is None:
            raise RuntimeError("JobPostService needs a gateway to extract")
        if self._injection_enabled:
            verdict = await self._guard.check(masked)
            if verdict.detected:
                logger.warning(
                    "injection_detected",
                    kind="job_post",
                    source=verdict.source,
                    reasons=verdict.reasons,
                )
        prompt = render_prompt(
            "jobpost_extract", 2, topic_catalog=topic_catalog(), job_post=wrap_untrusted(masked)
        )
        return await self._gateway.structured(
            [{"role": "user", "content": prompt}], ExtractedJobPost, alias="fast"
        )

    async def extract(self, text: str) -> ExtractedJobPost:
        """Mask, screen, and extract structured requirements from raw job-post text."""
        return await self._extract_from_masked(mask_pii(text))

    async def map_topics(self, extracted: ExtractedJobPost) -> list[dict[str, Any]]:
        """Resolve each skill to a topic and aggregate into {topic_id, weight} (sums to 1)."""
        valid = canonical_ids()
        resolved: list[tuple[str, float]] = []  # (topic_id, weight) before aggregation
        to_embed: list[tuple[int, ExtractedSkill]] = []  # skills needing the mapper

        for skill in extracted.skills:
            weight = _IMPORTANCE_WEIGHT.get(skill.importance, 1.0)
            if skill.topic_id in valid:
                resolved.append((skill.topic_id, weight))
            elif skill.name.strip():
                to_embed.append((len(resolved), skill))
                resolved.append(("", weight))  # placeholder, filled after embedding

        if to_embed:
            mapper = self._mapper if self._mapper is not None else default_mapper()
            phrases = [skill.name for _, skill in to_embed]
            # Embedding is CPU-bound; keep it off the event loop.
            mapped = await anyio.to_thread.run_sync(mapper.map_phrases, phrases)
            for (slot, _), result in zip(to_embed, mapped, strict=True):
                topic_id, weight = result.topic_id, resolved[slot][1]
                resolved[slot] = (topic_id or "", weight)

        # Aggregate weights per topic, drop unmapped, normalise to a distribution.
        totals: dict[str, float] = {}
        for topic_id, weight in resolved:
            if topic_id:
                totals[topic_id] = totals.get(topic_id, 0.0) + weight
        if not totals:
            return []
        ranked = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)[: self._max_topics]
        total = sum(w for _, w in ranked)
        return [{"topic_id": tid, "weight": round(w / total, 4)} for tid, w in ranked]

    async def create(
        self, user_id: uuid.UUID, *, company: str | None, title: str | None, text: str
    ) -> JobPost:
        """Full pipeline + persist a ``job_posts`` row. Returns the row."""
        if self._session is None:
            raise RuntimeError("JobPostService needs a session to create")
        masked = mask_pii(text)
        extracted = await self._extract_from_masked(masked)
        required_topics = await self.map_topics(extracted)
        job_post = JobPost(
            user_id=user_id,
            company=company,
            title=title,
            industry=extracted.industry or None,
            text_masked=masked,
            required_topics=required_topics,
            seniority=extracted.seniority,
        )
        self._session.add(job_post)
        await self._session.flush()
        logger.info(
            "job_post_parsed",
            user_id=str(user_id),
            topics=len(required_topics),
            seniority=extracted.seniority,
        )
        return job_post
