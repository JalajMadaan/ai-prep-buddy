"""Tests for the interview session planner rules."""

import uuid

from app.interview.planner import InterviewCandidate, plan_interview


def _c(
    round_type: str = "genai_system_design", topics: list[str] | None = None
) -> InterviewCandidate:
    return InterviewCandidate(
        id=uuid.uuid4(), round=round_type, topic_ids=topics or ["t"], difficulty=3
    )


def test_only_requested_round() -> None:
    keep = _c("ml_fundamentals", ["a"])
    drop = _c("behavioural", ["b"])
    ids = plan_interview(
        [keep, drop], round_type="ml_fundamentals", mastery_by_topic={}, seen_ids=set(), size=5
    )
    assert keep.id in ids
    assert drop.id not in ids


def test_excludes_seen() -> None:
    a, b = _c(topics=["a"]), _c(topics=["b"])
    ids = plan_interview(
        [a, b],
        round_type="genai_system_design",
        mastery_by_topic={},
        seen_ids={a.id},
        size=5,
    )
    assert a.id not in ids
    assert b.id in ids


def test_weak_topics_prioritised() -> None:
    weak = _c(topics=["weak"])
    strong = _c(topics=["strong"])
    ids = plan_interview(
        [strong, weak],
        round_type="genai_system_design",
        mastery_by_topic={"weak": 0.1, "strong": 0.9},
        seen_ids=set(),
        size=1,
    )
    assert ids == [weak.id]


def test_job_post_topics_prioritised() -> None:
    jobq = _c(topics=["sd.caching"])
    other = _c(topics=["other"])
    ids = plan_interview(
        [other, jobq],
        round_type="genai_system_design",
        mastery_by_topic={"sd.caching": 0.9, "other": 0.1},  # job topic even though "strong"
        seen_ids=set(),
        job_post_topics={"sd.caching"},
        size=1,
    )
    assert ids == [jobq.id]


def test_size_respected_and_deterministic() -> None:
    pool = [_c(topics=[f"t{i}"]) for i in range(12)]
    a = plan_interview(
        pool, round_type="genai_system_design", mastery_by_topic={}, seen_ids=set(), size=5, seed=7
    )
    b = plan_interview(
        pool, round_type="genai_system_design", mastery_by_topic={}, seen_ids=set(), size=5, seed=7
    )
    assert len(a) == 5
    assert a == b
