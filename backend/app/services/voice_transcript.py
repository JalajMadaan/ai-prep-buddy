"""Persist a voice mock's transcript so it gets scored like a chat interview.

A voice session is created (mode="voice") with an empty plan; the LiveKit agent
drives the conversation over its own plan and holds the transcript in memory.
When the call ends, the agent enqueues an arq job that calls ``persist`` here:
it writes the plan and the turns onto the session, marks it ended, and the task
then runs the normal ``score_session`` path — so a spoken mock produces the same
rubric-scored report as a typed one.

Scoring groups candidate turns by ``question_id`` and reads the session ``plan``;
it never looks a question up in the DB to score it (only the skill-map update
does, and it skips gracefully when absent). The voice plan's question "keys" are
YAML strings, not DB UUIDs, and ``Turn.question_id`` is a UUID column — so we map
each key to a deterministic ``uuid5``, used for both the stored plan and the
turns, so answers group to their question. (Skill-map updates don't fire for
voice yet because those uuid5s aren't real questions — a known, logged gap.)
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.db.models.interview_session import InterviewSession, Turn

# Fixed namespace so a given plan key always maps to the same question_id.
_VOICE_NS = uuid.UUID("5f6c0d2e-7a1b-5c3d-9e4f-0a1b2c3d4e5f")


def question_uuid(key: str) -> uuid.UUID:
    """Deterministic UUID for a voice-plan question key (stable across runs)."""
    return uuid.uuid5(_VOICE_NS, key)


class VoiceTranscriptService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def persist(
        self,
        session_id: uuid.UUID,
        plan: list[dict[str, Any]],
        transcript: list[dict[str, Any]],
    ) -> None:
        """Write the plan + transcript onto the session and mark it ended.

        Idempotent: existing turns for the session are cleared first, so a
        re-delivered job doesn't duplicate rows.
        """
        session = await self._session.get(InterviewSession, session_id)
        if session is None:
            raise NotFoundError(f"Interview {session_id} not found")

        session.plan = [
            {
                "question_id": str(question_uuid(str(item["question_id"]))),
                "text": item["text"],
                "required_points": list(item.get("required_points", [])),
                "rubric": item.get("rubric", ""),
            }
            for item in plan
        ]

        await self._session.execute(delete(Turn).where(Turn.session_id == session_id))
        for idx, entry in enumerate(transcript):
            qid_raw = entry.get("q")
            qid = (
                question_uuid(str(qid_raw))
                if entry.get("speaker") == "candidate" and qid_raw
                else None
            )
            self._session.add(
                Turn(
                    session_id=session_id,
                    idx=idx,
                    speaker=entry["speaker"],
                    text_masked=entry["text"],
                    question_id=qid,
                )
            )

        if session.status == "active":
            session.status = "ended"
            session.ended_at = datetime.now(UTC)
        await self._session.flush()
