"""Human grading models (docs/05 §2.3): items to grade + per-grader scores.

A GradingItem is one (answer segment, rubric dimension) to score; HumanGrade is
one grader's 1-5 score for an item. The judge's score lives in interview_reports
and is deliberately never joined here, so the grading queue is blind.
"""

from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import UUIDAuditBase


class GradingItem(UUIDAuditBase):
    __tablename__ = "grading_items"
    __table_args__ = (
        UniqueConstraint("session_id", "question_id", "dimension", name="uq_grading_item"),
    )

    session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("interview_sessions.id", ondelete="CASCADE"), nullable=True, index=True
    )
    question_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    question_text: Mapped[str] = mapped_column(Text)
    dimension: Mapped[str] = mapped_column(String(64))
    segment: Mapped[str] = mapped_column(Text)  # the candidate answer being graded


class HumanGrade(UUIDAuditBase):
    __tablename__ = "human_grades"
    __table_args__ = (UniqueConstraint("item_id", "grader", name="uq_human_grade"),)

    item_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("grading_items.id", ondelete="CASCADE"), index=True
    )
    grader: Mapped[str] = mapped_column(String(64))
    score: Mapped[int] = mapped_column(Integer)  # 1-5
