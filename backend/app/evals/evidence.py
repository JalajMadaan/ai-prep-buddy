"""Evidence verification for judge scores.

[YOU-WRITE] M3-T8. The judge must back every dimension score with a VERBATIM
quote from the candidate's answer. This function checks that the quote really
appears in the transcript, so a hallucinated or paraphrased "quote" is flagged
and the score can be distrusted.
"""

from __future__ import annotations


def evidence_is_valid(quote: str, transcript: str) -> bool:
    """Return True if ``quote`` is genuinely supported by ``transcript``.

    Approach (what you'll implement):
      1. Normalise both strings: lowercase, collapse runs of whitespace to a
         single space, and strip leading/trailing whitespace. (You may also
         strip surrounding quotation marks the model sometimes adds.)
      2. An empty quote is NOT valid evidence (the model found nothing to cite)
         -> return False.
      3. If the normalised quote is a substring of the normalised transcript,
         it's valid -> return True. This catches exact copies cheaply.
      4. Otherwise allow for tiny formatting drift using ``rapidfuzz``: compute
         ``rapidfuzz.fuzz.partial_ratio(normalised_quote, normalised_transcript)``
         and return True when it is >= 90. ``partial_ratio`` finds the best
         matching window, so a short quote inside a long transcript still scores
         high when it's really there.

    Why fuzzy and not exact-only: models occasionally normalise punctuation or
    spacing when "copying" a quote. A >= 90 partial ratio tolerates that while
    still rejecting a fabricated sentence that never appears in the answer.

    Args:
        quote: the verbatim snippet the judge claims to have quoted.
        transcript: the candidate text the quote should come from (one answer,
            or the whole candidate side of the transcript).

    Returns:
        True if the quote is supported, False if it's empty or fabricated.
    """
    raise NotImplementedError("[YOU-WRITE] M3-T8: implement evidence_is_valid")
