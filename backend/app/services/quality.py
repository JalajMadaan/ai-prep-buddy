"""Quality service (M4-T9): sample sessions into review + the dashboard panel.

Two online-monitoring jobs:

- ``sample_into_review`` — after an interview is scored, deterministically send
  ~``review_sample_rate`` of sessions to the blind human review queue (reusing
  the M4-T2 grading machinery), so the judge is continuously re-checked against
  humans on live traffic. Deterministic per session (see ``core.sampling``) so a
  re-score doesn't enqueue the same session twice.
- ``summary`` — the numbers behind the dashboard quality panel: fairness rate,
  follow-up bad rate, mean judge score, review-queue depth, over a time window.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.sampling import should_sample
from app.db.repositories.feedback import FeedbackRepository
from app.db.repositories.interview import InterviewReportRepository
from app.services.grading import GradingService

# Follow-up ratings counted as "bad" (thumbs down, or 1-2 on the 1-5 scale).
_FOLLOWUP_BAD = {"down", "1", "2"}


def _rate(good: int, total: int) -> float | None:
    return round(good / total, 3) if total else None


class QualityService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def sample_into_review(self, session_id: uuid.UUID, *, rate: float | None = None) -> int:
        """If this session is in the sample, enqueue it for human grading. Idempotent."""
        rate = get_settings().review_sample_rate if rate is None else rate
        if not should_sample(str(session_id), rate):
            return 0
        created = await GradingService(self._session).enqueue_session(session_id)
        await self._session.flush()
        return created

    async def summary(self, *, days: int | None = None) -> dict[str, Any]:
        """Online quality signals over the last ``days`` (default: config window)."""
        days = get_settings().quality_window_days if days is None else days
        since = datetime.now(UTC) - timedelta(days=days)

        fb = await FeedbackRepository(self._session).counts_since(since)
        fair = fb.get(("fairness", "fair"), 0)
        unfair = fb.get(("fairness", "unfair"), 0)
        followup_total = sum(c for (kind, _r), c in fb.items() if kind == "followup")
        followup_bad = sum(
            c for (kind, rating), c in fb.items() if kind == "followup" and rating in _FOLLOWUP_BAD
        )

        report_count, mean_overall = await InterviewReportRepository(self._session).aggregate_since(
            since
        )

        grading = await GradingService(self._session).stats()
        review_backlog = grading["items"] - grading["graded_items"]

        return {
            "window_days": days,
            "feedback": {
                "fairness_total": fair + unfair,
                "fair_rate": _rate(fair, fair + unfair),
                "followup_total": followup_total,
                "followup_bad_rate": _rate(followup_bad, followup_total),
            },
            "judge": {
                "reports": report_count,
                "mean_overall": round(mean_overall, 2) if mean_overall is not None else None,
            },
            "review_queue": {
                "items": grading["items"],
                "graded_items": grading["graded_items"],
                "backlog": review_backlog,
                "sample_rate": get_settings().review_sample_rate,
            },
        }
