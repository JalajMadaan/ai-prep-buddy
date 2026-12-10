"""Resume service (M6-T1): parse a PDF, mask PII, extract structured facts.

The request path only stores the upload and enqueues work; this runs in the
worker. The order matters for privacy: we extract text, **mask it**, and only
then send it to the LLM and persist it — raw PII never reaches a prompt, a log,
or the ``profiles`` row.
"""

from __future__ import annotations

import io
import uuid
from typing import Any

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.injection import wrap_untrusted
from app.core.logging import get_logger
from app.core.pii import mask_pii
from app.db.models.profile import Profile
from app.llm.gateway import Gateway
from app.prompts.registry import render_prompt
from app.services.injection import InjectionGuard

logger = get_logger("services.resume")


class Project(BaseModel):
    name: str = ""
    tech: list[str] = []
    decisions: str = ""
    impact: str = ""


class ResumeFacts(BaseModel):
    skills: list[str] = []
    projects: list[Project] = []


def extract_text(pdf_bytes: bytes) -> str:
    """Pull plain text from a PDF (CPU-bound; call from a worker)."""
    import pdfplumber  # lazy: heavy import, only needed in the worker

    parts: list[str] = []
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for page in pdf.pages:
            parts.append(page.extract_text() or "")
    return "\n".join(parts).strip()


def profile_status(profile: Profile | None) -> str:
    """Derive the profile state for the poll endpoint (not stored)."""
    if profile is None or not profile.resume_blob_key:
        return "empty"
    return "ready" if profile.resume_facts else "processing"


class ResumeService:
    def __init__(
        self,
        session: AsyncSession,
        gateway: Gateway | None = None,
        guard: InjectionGuard | None = None,
    ) -> None:
        # gateway is only needed for extraction (the worker); the upload/read
        # endpoints construct this service without one.
        self._session = session
        self._gateway = gateway
        s = get_settings()
        self._injection_enabled = s.injection_check_enabled
        if guard is not None:
            self._guard = guard
        else:
            self._guard = InjectionGuard(gateway, use_llm=s.injection_llm_enabled)

    async def mark_processing(self, user_id: uuid.UUID, blob_key: str) -> Profile:
        """Record the uploaded blob and clear old facts (status -> processing)."""
        profile = await self._session.get(Profile, user_id)
        if profile is None:
            profile = Profile(user_id=user_id)
            self._session.add(profile)
        profile.resume_blob_key = blob_key
        profile.resume_facts = {}
        await self._session.flush()
        return profile

    async def facts_from_text(self, raw_text: str) -> ResumeFacts:
        """Mask, screen for injection, then extract facts from fenced untrusted text.

        Order is privacy- and safety-critical: mask first (no raw PII to the LLM),
        then screen for injection (telemetry), then extract from the text wrapped
        in a nonce fence so a planted instruction can't escape its data block.
        Detection is logged but does not block extraction — framing is the defence.
        """
        if self._gateway is None:
            raise RuntimeError("ResumeService needs a gateway to extract facts")
        masked = mask_pii(raw_text)
        if self._injection_enabled:
            verdict = await self._guard.check(masked)
            if verdict.detected:
                logger.warning(
                    "injection_detected",
                    kind="resume",
                    source=verdict.source,
                    reasons=verdict.reasons,
                )
        prompt = render_prompt("resume_extract", 2, resume_text=wrap_untrusted(masked))
        return await self._gateway.structured(
            [{"role": "user", "content": prompt}], ResumeFacts, alias="fast"
        )

    async def store(self, user_id: uuid.UUID, blob_key: str, facts: ResumeFacts) -> Profile:
        """Upsert the user's profile with the blob key and extracted facts."""
        profile = await self._session.get(Profile, user_id)
        if profile is None:
            profile = Profile(user_id=user_id)
            self._session.add(profile)
        profile.resume_blob_key = blob_key
        profile.resume_facts = facts.model_dump()
        await self._session.flush()
        return profile

    async def process(self, user_id: uuid.UUID, blob_key: str, pdf_bytes: bytes) -> ResumeFacts:
        """Full pipeline: text -> mask -> extract -> persist."""
        text = extract_text(pdf_bytes)
        facts = await self.facts_from_text(text)
        await self.store(user_id, blob_key, facts)
        logger.info(
            "resume_processed",
            user_id=str(user_id),
            skills=len(facts.skills),
            projects=len(facts.projects),
        )
        return facts

    async def view(self, user_id: uuid.UUID) -> dict[str, Any]:
        """The GET /v1/profile payload: facts + target roles + derived status."""
        profile = await self._session.get(Profile, user_id)
        return {
            "status": profile_status(profile),
            "resume_facts": profile.resume_facts if profile else {},
            "target_roles": list(profile.target_roles) if profile else [],
        }
