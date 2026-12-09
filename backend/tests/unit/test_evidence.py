"""Tests for ``evidence_is_valid`` (judge evidence verification)."""

from app.evals.evidence import evidence_is_valid

TRANSCRIPT = (
    "I would first estimate the QPS and storage, then choose a hybrid retriever "
    "with reranking, and add a cache with TTL-based invalidation."
)


def test_exact_quote_is_valid() -> None:
    assert evidence_is_valid("choose a hybrid retriever with reranking", TRANSCRIPT) is True


def test_quote_valid_despite_whitespace_and_case() -> None:
    assert evidence_is_valid("Hybrid   Retriever  with   Reranking", TRANSCRIPT) is True


def test_empty_quote_is_not_valid() -> None:
    assert evidence_is_valid("", TRANSCRIPT) is False


def test_fabricated_quote_is_detected() -> None:
    assert evidence_is_valid("I used a graph database and sharded by tenant", TRANSCRIPT) is False
