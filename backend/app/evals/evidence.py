"""Evidence verification for judge scores.

The judge must back every dimension score with a VERBATIM quote from the
candidate's answer. This function checks that the quote really appears in the
transcript, so a hallucinated or paraphrased "quote" is flagged and the score
can be distrusted.
"""

from __future__ import annotations

import re

from rapidfuzz import fuzz

FUZZY_THRESHOLD = 90.0
_WHITESPACE = re.compile(r"\s+")


def _normalise(text: str) -> str:
    """Lowercase, collapse whitespace, strip, and drop surrounding quote marks."""
    collapsed = _WHITESPACE.sub(" ", text).strip().lower()
    return collapsed.strip("\"'“”‘’")  # noqa: RUF001 - strip straight + curly quotes


def evidence_is_valid(quote: str, transcript: str) -> bool:
    """Return True if ``quote`` is genuinely supported by ``transcript``.

    Steps:
      1. Normalise both strings (lowercase, collapse whitespace, strip, drop
         surrounding quotation marks the model sometimes adds).
      2. An empty quote is not evidence -> False.
      3. Exact normalised substring -> True (cheap path for clean copies).
      4. Otherwise tolerate tiny formatting drift via
         ``rapidfuzz.fuzz.partial_ratio >= 90``; ``partial_ratio`` scores the
         best-matching window, so a short real quote inside a long transcript
         still passes while a fabricated sentence does not.

    Args:
        quote: the verbatim snippet the judge claims to have quoted.
        transcript: the candidate text the quote should come from.

    Returns:
        True if the quote is supported, False if it's empty or fabricated.
    """
    q = _normalise(quote)
    t = _normalise(transcript)
    if not q:
        return False
    if q in t:
        return True
    return fuzz.partial_ratio(q, t) >= FUZZY_THRESHOLD
