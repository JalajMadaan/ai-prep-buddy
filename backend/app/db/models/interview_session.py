"""Interview session + turn models (see docs/03)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy import text as sa_text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import UUIDAuditBase


class InterviewSession(UUIDAuditBase):
    __tablename__ = "interview_sessions"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    round: Mapped[str] = mapped_column(String(32))
    persona: Mapped[str] = mapped_column(String(16))
    planned_minutes: Mapped[int] = mapped_column(Integer, default=20)
    mode: Mapped[str] = mapped_column(String(8), default="chat")  # chat | voice
    job_post_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)  # FK added in M6
    status: Mapped[str] = mapped_column(String(16), default="active")  # active|ended|scored|failed
    plan: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=sa_text("'[]'::jsonb")
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    audio_blob_key: Mapped[str | None] = mapped_column(String(256), nullable=True)


class Turn(UUIDAuditBase):
    __tablename__ = "turns"
    __table_args__ = (
        UniqueConstraint("session_id", "idx", name="uq_turns_session_idx"),
        UniqueConstraint("session_id", "idempotency_key", name="uq_turns_session_idem"),
    )

    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("interview_sessions.id", ondelete="CASCADE"), index=True
    )
    idx: Mapped[int] = mapped_column(Integer)
    speaker: Mapped[str] = mapped_column(String(16))  # interviewer | candidate
    text_masked: Mapped[str] = mapped_column(Text)
    question_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
