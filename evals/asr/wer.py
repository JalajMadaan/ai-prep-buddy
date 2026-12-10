"""Word Error Rate for the ASR eval (M5-T7).

WER = (substitutions + insertions + deletions) / reference_word_count — the
standard speech-recognition accuracy metric. We compute it with ``jiwer`` over a
normalisation transform (lowercase, strip punctuation, collapse whitespace) so
that "QLoRA." vs "qlora" isn't counted as an error — we care about *words*, not
casing or punctuation.

The headline for M5-T7 is the **keyterm delta**: WER when Deepgram was biased
with our jargon glossary vs when it wasn't. A positive ``improvement`` means the
glossary made recognition better on domain terms (the whole reason we bias STT).

``jiwer`` lives in the ``evals`` dependency group, so this module imports it at
top level and its tests ``importorskip`` it; it isn't part of the backend runtime.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import jiwer

# Normalise before scoring: word-level, case- and punctuation-insensitive.
_NORM = jiwer.Compose(
    [
        jiwer.ToLowerCase(),
        jiwer.RemovePunctuation(),
        jiwer.RemoveMultipleSpaces(),
        jiwer.Strip(),
        jiwer.ReduceToListOfListOfWords(),
    ]
)


def wer(reference: str, hypothesis: str) -> float:
    """WER for one reference/hypothesis pair, after normalisation."""
    out = jiwer.process_words(
        reference, hypothesis, reference_transform=_NORM, hypothesis_transform=_NORM
    )
    return float(out.wer)


def corpus_wer(references: Sequence[str], hypotheses: Sequence[str]) -> float:
    """Aggregate WER over a corpus (errors and words pooled across all pairs)."""
    refs, hyps = list(references), list(hypotheses)
    if len(refs) != len(hyps):
        raise ValueError("references and hypotheses must be the same length")
    if not refs:
        return 0.0
    out = jiwer.process_words(
        refs, hyps, reference_transform=_NORM, hypothesis_transform=_NORM
    )
    return float(out.wer)


@dataclass(frozen=True)
class KeytermComparison:
    n_with: int
    n_without: int
    wer_with_keyterms: float | None
    wer_without_keyterms: float | None
    improvement: float | None  # wer_without - wer_with; positive = keyterms helped

    def as_dict(self) -> dict[str, Any]:
        return {
            "n_with": self.n_with,
            "n_without": self.n_without,
            "wer_with_keyterms": self.wer_with_keyterms,
            "wer_without_keyterms": self.wer_without_keyterms,
            "improvement": self.improvement,
        }


def keyterm_comparison(
    references: Sequence[str],
    hyps_with_keyterms: Sequence[str | None],
    hyps_without_keyterms: Sequence[str | None],
) -> KeytermComparison:
    """Compare corpus WER with vs without keyterm biasing.

    Each list is parallel to ``references``; a ``None`` hypothesis means that
    example hasn't been transcribed in that condition yet and is skipped. We pool
    only the examples present in each condition, so a partially-transcribed
    dataset still yields a meaningful number.
    """
    with_refs = [r for r, h in zip(references, hyps_with_keyterms, strict=True) if h is not None]
    with_hyps = [h for h in hyps_with_keyterms if h is not None]
    without_refs = [
        r for r, h in zip(references, hyps_without_keyterms, strict=True) if h is not None
    ]
    without_hyps = [h for h in hyps_without_keyterms if h is not None]

    wer_with = corpus_wer(with_refs, with_hyps) if with_refs else None
    wer_without = corpus_wer(without_refs, without_hyps) if without_refs else None
    improvement = (
        wer_without - wer_with if (wer_with is not None and wer_without is not None) else None
    )
    return KeytermComparison(
        n_with=len(with_refs),
        n_without=len(without_refs),
        wer_with_keyterms=wer_with,
        wer_without_keyterms=wer_without,
        improvement=improvement,
    )
