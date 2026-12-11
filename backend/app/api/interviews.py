"""Interview API: create a session, take turns (SSE, idempotent), end, transcript."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import suppress
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.interview.checkpointer import interview_saver
from app.agents.interview.llm import GroqInterviewLLM
from app.agents.interview.state import InterviewLLM
from app.api.deps import Principal, get_current_user
from app.api.limits import enforce_rate_limit
from app.core.errors import NotFoundError
from app.db.repositories.interview import InterviewReportRepository
from app.db.repositories.users import UserRepository
from app.db.session import get_session
from app.evals.judge import JUDGE_VERSION
from app.llm.gateway import Gateway
from app.services.interview import InterviewService
from app.services.project_questions import ProjectQuestionService
from app.workers.main import enqueue_score

router = APIRouter(prefix="/v1/interviews", tags=["interviews"])

Round = Literal["genai_system_design", "ml_fundamentals", "project_deep_dive", "behavioural"]
Persona = Literal["strict", "cto", "friendly"]


def _llm_factory() -> Any:
    gateway = Gateway()

    def make(persona: str) -> InterviewLLM:
        return GroqInterviewLLM(gateway, persona=persona)

    return make


class CreateInterviewRequest(BaseModel):
    round: Round
    persona: Persona = "strict"
    planned_minutes: int = Field(default=20, ge=5, le=60)
    mode: Literal["chat", "voice"] = "chat"
    job_post_id: UUID | None = None


class TurnRequest(BaseModel):
    text: str = Field(min_length=1, max_length=5000)


def _sse(event: str, data: dict[str, object]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@router.post("", dependencies=[Depends(enforce_rate_limit)])
async def create_interview(
    req: CreateInterviewRequest,
    user: Annotated[Principal, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    await UserRepository(session).ensure(user.id, display_name=user.display_name)
    async with interview_saver() as saver:
        service = InterviewService(
            session, _llm_factory(), saver, project_questions=ProjectQuestionService(Gateway())
        )
        interview, first_message = await service.create(
            user_id=user.id,
            round_type=req.round,
            persona=req.persona,
            planned_minutes=req.planned_minutes,
            mode=req.mode,
            job_post_id=req.job_post_id,
        )
        await session.commit()
    return {"session_id": str(interview.id), "first_message": first_message}


@router.post("/{session_id}/turns", dependencies=[Depends(enforce_rate_limit)])
async def post_turn(
    session_id: UUID,
    req: TurnRequest,
    _user: Annotated[Principal, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> StreamingResponse:
    # Resume + persist happen here (not inside the stream) so the DB session isn't
    # closed mid-stream; then we stream the already-computed reply.
    async with interview_saver() as saver:
        service = InterviewService(session, _llm_factory(), saver)
        reply, done = await service.turn(session_id, text=req.text, idempotency_key=idempotency_key)
        await session.commit()

    if done:  # interview finished on this turn -> score it in the background
        with suppress(Exception):
            await enqueue_score(session_id)

    async def stream() -> AsyncIterator[str]:
        yield _sse("token", {"text": reply})
        yield _sse("done", {"done": done})

    return StreamingResponse(stream(), media_type="text/event-stream")


@router.post("/{session_id}/end")
async def end_interview(
    session_id: UUID,
    _user: Annotated[Principal, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, str]:
    status = await InterviewService(session, _llm_factory(), None).end(session_id)
    await session.commit()
    if status == "ended":
        with suppress(Exception):
            await enqueue_score(session_id)
    return {"status": status}


@router.get("/{session_id}")
async def get_interview(
    session_id: UUID,
    _user: Annotated[Principal, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    transcript = await InterviewService(session, _llm_factory(), None).transcript(session_id)
    return {"session_id": str(session_id), "transcript": transcript}


@router.get("/{session_id}/report")
async def get_report(
    session_id: UUID,
    _user: Annotated[Principal, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    report = await InterviewReportRepository(session).get(session_id, JUDGE_VERSION)
    if report is None:
        raise NotFoundError(f"No report for interview {session_id} yet")
    return {
        "session_id": str(session_id),
        "judge_version": report.judge_version,
        "overall": report.overall,
        "weakest_dimension": report.weakest_dimension,
        "summary": report.summary,
        "questions": report.questions,
    }
