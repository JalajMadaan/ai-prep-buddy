"""Study-plan model (M6-T5): a week-by-week prep schedule for a target job.

Built by the deterministic scheduler from the user's gaps against a job post's
required topics. ``items`` is the schedule ([{day, kind, topic_ids, round}]);
``readiness`` is a snapshot taken at creation so ``GET`` can show progress (stored
snapshot vs live readiness). ``summary`` is the LLM-worded overview (M6-T5 adds it
to the spec; a deterministic template is used when no gateway is configured).
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import ForeignKey, Integer, Text, Uuid
from sqlalchemy import text as sa_text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import UUIDAuditBase


class Plan(UUIDAuditBase):
    __tablename__ = "plans"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    job_post_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    weeks: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    items: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=sa_text("'[]'::jsonb")
    )
    readiness: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=sa_text("'{}'::jsonb")
    )
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
