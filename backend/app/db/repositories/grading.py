"""Grading repository: grading items + per-grader human scores."""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.grading import GradingItem, HumanGrade


class GradingRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def item_exists(
        self, session_id: uuid.UUID, question_id: uuid.UUID | None, dimension: str
    ) -> bool:
        result = await self._session.execute(
            select(GradingItem.id).where(
                GradingItem.session_id == session_id,
                GradingItem.question_id == question_id,
                GradingItem.dimension == dimension,
            )
        )
        return result.first() is not None

    def add_item(
        self,
        *,
        session_id: uuid.UUID,
        question_id: uuid.UUID | None,
        question_text: str,
        dimension: str,
        segment: str,
    ) -> GradingItem:
        item = GradingItem(
            session_id=session_id,
            question_id=question_id,
            question_text=question_text,
            dimension=dimension,
            segment=segment,
        )
        self._session.add(item)
        return item

    async def get_item(self, item_id: uuid.UUID) -> GradingItem | None:
        return await self._session.get(GradingItem, item_id)

    async def ungraded_for(self, grader: str, limit: int) -> Sequence[GradingItem]:
        """Items this grader has not yet scored (blind: no judge score involved)."""
        graded = select(HumanGrade.item_id).where(HumanGrade.grader == grader)
        result = await self._session.execute(
            select(GradingItem)
            .where(GradingItem.id.notin_(graded))
            .order_by(GradingItem.id)
            .limit(limit)
        )
        return result.scalars().all()

    async def upsert_grade(self, item_id: uuid.UUID, grader: str, score: int) -> HumanGrade:
        result = await self._session.execute(
            select(HumanGrade).where(HumanGrade.item_id == item_id, HumanGrade.grader == grader)
        )
        grade = result.scalars().one_or_none()
        if grade is None:
            grade = HumanGrade(item_id=item_id, grader=grader, score=score)
            self._session.add(grade)
        else:
            grade.score = score
        await self._session.flush()
        return grade

    async def all_items(self) -> Sequence[GradingItem]:
        result = await self._session.execute(select(GradingItem).order_by(GradingItem.id))
        return result.scalars().all()

    async def grades_by_item(self) -> dict[uuid.UUID, list[HumanGrade]]:
        result = await self._session.execute(select(HumanGrade))
        grouped: dict[uuid.UUID, list[HumanGrade]] = defaultdict(list)
        for grade in result.scalars().all():
            grouped[grade.item_id].append(grade)
        return grouped
