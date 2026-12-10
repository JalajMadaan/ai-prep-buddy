"""Barge-in helpers (M5-T3).

Barge-in = the candidate interrupts the interviewer mid-sentence; the agent
stops speaking and listens. livekit-agents handles the mechanics, but two pieces
are our responsibility and are worth isolating here so they unit-test without a
live session or the ``livekit`` import (kept out so these run under ``make check``):

1. The **interruption policy** we hand the session: enabled, VAD mode, and a
   ``min_words`` / ``min_duration`` gate so a backchannel ("uh", "yeah") doesn't
   count as an interruption.
2. Reading back, after a speech finishes, **what was actually spoken** — the
   framework truncates the interviewer's committed ``ChatMessage`` to the audio
   that played, so the engine never thinks it finished a question it was cut off
   on. We surface that for the per-interruption log line the ticket requires.

Everything here is pure: dicts and duck-typed objects, no livekit types.
"""

from __future__ import annotations

from typing import Any, Protocol


def interruption_settings(
    min_words: int,
    min_duration: float,
    *,
    enabled: bool = True,
) -> dict[str, Any]:
    """Build the ``turn_handling["interruption"]`` dict for the AgentSession.

    ``mode="vad"`` (voice-activity detection) is the strategy that works without
    the smart turn-detector model (which won't register on Windows console — see
    M5-T4). ``min_words`` is counted from the STT's *interim* transcripts before
    the interruption is committed, so short backchannels don't stop the agent;
    ``min_duration`` is the floor on speech length. Returned as a plain dict
    because livekit's ``InterruptionOptions`` is a ``TypedDict`` (a dict at
    runtime) — this keeps the livekit import out of ``app/``.
    """
    return {
        "enabled": enabled,
        "mode": "vad",
        "min_words": max(0, min_words),
        "min_duration": max(0.0, min_duration),
    }


class _ChatItem(Protocol):
    role: str
    text_content: str | None


def spoken_text_from_chat_items(items: list[Any]) -> str:
    """Join the interviewer text committed by a speech handle.

    A speech handle's ``chat_items`` hold the assistant message(s) it produced.
    After an interruption the framework has already trimmed that message to the
    words whose audio actually played, so joining the assistant items here yields
    exactly "what was spoken". User items (if any slipped in) are ignored.
    """
    parts: list[str] = []
    for item in items:
        if getattr(item, "role", None) != "assistant":
            continue
        text = getattr(item, "text_content", None)
        if text:
            parts.append(text.strip())
    return " ".join(p for p in parts if p).strip()


def interruption_log_fields(handle: Any) -> dict[str, Any] | None:
    """Return structured fields to log for an interrupted speech, else ``None``.

    Call this once a ``SpeechHandle`` is done (from ``add_done_callback``). When
    ``handle.interrupted`` is true we report how many words were spoken before the
    cut and the trimmed text — evidence that history trimming worked.
    """
    if not getattr(handle, "interrupted", False):
        return None
    spoken = spoken_text_from_chat_items(list(getattr(handle, "chat_items", []) or []))
    return {"spoken_words": len(spoken.split()), "spoken_text": spoken}
