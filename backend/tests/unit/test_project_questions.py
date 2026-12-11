"""Unit tests for project deep-dive question generation + planner wiring (M6-T6)."""

from __future__ import annotations

import uuid
from typing import Any

from app.db.models.profile import Profile
from app.services.interview import InterviewService
from app.services.project_questions import (
    ProjectQuestion,
    ProjectQuestionService,
    ProjectQuestionSet,
)


class _FakeGateway:
    def __init__(self, qset: ProjectQuestionSet) -> None:
        self._qset = qset
        self.seen: Any = None

    async def structured(self, messages: Any, schema: Any, *, alias: str) -> Any:
        self.seen = messages
        return self._qset


async def test_generate_masks_and_fences_projects() -> None:
    qset = ProjectQuestionSet(
        questions=[ProjectQuestion(text="Why Qdrant?", required_points=["x"])]
    )
    gw = _FakeGateway(qset)
    svc = ProjectQuestionService(gw)  # type: ignore[arg-type]

    facts = {"projects": [{"name": "Search", "decisions": "emailed jane@acme.com for specs"}]}
    out = await svc.generate(facts)

    assert [q.text for q in out] == ["Why Qdrant?"]
    prompt = gw.seen[0]["content"]
    assert "jane@acme.com" not in prompt and "[EMAIL]" in prompt  # masked
    assert "<<DOCUMENT " in prompt and "<<END DOCUMENT " in prompt  # fenced


async def test_generate_empty_without_projects() -> None:
    gw = _FakeGateway(ProjectQuestionSet())
    svc = ProjectQuestionService(gw)  # type: ignore[arg-type]
    assert await svc.generate({"projects": []}) == []
    assert await svc.generate({}) == []
    assert gw.seen is None  # no LLM call when there's nothing to ask about


async def test_generate_drops_blank_and_caps_limit() -> None:
    qset = ProjectQuestionSet(
        questions=[ProjectQuestion(text="A"), ProjectQuestion(text="  "), ProjectQuestion(text="B")]
    )
    svc = ProjectQuestionService(_FakeGateway(qset))  # type: ignore[arg-type]
    out = await svc.generate({"projects": [{"name": "X"}]}, limit=1)
    assert [q.text for q in out] == ["A"]  # blank dropped, capped at 1


class _FakeSession:
    def __init__(self, profile: Profile | None) -> None:
        self._profile = profile

    async def get(self, model: Any, pk: Any) -> Any:
        return self._profile


class _FakeGen:
    def __init__(self, questions: list[ProjectQuestion]) -> None:
        self._questions = questions

    async def generate(self, facts: dict[str, Any], *, limit: int) -> list[ProjectQuestion]:
        return self._questions


def _service(session: Any, gen: Any) -> InterviewService:
    return InterviewService(session, lambda _p: None, None, project_questions=gen)  # type: ignore[arg-type]


async def test_project_plan_uses_generated_questions() -> None:
    profile = Profile(
        user_id=uuid.uuid4(), resume_blob_key="k", resume_facts={"projects": [{"name": "X"}]}
    )
    gen = _FakeGen([ProjectQuestion(text="Why that index?", required_points=["recall", "latency"])])
    svc = _service(_FakeSession(profile), gen)

    plan = await svc._project_plan(uuid.uuid4())

    assert len(plan) == 1
    assert plan[0]["text"] == "Why that index?"
    assert plan[0]["rubric"] == "interview_project_deep_dive"
    assert plan[0]["required_points"] == ["recall", "latency"]
    uuid.UUID(plan[0]["question_id"])  # a valid uuid string


async def test_project_plan_empty_without_resume_or_generator() -> None:
    gen = _FakeGen([ProjectQuestion(text="Q")])
    # No profile -> empty.
    assert await _service(_FakeSession(None), gen)._project_plan(uuid.uuid4()) == []
    # Profile without projects -> empty.
    empty = Profile(user_id=uuid.uuid4(), resume_facts={})
    assert await _service(_FakeSession(empty), gen)._project_plan(uuid.uuid4()) == []
    # No generator injected -> empty (falls back to the bank in create()).
    assert await _service(_FakeSession(empty), None)._project_plan(uuid.uuid4()) == []
