# voice_agent — LiveKit voice worker (M5)

Joins a LiveKit room per interview session and drives the conversation with the
**same interview engine** the chat API uses (`app.agents.interview`). Voice is
only a different transport — that reuse is the main design point to defend.

## What exists now (M5-T1 + M5-T2)

- `POST /v1/voice/token` (backend) mints a LiveKit room-join token for *your*
  interview session (room `interview-<session_id>`).
- The live pipeline (`agent.py`): **Silero VAD + Deepgram STT (jargon keyterms)
  + Azure Neural TTS + LiveKit turn detection**, with the reply step driven by
  the **shared interview engine** (`VoiceInterviewDriver`), not a raw LLM.
- Still to come: barge-in tuning (T3), turn-taking + false-interruption metric
  (T4), latency instrumentation (T5), filler/fallback (T6), ASR eval (T7),
  browser voice page (T8). Transcript persistence to `InterviewSession`/`Turn`
  rows (so a voice mock is scored like chat) is the next increment.

## Setup

1. Create the free-tier accounts and put the keys in the repo-root `.env`
   (slots in `.env.example`, "Voice (M5)"):
   ```
   LIVEKIT_URL=wss://<project>.livekit.cloud
   LIVEKIT_API_KEY=...
   LIVEKIT_API_SECRET=...
   DEEPGRAM_API_KEY=...
   AZURE_SPEECH_KEY=...
   AZURE_SPEECH_REGION=centralindia
   AZURE_TTS_VOICE=en-IN-NeerjaNeural
   ```
2. Install the voice group (once): `uv sync --project backend --group voice`.
3. Download model files for VAD + turn detection (once):
   ```
   uv run --project backend --group voice python -m voice_agent download-files
   ```

## Run it

- **Talk to it in your terminal** (no browser, no LiveKit room needed) — easiest
  way to try a voice mock on your own mic/speakers:
  ```
  uv run --project backend --group voice python -m voice_agent console
  ```
- **Connect to LiveKit Cloud** (waits for a participant to join a room; pairs
  with the browser page in M5-T8):
  ```
  uv run --project backend --group voice python -m voice_agent dev   # or: make voice
  ```

The backend and its tests need **no** voice keys — token minting and the engine
driver/glossary/sentence logic are unit-tested offline.
