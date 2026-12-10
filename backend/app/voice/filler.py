"""Filler acknowledgements (M5-T6): cover dead air while the engine thinks.

If the interview engine takes longer than a threshold to produce its first
sentence, silence feels like the line dropped. We speak a short, content-free
acknowledgement ("Let me think about that for a second.") to bridge the gap,
then the real answer follows. The agent runs the engine as a task and races it
against a timer; this module holds the pure decisions so they unit-test without
asyncio or livekit.

``pick_filler`` rotates through the phrases by turn index so the interviewer
doesn't say the same thing every time.
"""

from __future__ import annotations

_FILLERS: tuple[str, ...] = (
    "Let me think about that for a second.",
    "Good question.",
    "Okay, let me consider that.",
    "Right, give me a moment.",
    "Mm, let me think.",
)

_DEFAULT_THRESHOLD = 0.7


def should_fill(elapsed_seconds: float, *, threshold: float = _DEFAULT_THRESHOLD) -> bool:
    """True once the engine has been silent for ``threshold`` seconds."""
    return elapsed_seconds >= threshold


def pick_filler(turn_index: int) -> str:
    """A short acknowledgement, rotated by ``turn_index`` to avoid repetition."""
    return _FILLERS[turn_index % len(_FILLERS)]
