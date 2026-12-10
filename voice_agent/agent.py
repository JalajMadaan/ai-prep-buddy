"""Agent entrypoint: what runs when a participant joins an interview room.

M5-T1 scaffold. The full pipeline (Silero VAD, Deepgram streaming STT with a
jargon glossary, Azure Neural TTS, the LiveKit turn-detector, barge-in) is built
in M5-T2; the reply step will call the shared interview engine and stream
sentences to TTS. Heavy ``livekit.agents`` imports stay inside the function so
this module imports without the ``voice`` dependency group installed.
"""

from __future__ import annotations

from typing import Any

from app.core.logging import get_logger

logger = get_logger("voice_agent")


async def entrypoint(ctx: Any) -> None:
    """Called by the LiveKit worker when the agent joins a room.

    ``ctx`` is a ``livekit.agents.JobContext``. For now we just connect and log;
    M5-T2 replaces the body with the VAD/STT/engine/TTS session.
    """
    await ctx.connect()
    logger.info("voice_agent_joined", room=getattr(ctx.room, "name", "?"))
    # TODO(M5-T2): build an AgentSession with Silero VAD + Deepgram STT +
    # Azure TTS + turn detector, whose reply step drives app.agents.interview.
