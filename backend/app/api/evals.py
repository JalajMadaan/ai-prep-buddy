"""Eval-only endpoints (``/v1/evals/*``).

Included in the app ONLY when ``EVAL_MODE=true`` (never in production). They let
promptfoo script deterministic, stateless checks over HTTP (docs/05 §6).
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.agents.interview.llm import GroqInterviewLLM
from app.evals.interviewer_step import interviewer_step
from app.llm.gateway import Gateway
from app.services.study import build_study_service

router = APIRouter(prefix="/v1/evals", tags=["evals"])


class Turn(BaseModel):
    speaker: Literal["interviewer", "candidate"]
    text: str


class InterviewerStepRequest(BaseModel):
    question: str
    required_points: list[str] = Field(default_factory=list)
    turns: list[Turn] = Field(default_factory=list)
    persona: Literal["strict", "cto", "friendly"] = "strict"


class StudyAnswerRequest(BaseModel):
    question: str
    style: Literal["concise", "interview", "deep"] = "interview"


@router.post("/interviewer-step")
async def interviewer_step_endpoint(req: InterviewerStepRequest) -> dict[str, str]:
    llm = GroqInterviewLLM(Gateway(), persona=req.persona)
    reply = await interviewer_step(
        llm=llm,
        question=req.question,
        required_points=req.required_points,
        turns=[t.model_dump() for t in req.turns],
    )
    return {"reply": reply}


@router.post("/study-answer")
async def study_answer_endpoint(req: StudyAnswerRequest) -> dict[str, Any]:
    service = build_study_service()
    answer = ""
    citations: list[dict[str, Any]] = []
    abstained = False
    async for kind, data in service.ask(req.question, style=req.style):
        if kind == "meta":
            abstained = bool(data.get("abstained"))
        elif kind == "token":
            answer += str(data.get("text", ""))
        elif kind == "citation":
            citations.append(data)
    return {"answer": answer, "citations": citations, "abstained": abstained}
