"""PII masking (M6-T1).

Resume and job-post text is user-supplied and often carries personal data
(email, phone, links). CLAUDE.md forbids storing raw PII in the DB, logs or
traces, so we mask it before anything is persisted or sent to an LLM.

This is a **regex-first** masker covering the high-frequency, high-certainty
patterns — email, phone, URLs — which is what the M6-T1 acceptance test requires.
Name/address detection (NER via Presidio) is a documented future upgrade behind
this same ``mask_pii`` interface (ADR 0005): heavier (a ~400 MB spaCy model) and
not needed for the acceptance criteria, so we keep the dependency out for now.

Masking is intentionally conservative about over-matching (e.g. a "2020-2024"
year range or "5 years" must survive) — see the phone pattern's length floor.
"""

from __future__ import annotations

import re

# Order matters: emails and URLs are masked before the phone pass so their
# digits aren't partially eaten by it.
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_URL = re.compile(r"\b(?:https?://|www\.)\S+", re.IGNORECASE)
# A phone number: an optional "+", then at least 10 chars of digits and the
# common separators, starting and ending on a digit. The 10-char floor keeps
# "2020-2024" (9 chars) and short counts from matching.
_PHONE = re.compile(r"\+?\d[\d\s().-]{8,}\d")


def mask_pii(text: str) -> str:
    """Replace emails, URLs and phone numbers with ``[EMAIL]``/``[URL]``/``[PHONE]``."""
    if not text:
        return text
    masked = _EMAIL.sub("[EMAIL]", text)
    masked = _URL.sub("[URL]", masked)
    masked = _PHONE.sub("[PHONE]", masked)
    return masked
