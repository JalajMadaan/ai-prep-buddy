"""User feedback on interviews: fairness verdicts + follow-up ratings.

Collected now, consumed as preference signal for DPO in M8 (see docs/06). Kept
deliberately general: ``kind`` says what's being rated, ``rating`` is the signal,
and ``turn_id`` optionally pins it to one interviewer turn.
"""

from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import UUIDAuditBase


class Feedback(UUIDAuditBase):
    __tablename__ = "feedback"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("interview_sessions.id", ondelete="CASCADE"), nullable=True, index=True
    )
    turn_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    kind: Mapped[str] = mapped_column(String(16))  # fairness | followup
    rating: Mapped[str] = mapped_column(String(16))  # fair | unfair | up | down | 1..5
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
