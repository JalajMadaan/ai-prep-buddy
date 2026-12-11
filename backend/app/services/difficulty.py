"""Difficulty bands (M6-T4): map the stored 1-5 difficulty to easy/medium/hard.

Questions store a numeric difficulty (1-5); users think in bands. One tiny pure
helper so the mapping lives in exactly one place.
"""

from __future__ import annotations

from typing import Literal

Band = Literal["easy", "medium", "hard"]


def difficulty_band(difficulty: int) -> Band:
    """1-2 -> easy, 3 -> medium, 4-5 -> hard (clamped outside 1-5)."""
    if difficulty <= 2:
        return "easy"
    if difficulty == 3:
        return "medium"
    return "hard"
