"""Interview scoring service: judge the finished transcript, build a report.

Runs once after an interview ends (from the arq ``score_session`` task). Splits
the transcript per question, has the :class:`Judge` score each answer against the
round rubric, verifies every evidence quote (``evidence_is_valid``), then rolls
up an overall score, the weakest dimension, and a KB-grounded model answer. The
report is upserted idempotently by ``judge_version`` so re-scoring never
duplicates rows.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.db.models.interview_report import InterviewReport
from app.db.models.interview_session import InterviewSession
from app.db.repositories.interview import InterviewReportRepository
from app.db.repositories.questions import QuestionRepository, RubricRepository
from app.evals.evidence import evidence_is_valid
from app.evals.judge import Judge
from app.interview.rubrics import ROUND_RUBRIC
from app.services.skills import SkillsService

EvidenceValidator = Callable[[str, str], bool]
ModelAnswerFn = Callable[[str], Awaitable[str]]


def score_to_outcome(score: float) -> float:
    """Map a 1-5 rubric score to a [0,1] outcome for the skill model (1->0, 5->1)."""
    return max(0.0, min(1.0, (score - 1.0) / 4.0))


def _weight_for(dimensions: list[dict[str, Any]], key: str) -> float:
    for d in dimensions:
        if d.get("key") == key:
            return float(d.get("weight", 0.0))
    return 0.0


def _weighted(scored_dims: list[dict[str, Any]]) -> float:
    """Weighted mean of 1-5 dimension scores; equal weights if none are set."""
    total_w = sum(float(d["weight"]) for d in scored_dims)
    if total_w <= 0:
        scores = [float(d["score"]) for d in scored_dims]
        return sum(scores) / len(scores) if scores else 0.0
    return sum(float(d["score"]) * float(d["weight"]) for d in scored_dims) / total_w


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


class InterviewScoringService:
    def __init__(
        self,
        session: AsyncSession,
        judge: Judge,
        *,
        evidence_validator: EvidenceValidator = evidence_is_valid,
        model_answer_fn: ModelAnswerFn | None = None,
    ) -> None:
        self._session = session
        self._judge = judge
        self._valid = evidence_validator
        self._model_answer_fn = model_answer_fn

    async def score(self, session_id: uuid.UUID) -> InterviewReport:
        interview = await self._session.get(InterviewSession, session_id)
        if interview is None:
            raise NotFoundError(f"Interview {session_id} not found")
        already_scored = interview.status == "scored"

        rubric = await RubricRepository(self._session).get_by_name(
            ROUND_RUBRIC.get(interview.round, "")
        )
        dimensions = rubric.dimensions if rubric else []
        anchors = rubric.anchors if rubric else {}

        answers_by_q = await self._answers_by_question(session_id)

        scored_questions: list[dict[str, Any]] = []
        dim_scores: dict[str, list[float]] = defaultdict(list)
        for item in interview.plan:
            qid = str(item["question_id"])
            answer = "\n".join(answers_by_q.get(qid, [])).strip()
            if not answer:
                continue  # question never reached, or no answer given

            result = await self._judge.score(
                question=item["text"],
                answer=answer,
                dimensions=dimensions,
                anchors=anchors,
                required_points=list(item.get("required_points", [])),
            )
            scored_dims: list[dict[str, Any]] = []
            for d in result.dimensions:
                valid = bool(d.evidence) and self._valid(d.evidence, answer)
                scored_dims.append(
                    {
                        "key": d.key,
                        "weight": _weight_for(dimensions, d.key),
                        "score": d.score,
                        "rationale": d.rationale,
                        "evidence": d.evidence,
                        "evidence_valid": valid,
                    }
                )
                dim_scores[d.key].append(float(d.score))

            q_score = _weighted(scored_dims)
            model_answer = ""
            if self._model_answer_fn is not None:
                model_answer = await self._model_answer_fn(item["text"])
            scored_questions.append(
                {
                    "question_id": qid,
                    "question": item["text"],
                    "score": round(q_score, 2),
                    "summary": result.summary,
                    "model_answer": model_answer,
                    "dimensions": scored_dims,
                }
            )

        overall = round(_mean([float(q["score"]) for q in scored_questions]), 2)
        weakest = min(dim_scores, key=lambda k: _mean(dim_scores[k])) if dim_scores else None
        summary = self._summary(overall, weakest, scored_questions)

        report = await InterviewReportRepository(self._session).upsert(
            session_id=session_id,
            judge_version=self._judge.version,
            overall=overall,
            weakest_dimension=weakest,
            summary=summary,
            questions=scored_questions,
        )
        # Feed the skill map once per interview: record_outcome is not idempotent
        # (it appends a SkillEvent + bumps attempts), so a re-score must not repeat it.
        if not already_scored:
            await self._update_mastery(interview.user_id, scored_questions, session_id)
        if interview.status != "scored":
            interview.status = "scored"
            await self._session.flush()
        return report

    async def _update_mastery(
        self, user_id: uuid.UUID, scored_questions: list[dict[str, Any]], session_id: uuid.UUID
    ) -> None:
        questions = QuestionRepository(self._session)
        skills = SkillsService(self._session)
        for q in scored_questions:
            question = await questions.get(uuid.UUID(q["question_id"]))
            if question is None or not question.topic_ids:
                continue  # free-text/behavioural question with no mapped topics
            await skills.record_outcome(
                user_id=user_id,
                topic_ids=list(question.topic_ids),
                source="interview",
                outcome=score_to_outcome(float(q["score"])),
                difficulty=question.difficulty,
                evidence_ref=str(session_id),
            )

    async def _answers_by_question(self, session_id: uuid.UUID) -> dict[str, list[str]]:
        turns = await InterviewReportRepository(self._session).turns(session_id)
        answers: dict[str, list[str]] = defaultdict(list)
        for turn in turns:
            if turn.speaker == "candidate" and turn.question_id is not None:
                answers[str(turn.question_id)].append(turn.text_masked)
        return answers

    @staticmethod
    def _summary(overall: float, weakest: str | None, questions: list[dict[str, Any]]) -> str:
        head = f"Overall {overall:.1f}/5 across {len(questions)} question(s)."
        if weakest:
            head += f" Weakest dimension: {weakest}."
        return head
