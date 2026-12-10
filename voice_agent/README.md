# voice_agent — LiveKit voice worker (M5)

Joins a LiveKit room per interview session and drives the conversation with the
**same interview engine** the chat API uses (`app.agents.interview`). Voice is
only a different transport — that reuse is the main design point to defend.

## What exists now (M5-T1)

- `POST /v1/voice/token` (backend) mints a LiveKit room-join token for *your*
  interview session (room `interview-<session_id>`).
- This package scaffold + the agent `entrypoint` (connect + log). The full
  STT → engine → TTS pipeline, barge-in and turn detection land in **M5-T2**.

## Local dev

1. Create a **LiveKit Cloud** project (free plan) and copy its URL + API
   key/secret. (The agent also needs Deepgram + Azure Speech keys from M5-T2.)
2. Put them in the repo-root `.env` (see `.env.example`, "Voice (M5)"):
   ```
   LIVEKIT_URL=wss://<project>.livekit.cloud
   LIVEKIT_API_KEY=...
   LIVEKIT_API_SECRET=...
   ```
3. Install the voice extras (added in M5-T2) and run the worker:
   ```
   uv sync --project backend --group voice
   uv run --project backend --group voice python -m voice_agent dev
   ```
   Or: `make voice`.

No LiveKit project is needed to run the backend or its tests — token minting is
local signing and is unit-tested offline.
