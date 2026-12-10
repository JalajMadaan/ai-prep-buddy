"""User profile model (M6-T1): one row per user, holding masked resume facts.

Keyed by ``user_id`` (one profile per user). ``resume_facts`` is the masked,
structured extraction (skills, projects); ``resume_blob_key`` points at the
stored PDF. Status is derived, not stored: facts present -> ready, a blob key but
no facts -> processing, neither -> empty (see services/resume.profile_status).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy import text as sa_text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Profile(Base):
    __tablename__ = "profiles"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    resume_blob_key: Mapped[str | None] = mapped_column(String(256), nullable=True)
    resume_facts: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=sa_text("'{}'::jsonb")
    )
    target_roles: Mapped[list[str]] = mapped_column(
        ARRAY(String), nullable=False, default=list, server_default=sa_text("'{}'::text[]")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
