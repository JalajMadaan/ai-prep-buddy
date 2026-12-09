"""Feedback service: validate and persist user feedback on interviews."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ValidationError
from app.db.models.feedback import Feedback
from app.db.repositories.feedback import FeedbackRepository

# Allowed ratings per feedback kind (keeps the training signal clean for DPO).
_ALLOWED: dict[str, set[str]] = {
    "fairness": {"fair", "unfair"},
    "followup": {"up", "down", "1", "2", "3", "4", "5"},
}


class FeedbackService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def submit(
        self,
        *,
        user_id: uuid.UUID,
        kind: str,
        rating: str,
        session_id: uuid.UUID | None = None,
        turn_id: uuid.UUID | None = None,
        comment: str | None = None,
    ) -> Feedback:
        allowed = _ALLOWED.get(kind)
        if allowed is None:
            raise ValidationError(f"Unknown feedback kind: {kind}")
        if rating not in allowed:
            raise ValidationError(f"Rating '{rating}' not valid for kind '{kind}'")
        return await FeedbackRepository(self._session).create(
            user_id=user_id,
            kind=kind,
            rating=rating,
            session_id=session_id,
            turn_id=turn_id,
            comment=comment,
        )
