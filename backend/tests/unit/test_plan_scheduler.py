"""Unit tests for the deterministic plan scheduler (M6-T5)."""

from __future__ import annotations

from app.services.planner import _chunk, build_plan_items, rank_rounds_for_job


def test_chunk_front_loads_priority() -> None:
    assert _chunk(["a", "b", "c"], 2) == [["a", "b"], ["c"]]
    assert _chunk(["a", "b", "c", "d"], 2) == [["a", "b"], ["c", "d"]]
    assert _chunk([], 3) == [[], [], []]


def test_rank_rounds_by_covered_job_weight() -> None:
    required = [
        {"topic_id": "rag.chunking", "weight": 0.6},  # genai_system_design
        {"topic_id": "cml.trees_boosting", "weight": 0.4},  # ml_depth
    ]
    ranked = rank_rounds_for_job(required, max_rounds=5)
    assert ranked[0] == "genai_system_design"  # higher covered weight (0.6)
    assert "ml_depth" in ranked


def test_rank_rounds_respects_cap() -> None:
    required = [{"topic_id": "sd.reliability", "weight": 1.0}]  # in several rounds (overlap)
    ranked = rank_rounds_for_job(required, max_rounds=2)
    assert len(ranked) <= 2


def test_build_items_schedules_study_quiz_mock() -> None:
    items = build_plan_items(["a", "b", "c"], ["r1", "r2"], weeks=2)
    kinds = [it["kind"] for it in items]
    assert set(kinds) == {"study", "quiz", "mock"}
    assert kinds.count("study") == 3  # one per focus topic
    assert kinds.count("quiz") == 14  # 7 days x 2 weeks
    assert kinds.count("mock") == 2  # one per week
    # Items are ordered by day.
    days = [it["day"] for it in items]
    assert days == sorted(days)
    # Mocks cycle the rounds, week by week.
    mock_rounds = [it["round"] for it in items if it["kind"] == "mock"]
    assert mock_rounds == ["r1", "r2"]


def test_build_items_cycles_rounds_across_weeks() -> None:
    items = build_plan_items(["a", "b", "c"], ["r1", "r2"], weeks=3)
    mock_rounds = [it["round"] for it in items if it["kind"] == "mock"]
    assert mock_rounds == ["r1", "r2", "r1"]


def test_build_items_no_focus_topics_still_schedules_mocks() -> None:
    items = build_plan_items([], ["r1"], weeks=1)
    assert [it["kind"] for it in items] == ["mock"]  # no quiz/study when nothing to drill


def test_build_items_clamps_zero_weeks() -> None:
    items = build_plan_items(["a"], ["r1"], weeks=0)
    assert items  # treated as 1 week, not empty
    assert all(it["day"] <= 7 for it in items)
