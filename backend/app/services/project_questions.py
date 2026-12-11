"""Project deep-dive question generation (M6-T6).

Generates interview questions grounded in the candidate's own projects (from the
masked ``resume_facts`` extracted in M6-T1), for the ``project_deep_dive`` round.
The interview planner uses these instead of the static bank when the user has a
resume, so the round interrogates work they actually did.

Projects are already masked at rest; we mask + fence again defensively (reuse
M6-T1/T2) so the text is handled as data, not instructions. Output is a validated
list of questions with ``required_points`` that drive scoring.
"""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel

from app.core.injection import wrap_untrusted
from app.core.logging import get_logger
from app.core.pii import mask_pii
from app.llm.gateway import Gateway
from app.prompts.registry import render_prompt

logger = get_logger("services.project_questions")

_MAX_CHARS = 4000  # bound the serialized projects fed to the model


class ProjectQuestion(BaseModel):
    text: str = ""
    required_points: list[str] = []


class ProjectQuestionSet(BaseModel):
    questions: list[ProjectQuestion] = []


class ProjectQuestionService:
    def __init__(self, gateway: Gateway) -> None:
        self._gateway = gateway

    async def generate(
        self, resume_facts: dict[str, Any], *, limit: int = 5
    ) -> list[ProjectQuestion]:
        """Generate up to ``limit`` project deep-dive questions from resume facts."""
        projects = resume_facts.get("projects") or []
        if not projects:
            return []
        payload = json.dumps(projects)[:_MAX_CHARS]
        masked = mask_pii(payload)
        prompt = render_prompt("project_questions", 1, projects=wrap_untrusted(masked), limit=limit)
        result = await self._gateway.structured(
            [{"role": "user", "content": prompt}], ProjectQuestionSet, alias="generator"
        )
        questions = [q for q in result.questions if q.text.strip()][:limit]
        logger.info("project_questions_generated", projects=len(projects), questions=len(questions))
        return questions
