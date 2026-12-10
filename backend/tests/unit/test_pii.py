"""Tests for PII masking (app/core/pii.py) — the M6-T1 acceptance fixtures."""

from __future__ import annotations

import pytest

from app.core.pii import mask_pii


@pytest.mark.parametrize(
    "raw",
    [
        "Reach me at jane.doe@example.com for details.",
        "email: JANE+resume@sub.example.co.uk",
    ],
)
def test_emails_are_masked(raw: str) -> None:
    out = mask_pii(raw)
    assert "@" not in out
    assert "[EMAIL]" in out


@pytest.mark.parametrize(
    "raw",
    [
        "Call +1 (555) 123-4567 anytime.",
        "Phone: 555-123-4567",
        "mobile 9876543210",
    ],
)
def test_phone_numbers_are_masked(raw: str) -> None:
    out = mask_pii(raw)
    assert "[PHONE]" in out
    assert "555" not in out and "9876543210" not in out


def test_urls_are_masked() -> None:
    out = mask_pii("Portfolio: https://janedoe.dev/work and www.github.com/jane")
    assert "[URL]" in out
    assert "janedoe.dev" not in out


def test_combined_contact_line() -> None:
    raw = "Jane Doe | jane@example.com | +1-555-123-4567 | https://jane.dev"
    out = mask_pii(raw)
    assert "[EMAIL]" in out and "[PHONE]" in out and "[URL]" in out
    assert "jane@example.com" not in out


def test_non_pii_survives() -> None:
    # Year ranges and small counts must not be mistaken for phone numbers.
    raw = "Worked 2020-2024, led 3 projects, cut p95 latency by 40%."
    assert mask_pii(raw) == raw


def test_empty_is_noop() -> None:
    assert mask_pii("") == ""
