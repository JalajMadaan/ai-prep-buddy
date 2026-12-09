"""Judge prompt + parsing and the pure scoring-rollup helpers."""

from typing import Any

from app.evals.judge import DimensionScore, Judge, JudgeResult
from app.prompts.registry import render_prompt
from app.services.interview_scoring import _mean, _weight_for, _weighted, score_to_outcome


def test_judge_prompt_renders() -> None:
    out = render_prompt(
        "judge",
        1,
        question="Design a RAG system",
        answer="I'd estimate QPS first.",
        dimensions=[{"key": "estimation", "weight": 0.5, "description": "sizes the load"}],
        anchors={"1": "weak", "3": "ok", "5": "great"},
        required_points=["estimation"],
    )
    assert "estimation" in out
    assert "I'd estimate QPS first." in out
    assert "great" in out  # anchor rendered


class _FakeGateway:
    def __init__(self, result: JudgeResult) -> None:
        self._result = result

    async def structured(self, messages: Any, schema: Any, *, alias: str, **kw: Any) -> Any:
        assert alias == "judge"
        return self._result


async def test_judge_score_returns_parsed_result() -> None:
    fake = JudgeResult(
        dimensions=[DimensionScore(key="estimation", score=4, rationale="r", evidence="QPS")],
        summary="solid",
    )
    judge = Judge(_FakeGateway(fake))  # type: ignore[arg-type]
    result = await judge.score(
        question="Q?",
        answer="a",
        dimensions=[{"key": "estimation", "weight": 1.0, "description": "sizes load"}],
        anchors={},
    )
    assert result.dimensions[0].score == 4
    assert result.summary == "solid"
    assert judge.version == "judge-v1"


def test_weighted_uses_dimension_weights() -> None:
    dims = [
        {"key": "a", "weight": 0.75, "score": 4},
        {"key": "b", "weight": 0.25, "score": 2},
    ]
    assert _weighted(dims) == 3.5  # 4*.75 + 2*.25


def test_weighted_falls_back_to_equal_weights() -> None:
    dims = [{"key": "a", "weight": 0.0, "score": 2}, {"key": "b", "weight": 0.0, "score": 4}]
    assert _weighted(dims) == 3.0


def test_weight_for_and_mean() -> None:
    dims = [{"key": "a", "weight": 0.3}, {"key": "b", "weight": 0.7}]
    assert _weight_for(dims, "b") == 0.7
    assert _weight_for(dims, "missing") == 0.0
    assert _mean([1.0, 2.0, 3.0]) == 2.0
    assert _mean([]) == 0.0


def test_score_to_outcome_maps_1_5_to_0_1() -> None:
    assert score_to_outcome(1.0) == 0.0
    assert score_to_outcome(3.0) == 0.5
    assert score_to_outcome(5.0) == 1.0
    assert score_to_outcome(0.0) == 0.0  # clamped
    assert score_to_outcome(6.0) == 1.0  # clamped
