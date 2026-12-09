"""Validate content/questions/interview.yaml: rounds, rubrics, required_points."""

from app.interview.rubrics import ROUND_RUBRIC
from app.quiz.bank import load_bank
from app.quiz.importer import QUESTIONS_DIR


def test_interview_questions_are_well_formed() -> None:
    bank = load_bank(QUESTIONS_DIR / "interview.yaml")
    assert bank.questions, "no interview questions"
    valid_rubrics = set(ROUND_RUBRIC.values())
    for q in bank.questions:
        assert q.kind == "interview"
        assert q.round in ROUND_RUBRIC, f"{q.key}: unknown round {q.round}"
        assert q.rubric in valid_rubrics, f"{q.key}: unknown rubric {q.rubric}"
        points = q.answer.get("required_points")
        assert isinstance(points, list) and points, f"{q.key}: missing required_points"
