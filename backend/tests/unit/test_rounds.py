"""Unit tests for the round taxonomy loader + glob expansion (M6-T4)."""

from __future__ import annotations

from app.services.rounds import load_roles, load_rounds, round_topics, rounds_for_role
from app.services.taxonomy import canonical_ids


def test_rounds_expand_globs_against_taxonomy() -> None:
    rounds = load_rounds()
    assert "ml_depth" in rounds
    ml = rounds["ml_depth"]
    # cml.* expanded to concrete ids; all are valid taxonomy ids.
    assert "cml.trees_boosting" in ml.topics
    assert "dl.cnns" in ml.topics
    assert all(t in canonical_ids() for t in ml.topics)
    assert len(ml.topics) == len(set(ml.topics))  # deduped


def test_ml_system_design_overlaps_system_design() -> None:
    # The overlap the owner called out: ML system design tests both ml.* and sd.*.
    topics = set(round_topics("ml_system_design"))
    assert any(t.startswith("ml.") for t in topics)
    assert any(t.startswith("sd.") for t in topics)


def test_exact_id_entry_is_kept() -> None:
    topics = round_topics("ml_system_design")
    assert "ops.monitoring" in topics  # exact id, not a glob


def test_unknown_round_is_empty() -> None:
    assert round_topics("does_not_exist") == ()


def test_roles_map_to_rounds() -> None:
    roles = load_roles()
    assert "ml_engineer" in roles
    assert "ml_system_design" in rounds_for_role("ml_engineer")
    assert rounds_for_role("nope") == ()


def test_every_role_round_is_defined() -> None:
    rounds = load_rounds()
    for role in load_roles().values():
        for rid in role.rounds:
            assert rid in rounds, f"role {role.id} references unknown round {rid}"
