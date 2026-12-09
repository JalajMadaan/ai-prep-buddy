"""Grading service: build a blind review queue and collect human scores.

Humans grade the same interview answers the judge does, without seeing the
judge's score, so M4-T3 can measure human-vs-human and judge-vs-human agreement.
Grades export to ``evals/datasets/human_grades.jsonl`` for the stats + DSPy work.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError, ValidationError
from app.db.models.interview_session import InterviewSession
from app.db.repositories.grading import GradingRepository
from app.db.repositories.interview import InterviewReportRepository
from app.db.repositories.questions import RubricRepository
from app.interview.rubrics import ROUND_RUBRIC


class GradingService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._repo = GradingRepository(session)

    async def enqueue_session(self, session_id: uuid.UUID) -> int:
        """Create one grading item per (answered question, rubric dimension). Idempotent."""
        interview = await self._session.get(InterviewSession, session_id)
        if interview is None:
            raise NotFoundError(f"Interview {session_id} not found")

        rubric = await RubricRepository(self._session).get_by_name(
            ROUND_RUBRIC.get(interview.round, "")
        )
        dimensions = [str(d["key"]) for d in (rubric.dimensions if rubric else [])]

        answers = await self._answers_by_question(session_id)
        created = 0
        for item in interview.plan:
            qid = uuid.UUID(str(item["question_id"]))
            segment = "\n".join(answers.get(str(qid), [])).strip()
            if not segment:
                continue
            for dimension in dimensions:
                if await self._repo.item_exists(session_id, qid, dimension):
                    continue
                self._repo.add_item(
                    session_id=session_id,
                    question_id=qid,
                    question_text=str(item["text"]),
                    dimension=dimension,
                    segment=segment,
                )
                created += 1
        await self._session.flush()
        return created

    async def queue(self, grader: str, limit: int = 20) -> list[dict[str, Any]]:
        """The next items this grader hasn't scored — blind (no judge score)."""
        items = await self._repo.ungraded_for(grader, limit)
        return [
            {
                "id": str(i.id),
                "question": i.question_text,
                "dimension": i.dimension,
                "segment": i.segment,
            }
            for i in items
        ]

    async def grade(self, item_id: uuid.UUID, grader: str, score: int) -> None:
        if score < 1 or score > 5:
            raise ValidationError("Score must be between 1 and 5")
        if not grader.strip():
            raise ValidationError("Grader is required")
        if await self._repo.get_item(item_id) is None:
            raise NotFoundError(f"Grading item {item_id} not found")
        await self._repo.upsert_grade(item_id, grader.strip(), score)

    async def stats(self) -> dict[str, Any]:
        items = await self._repo.all_items()
        grades = await self._repo.grades_by_item()
        by_grader: dict[str, int] = defaultdict(int)
        for grade_list in grades.values():
            for g in grade_list:
                by_grader[g.grader] += 1
        fully_graded = sum(1 for gs in grades.values() if len({g.grader for g in gs}) >= 2)
        return {
            "items": len(items),
            "graded_items": len(grades),
            "fully_graded_items": fully_graded,  # >= 2 graders
            "grades_by_grader": dict(by_grader),
        }

    async def export(self) -> list[dict[str, Any]]:
        """Items with >=1 grade, in human_grades.jsonl shape (docs/05 §2.3)."""
        grades = await self._repo.grades_by_item()
        out: list[dict[str, Any]] = []
        for i, item in enumerate(await self._repo.all_items(), start=1):
            item_grades = grades.get(item.id, [])
            if not item_grades:
                continue
            out.append(
                {
                    "id": f"hg-{i:04d}",
                    "session_id": str(item.session_id) if item.session_id else None,
                    "question_id": str(item.question_id) if item.question_id else None,
                    "dimension": item.dimension,
                    "transcript_segment": item.segment,
                    "grades": {g.grader: g.score for g in item_grades},
                }
            )
        return out

    async def _answers_by_question(self, session_id: uuid.UUID) -> dict[str, list[str]]:
        turns = await InterviewReportRepository(self._session).turns(session_id)
        answers: dict[str, list[str]] = defaultdict(list)
        for turn in turns:
            if turn.speaker == "candidate" and turn.question_id is not None:
                answers[str(turn.question_id)].append(turn.text_masked)
        return answers
