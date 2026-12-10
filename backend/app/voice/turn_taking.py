"""Interview-mode turn-taking (M5-T4).

Two concerns live here:

1. **Thinking-pause detection** (``is_thinking_request``). A candidate often says
   "give me a sec" and then goes quiet to think. We detect that short, standalone
   request so the driver can acknowledge it ("take your time") instead of ending
   the turn or — worse — scoring the filler as a weak answer. Implemented.

2. **False-interruption metric** (``false_interruption_rate``). After tuning
   endpointing/interruption gates we need a *number* for how often the agent
   still takes the floor before the candidate was actually done, computed offline
   from a timeline of turn timestamps on scripted sessions.

Pure functions over strings and timestamps — no livekit import, so this is
``mypy --strict`` + unit-tested under ``make check``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

# Short requests for thinking time. Matched as substrings of a *normalised* (lower,
# collapsed-whitespace) utterance, but only when the whole utterance is short — a
# real answer like "let me think of it as a write-through cache" must not trigger.
_THINKING_PHRASES: tuple[str, ...] = (
    "give me a moment",
    "give me a sec",
    "give me a second",
    "give me a minute",
    "let me think",
    "let me gather my thoughts",
    "let me collect my thoughts",
    "hold on",
    "hang on",
    "one moment",
    "one second",
    "just a moment",
    "just a sec",
    "bear with me",
    "can i have a moment",
    "need a moment",
)

# Thinking requests are short; above this many words we assume it's a real answer.
_MAX_THINKING_WORDS = 8


def is_thinking_request(text: str) -> bool:
    """True if ``text`` is a short standalone request for thinking time.

    Guarded against false positives two ways: the utterance must be short
    (``<= _MAX_THINKING_WORDS`` words) so a trigger phrase buried in a long answer
    doesn't match, and matching is done on normalised (lowercased, whitespace-
    collapsed) text so punctuation/casing don't matter.
    """
    normalised = " ".join(text.lower().split())
    if not normalised:
        return False
    if len(normalised.split()) > _MAX_THINKING_WORDS:
        return False
    return any(phrase in normalised for phrase in _THINKING_PHRASES)


@dataclass(frozen=True)
class TurnEvent:
    """One turn on the session timeline, in seconds from session start.

    ``speaker`` is who held the floor; ``start``/``end`` are when their speech
    began and ended. Turns are expected in chronological order by ``start``.
    """

    speaker: Literal["agent", "candidate"]
    start: float
    end: float


def false_interruption_rate(
    turns: Sequence[TurnEvent],
    *,
    pause_threshold: float = 1.5,
) -> float:
    """Fraction of the agent's responses that cut the candidate off prematurely.

    Definition. Walk the chronological ``turns``. An **agent response** is any
    agent turn whose immediately-preceding turn is a candidate turn (the agent
    taking the floor after the candidate). An agent response is a **false
    interruption** when BOTH:

      1. the silent gap before it is too short to be a real end-of-turn, i.e.
         ``agent.start - prev_candidate.end < pause_threshold`` (an overlap is a
         gap <= 0 and so always qualifies); AND
      2. the candidate **resumes** right after — the turn immediately following
         this agent turn is itself a candidate turn (evidence they weren't done).

    Returns ``false_interruptions / agent_responses``; ``0.0`` when there are no
    agent responses (nothing to divide by).

    ``pause_threshold`` defaults to 1.5 s to match ``voice_endpointing_min_delay``:
    a legitimate end-of-turn needs at least that much silence, so a shorter gap
    that still drew a response is the signal the agent jumped in early.

    Args:
        turns: the session timeline, in chronological order.
        pause_threshold: minimum silent gap (s) that counts as a real end-of-turn.

    Returns:
        The false-interruption rate in ``[0.0, 1.0]``.
    """
    agent_responses = 0
    false_interruptions = 0
    for i, turn in enumerate(turns):
        if turn.speaker != "agent":
            continue
        prev = turns[i - 1] if i > 0 else None
        if prev is None or prev.speaker != "candidate":
            continue  # not a response to the candidate — ignore
        agent_responses += 1
        gap = turn.start - prev.end
        resumed = i + 1 < len(turns) and turns[i + 1].speaker == "candidate"
        if gap < pause_threshold and resumed:
            false_interruptions += 1
    if agent_responses == 0:
        return 0.0
    return false_interruptions / agent_responses
