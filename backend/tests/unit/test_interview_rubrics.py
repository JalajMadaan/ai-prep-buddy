"""Validate the interview rubrics YAML (4 rounds, weighted dims, anchors)."""

from app.interview.rubrics import ROUND_RUBRIC, RUBRICS_FILE
from app.quiz.bank import load_bank


def test_four_rubrics_cover_the_round_types() -> None:
    bank = load_bank(RUBRICS_FILE)
    names = {r.name for r in bank.rubrics}
    assert names == set(ROUND_RUBRIC.values())


def test_each_rubric_has_weighted_dimensions_and_anchors() -> None:
    bank = load_bank(RUBRICS_FILE)
    for rubric in bank.rubrics:
        assert rubric.dimensions, f"{rubric.name} has no dimensions"
        total = sum(d.weight for d in rubric.dimensions)
        assert abs(total - 1.0) < 0.01, f"{rubric.name} weights sum to {total}"
        assert {"1", "3", "5"} <= set(rubric.anchors.keys()), f"{rubric.name} missing anchors"
