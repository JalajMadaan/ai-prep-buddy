"""Interview report model: one scored report per (session, judge_version)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import Float, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy import text as sa_text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import UUIDAuditBase


class InterviewReport(UUIDAuditBase):
    __tablename__ = "interview_reports"
    # Idempotent by judge_version: re-scoring with the same version replaces the
    # row (upsert), a new version adds a separate row.
    __table_args__ = (
        UniqueConstraint("session_id", "judge_version", name="uq_report_session_judge"),
    )

    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("interview_sessions.id", ondelete="CASCADE"), index=True
    )
    judge_version: Mapped[str] = mapped_column(String(32))
    overall: Mapped[float] = mapped_column(Float, default=0.0)
    weakest_dimension: Mapped[str | None] = mapped_column(String(64), nullable=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    # Per-question scores: [{question_id, question, score, model_answer,
    #   dimensions:[{key, weight, score, rationale, evidence, evidence_valid}]}]
    questions: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=sa_text("'[]'::jsonb")
    )
