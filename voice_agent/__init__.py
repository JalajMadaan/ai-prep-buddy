"""LiveKit voice agent worker (M5).

Joins a LiveKit room per interview session and drives the conversation with the
**shared interview engine** (``app.agents.interview``) — voice is only a
different transport. The STT -> engine -> TTS pipeline is wired in M5-T2; M5-T1
provides the package scaffold and the room-join entrypoint.

Run locally (needs a LiveKit Cloud project + the ``voice`` dependency group):
    uv run --project backend --group voice python -m voice_agent dev
"""
