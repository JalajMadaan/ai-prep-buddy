"""Enqueue arq jobs from any process (API, LiveKit agent).

Kept separate from ``workers.main`` on purpose: importing ``main`` runs
``configure_event_loop()`` (a SelectorEventLoop policy psycopg needs on Windows),
which we must NOT impose on the LiveKit agent process. This module only talks to
Redis, so it's safe to import anywhere.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from arq import create_pool
from arq.connections import RedisSettings

from app.config import get_settings


def _redis_settings() -> RedisSettings:
    return RedisSettings.from_dsn(get_settings().redis_url)


async def enqueue_score(session_id: uuid.UUID) -> None:
    """Enqueue a scoring job for a finished interview."""
    pool = await create_pool(_redis_settings())
    try:
        await pool.enqueue_job("score_session", str(session_id))
    finally:
        await pool.aclose()


async def enqueue_persist_voice_transcript(
    session_id: uuid.UUID,
    plan: list[dict[str, Any]],
    transcript: list[dict[str, Any]],
) -> None:
    """Enqueue persistence + scoring of a voice mock (called by the LiveKit agent).

    Goes over Redis so the agent process never touches Postgres directly (the
    worker has the SelectorEventLoop psycopg needs on Windows).
    """
    pool = await create_pool(_redis_settings())
    try:
        payload = json.dumps(
            {"session_id": str(session_id), "plan": plan, "transcript": transcript}
        )
        await pool.enqueue_job("persist_voice_transcript", payload)
    finally:
        await pool.aclose()


async def enqueue_parse_resume(user_id: uuid.UUID, blob_key: str) -> None:
    """Enqueue resume parsing + fact extraction for an uploaded PDF."""
    pool = await create_pool(_redis_settings())
    try:
        await pool.enqueue_job("parse_resume", str(user_id), blob_key)
    finally:
        await pool.aclose()
