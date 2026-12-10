"""Interview persistence helpers used by scoring (reports + transcript reads)."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.interview_report import InterviewReport
from app.db.models.interview_session import Turn


class InterviewReportRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, session_id: uuid.UUID, judge_version: str) -> InterviewReport | None:
        result = await self._session.execute(
            select(InterviewReport).where(
                InterviewReport.session_id == session_id,
                InterviewReport.judge_version == judge_version,
            )
        )
        return result.scalars().one_or_none()

    async def upsert(
        self,
        *,
        session_id: uuid.UUID,
        judge_version: str,
        overall: float,
        weakest_dimension: str | None,
        summary: str,
        questions: list[dict[str, Any]],
    ) -> InterviewReport:
        report = await self.get(session_id, judge_version)
        if report is None:
            report = InterviewReport(session_id=session_id, judge_version=judge_version)
            self._session.add(report)
        report.overall = overall
        report.weakest_dimension = weakest_dimension
        report.summary = summary
        report.questions = questions
        await self._session.flush()
        return report

    async def aggregate_since(self, since: datetime) -> tuple[int, float | None]:
        """(#reports, mean overall) created since ``since`` — for the quality panel."""
        result = await self._session.execute(
            select(func.count(), func.avg(InterviewReport.overall)).where(
                InterviewReport.created_at >= since
            )
        )
        count, mean = result.one()
        return int(count), (float(mean) if mean is not None else None)

    async def turns(self, session_id: uuid.UUID) -> Sequence[Turn]:
        result = await self._session.execute(
            select(Turn).where(Turn.session_id == session_id).order_by(Turn.idx)
        )
        return result.scalars().all()
