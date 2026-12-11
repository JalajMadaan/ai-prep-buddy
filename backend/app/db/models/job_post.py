"""Job post model (M6-T3): a parsed job description mapped to the taxonomy.

A job post is pasted free text; we mask it, extract required skills + seniority,
and map each skill to a topic in the v1 taxonomy. ``required_topics`` is a list of
``{topic_id, weight}`` (weights form a distribution) that the gap analysis and
plan generator (M6-T4/T5) read. Only the masked text is stored (``text_masked``).
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy import text as sa_text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import UUIDAuditBase


class JobPost(UUIDAuditBase):
    __tablename__ = "job_posts"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    company: Mapped[str | None] = mapped_column(String(256), nullable=True)
    title: Mapped[str | None] = mapped_column(String(256), nullable=True)
    industry: Mapped[str | None] = mapped_column(String(64), nullable=True)  # finance, ecommerce, …
    text_masked: Mapped[str] = mapped_column(Text, nullable=False, default="")
    required_topics: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=sa_text("'[]'::jsonb")
    )
    seniority: Mapped[str] = mapped_column(String(16), nullable=False, default="mid")
