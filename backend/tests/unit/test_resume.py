"""Unit tests for the resume service (masking + status), with a fake gateway."""

from __future__ import annotations

import uuid
from typing import Any

from app.db.models.profile import Profile
from app.services.resume import Project, ResumeFacts, ResumeService, profile_status


class _FakeGateway:
    """Captures the messages it was given; returns a canned ResumeFacts."""

    def __init__(self, facts: ResumeFacts) -> None:
        self._facts = facts
        self.seen: Any = None

    async def structured(self, messages: Any, schema: Any, *, alias: str) -> ResumeFacts:
        self.seen = messages
        return self._facts


async def test_facts_from_text_masks_before_the_llm_sees_it() -> None:
    facts = ResumeFacts(skills=["RAG"], projects=[Project(name="X")])
    gw = _FakeGateway(facts)
    svc = ResumeService(session=None, gateway=gw)  # type: ignore[arg-type]

    out = await svc.facts_from_text("Jane | jane@example.com | +1-555-123-4567 | built a RAG stack")

    assert out == facts
    prompt = gw.seen[0]["content"]
    assert "jane@example.com" not in prompt and "555" not in prompt
    assert "[EMAIL]" in prompt and "[PHONE]" in prompt


def test_profile_status_derivation() -> None:
    assert profile_status(None) == "empty"
    assert profile_status(Profile(user_id=uuid.uuid4(), resume_blob_key=None, resume_facts={})) == (
        "empty"
    )
    assert (
        profile_status(Profile(user_id=uuid.uuid4(), resume_blob_key="k", resume_facts={}))
        == "processing"
    )
    assert (
        profile_status(
            Profile(user_id=uuid.uuid4(), resume_blob_key="k", resume_facts={"skills": ["x"]})
        )
        == "ready"
    )
