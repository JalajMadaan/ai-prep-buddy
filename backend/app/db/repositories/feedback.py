"""Feedback repository."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.feedback import Feedback


class FeedbackRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        *,
        user_id: uuid.UUID,
        kind: str,
        rating: str,
        session_id: uuid.UUID | None = None,
        turn_id: uuid.UUID | None = None,
        comment: str | None = None,
    ) -> Feedback:
        feedback = Feedback(
            user_id=user_id,
            kind=kind,
            rating=rating,
            session_id=session_id,
            turn_id=turn_id,
            comment=comment,
        )
        self._session.add(feedback)
        await self._session.flush()
        return feedback

    async def counts_since(self, since: datetime) -> dict[tuple[str, str], int]:
        """Feedback counts grouped by (kind, rating) since ``since`` (for the panel)."""
        result = await self._session.execute(
            select(Feedback.kind, Feedback.rating, func.count())
            .where(Feedback.created_at >= since)
            .group_by(Feedback.kind, Feedback.rating)
        )
        return {(kind, rating): int(count) for kind, rating, count in result.all()}
