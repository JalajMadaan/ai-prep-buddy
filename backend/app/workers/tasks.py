"""arq task bodies. Thin wrappers that open a DB session and call a service."""

from __future__ import annotations

import json
import uuid
from contextlib import suppress
from functools import lru_cache
from typing import Any

from app.adapters.monitoring import get_monitor
from app.adapters.storage import get_blob_store
from app.config import get_settings
from app.core.logging import get_logger
from app.db.session import get_sessionmaker
from app.evals.judge import Judge
from app.llm.gateway import Gateway
from app.services.interview_scoring import InterviewScoringService
from app.services.quality import QualityService
from app.services.resume import ResumeService
from app.services.study import StudyService, build_study_service
from app.services.voice_transcript import VoiceTranscriptService

logger = get_logger("workers.tasks")


@lru_cache
def _study() -> StudyService:
    # Built once per worker process (loads the reranker model); reused per task.
    return build_study_service()


def _scoring_service(session: Any) -> InterviewScoringService:
    study = _study()

    async def model_answer(question: str) -> str:
        parts: list[str] = []
        async for kind, data in study.ask(question, style="interview"):
            if kind == "token":
                parts.append(str(data.get("text", "")))
        return "".join(parts)

    return InterviewScoringService(session, Judge(Gateway()), model_answer_fn=model_answer)


async def score_session(ctx: dict[str, Any], session_id: str) -> str:
    """Score a finished interview, persist its report, and run online monitoring.

    Monitoring (sampling into human review + pushing the Langfuse score) is
    best-effort: it must never fail the scoring job.
    """
    sid = uuid.UUID(session_id)
    settings = get_settings()
    async with get_sessionmaker()() as session:
        report = await _scoring_service(session).score(sid)
        # ~review_sample_rate of sessions go to the blind human review queue.
        sampled = await QualityService(session).sample_into_review(
            sid, rate=settings.review_sample_rate
        )
        await session.commit()
        report_id = str(report.id)
        overall = report.overall
    # Online score to Langfuse (no-op unless configured).
    with suppress(Exception):
        get_monitor().record_score("interview_overall", float(overall), session_id=session_id)
    logger.info("interview_scored", session_id=session_id, overall=overall, sampled=sampled)
    return report_id


async def persist_voice_transcript(ctx: dict[str, Any], payload: str) -> str:
    """Persist a voice mock's transcript onto its session, then score it.

    ``payload`` is JSON ``{session_id, plan, transcript}`` sent by the LiveKit
    agent at end of call. DB work happens here (the worker has the right event
    loop), not in the agent process. Scoring reuses :func:`score_session`.
    """
    data = json.loads(payload)
    sid = uuid.UUID(data["session_id"])
    async with get_sessionmaker()() as session:
        await VoiceTranscriptService(session).persist(sid, data["plan"], data["transcript"])
        await session.commit()
    logger.info("voice_transcript_persisted", session_id=str(sid), turns=len(data["transcript"]))
    return await score_session(ctx, str(sid))


async def parse_resume(ctx: dict[str, Any], user_id: str, blob_key: str) -> str:
    """Parse an uploaded resume PDF, mask PII, extract facts into the profile.

    Runs off the request path: reads the stored blob, then text -> mask -> LLM
    extraction -> ``profiles.resume_facts``.
    """
    uid = uuid.UUID(user_id)
    data = await get_blob_store().get(blob_key)
    async with get_sessionmaker()() as session:
        await ResumeService(session, Gateway()).process(uid, blob_key, data)
        await session.commit()
    logger.info("resume_parsed", user_id=user_id)
    return user_id
