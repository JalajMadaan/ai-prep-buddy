"""Interview service: plan a session, drive the LangGraph engine turn by turn.

Each turn resumes the engine from its Postgres checkpoint, so sessions survive
restarts. Turns are idempotent by (session, Idempotency-Key): a retried turn
returns the stored reply without advancing the engine.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from langgraph.types import Command
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.interview.engine import build_interview_graph
from app.agents.interview.state import InterviewLLM, PlanItem, build_initial_state
from app.core.errors import NotFoundError
from app.db.models.interview_session import InterviewSession, Turn
from app.db.models.profile import Profile
from app.db.repositories.questions import QuestionRepository
from app.db.repositories.quiz import QuizRepository
from app.interview.planner import InterviewCandidate, plan_interview
from app.interview.rubrics import ROUND_RUBRIC
from app.services.project_questions import ProjectQuestionService

DEFAULT_ROUND_SIZE = 5
PROJECT_ROUND = "project_deep_dive"

LLMFactory = Callable[[str], InterviewLLM]


def _last_interviewer(transcript: list[dict[str, str]]) -> str:
    for entry in reversed(transcript):
        if entry["speaker"] == "interviewer":
            return entry["text"]
    return ""


class InterviewService:
    def __init__(
        self,
        session: AsyncSession,
        llm_factory: LLMFactory,
        checkpointer: Any,
        project_questions: ProjectQuestionService | None = None,
    ) -> None:
        self._session = session
        self._llm_factory = llm_factory
        self._cp = checkpointer
        # Only create() for the project round needs this; other call sites omit it.
        self._project_questions = project_questions

    def _graph(self, persona: str) -> Any:
        return build_interview_graph(self._llm_factory(persona), checkpointer=self._cp)

    @staticmethod
    def _cfg(session_id: uuid.UUID) -> dict[str, Any]:
        return {"configurable": {"thread_id": str(session_id)}}

    async def create(
        self,
        *,
        user_id: uuid.UUID,
        round_type: str,
        persona: str,
        planned_minutes: int = 20,
        mode: str = "chat",
        job_post_id: uuid.UUID | None = None,
    ) -> tuple[InterviewSession, str]:
        if mode == "voice":
            # The voice agent drives its own plan and persists the transcript +
            # plan at the end of the call (services/voice_transcript), so we skip
            # the chat engine entirely here — no plan query, no opening turn, no
            # checkpoint to collide with what the agent writes back.
            session = InterviewSession(
                user_id=user_id,
                round=round_type,
                persona=persona,
                planned_minutes=planned_minutes,
                mode="voice",
                job_post_id=job_post_id,
                status="active",
                plan=[],
            )
            self._session.add(session)
            await self._session.flush()
            return session, ""

        plan: list[PlanItem] = []
        if round_type == PROJECT_ROUND:
            # Personalise the project round from the candidate's own resume; fall
            # back to the static bank if they have no resume or generation is off.
            plan = await self._project_plan(user_id)
        if not plan:
            plan = await self._bank_plan(user_id, round_type)

        session = InterviewSession(
            user_id=user_id,
            round=round_type,
            persona=persona,
            planned_minutes=planned_minutes,
            mode=mode,
            job_post_id=job_post_id,
            status="active",
            plan=plan,
        )
        self._session.add(session)
        await self._session.flush()

        initial = build_initial_state(
            plan=plan, persona=persona, planned_minutes=planned_minutes, now_epoch=time.time()
        )
        state = await self._graph(persona).ainvoke(initial, self._cfg(session.id))
        await self._sync_turns(session.id, state["transcript"], idempotency_key=None)
        await self._session.flush()
        return session, _last_interviewer(state["transcript"])

    async def _bank_plan(self, user_id: uuid.UUID, round_type: str) -> list[PlanItem]:
        """Build a plan by selecting approved bank questions for the round."""
        approved = [
            q
            for q in await QuestionRepository(self._session).list(status="approved", limit=500)
            if q.kind == "interview" and q.round == round_type
        ]
        candidates = [
            InterviewCandidate(
                id=q.id, round=q.round or "", topic_ids=list(q.topic_ids), difficulty=q.difficulty
            )
            for q in approved
        ]
        mastery = await QuizRepository(self._session).mastery_by_topic(user_id)
        ids = plan_interview(
            candidates,
            round_type=round_type,
            mastery_by_topic=mastery,
            seen_ids=set(),
            size=DEFAULT_ROUND_SIZE,
        )
        by_id = {q.id: q for q in approved}
        rubric_name = ROUND_RUBRIC.get(round_type, "")
        return [
            PlanItem(
                question_id=str(qid),
                text=by_id[qid].text,
                required_points=list(by_id[qid].answer.get("required_points", [])),
                rubric=rubric_name,
            )
            for qid in ids
        ]

    async def _project_plan(self, user_id: uuid.UUID) -> list[PlanItem]:
        """Build a project-round plan from the candidate's resume facts (empty if none)."""
        if self._project_questions is None:
            return []
        profile = await self._session.get(Profile, user_id)
        facts = profile.resume_facts if profile else {}
        if not facts or not facts.get("projects"):
            return []
        try:
            questions = await self._project_questions.generate(facts, limit=DEFAULT_ROUND_SIZE)
        except Exception:  # generation failure -> fall back to the bank
            return []
        rubric_name = ROUND_RUBRIC.get(PROJECT_ROUND, "")
        return [
            PlanItem(
                question_id=str(uuid.uuid4()),
                text=q.text,
                required_points=list(q.required_points),
                rubric=rubric_name,
            )
            for q in questions
        ]

    async def turn(
        self, session_id: uuid.UUID, *, text: str, idempotency_key: str | None = None
    ) -> tuple[str, bool]:
        session = await self._session.get(InterviewSession, session_id)
        if session is None:
            raise NotFoundError(f"Interview {session_id} not found")

        if idempotency_key:
            existing = await self._turn_by_key(session_id, idempotency_key)
            if existing is not None:
                return await self._reply_after(session_id, existing.idx), session.status == "ended"

        state = await self._graph(session.persona).ainvoke(
            Command(resume=text), self._cfg(session_id)
        )
        await self._sync_turns(session_id, state["transcript"], idempotency_key=idempotency_key)
        done = bool(state.get("done"))
        if done and session.status == "active":
            session.status = "ended"
            session.ended_at = datetime.now(UTC)
        await self._session.flush()
        return _last_interviewer(state["transcript"]), done

    async def end(self, session_id: uuid.UUID) -> str:
        session = await self._session.get(InterviewSession, session_id)
        if session is None:
            raise NotFoundError(f"Interview {session_id} not found")
        if session.status == "active":
            session.status = "ended"
            session.ended_at = datetime.now(UTC)
            await self._session.flush()
        return session.status

    async def transcript(self, session_id: uuid.UUID) -> list[dict[str, Any]]:
        rows = await self._session.execute(
            select(Turn).where(Turn.session_id == session_id).order_by(Turn.idx)
        )
        return [{"idx": t.idx, "speaker": t.speaker, "text": t.text_masked} for t in rows.scalars()]

    # ---- internals ----

    async def _turn_count(self, session_id: uuid.UUID) -> int:
        result = await self._session.execute(
            select(func.count()).select_from(Turn).where(Turn.session_id == session_id)
        )
        return int(result.scalar_one())

    async def _turn_by_key(self, session_id: uuid.UUID, key: str) -> Turn | None:
        result = await self._session.execute(
            select(Turn).where(Turn.session_id == session_id, Turn.idempotency_key == key)
        )
        return result.scalars().one_or_none()

    async def _reply_after(self, session_id: uuid.UUID, idx: int) -> str:
        result = await self._session.execute(
            select(Turn)
            .where(Turn.session_id == session_id, Turn.idx > idx, Turn.speaker == "interviewer")
            .order_by(Turn.idx)
            .limit(1)
        )
        reply = result.scalars().first()
        return reply.text_masked if reply else ""

    async def _sync_turns(
        self,
        session_id: uuid.UUID,
        transcript: list[dict[str, str]],
        *,
        idempotency_key: str | None,
    ) -> None:
        start = await self._turn_count(session_id)
        for offset, entry in enumerate(transcript[start:]):
            idx = start + offset
            key = idempotency_key if entry["speaker"] == "candidate" else None
            qid_raw = entry.get("q") or ""
            self._session.add(
                Turn(
                    session_id=session_id,
                    idx=idx,
                    speaker=entry["speaker"],
                    text_masked=entry["text"],
                    question_id=uuid.UUID(qid_raw) if qid_raw else None,
                    idempotency_key=key,
                )
            )
        await self._session.flush()
