# ADR 0002: Voice stack — managed free tiers now, open-source fallback, behind adapters

- **Status:** accepted
- **Date:** 2026-12-10
- **Milestone / ticket:** M5-T1 / M5-T2

## Context
M5 adds spoken mock interviews. The architecture already fixes two things
(docs/02): transport is **LiveKit/WebRTC** (decision #11) and the pipeline is
**cascaded STT → interview engine → TTS** (decision #10), because we need the
transcript to score the interview and want each stage measurable and swappable.
What was open: *which* STT/TTS providers, and whether it can be free. The owner
(Jalaj + friends, low volume) asked explicitly whether the whole voice path can
be free and whether there are better tools. Constraints: free tiers, no surprise
bills, small team, and the CLAUDE.md rule that every external dependency is an
adapter behind an interface.

## Options considered
1. **Managed free tiers:** LiveKit Cloud + Deepgram streaming STT + Azure Neural
   TTS. Best quality/latency, least setup. Caps: LiveKit ~1,000 agent min/mo
   (≈ 50 twenty-min mocks), Azure F0 ≈ 500k chars/mo (≈ 70 sessions), Deepgram
   $200 one-time credit (≈ 43k min, no card). Needs LiveKit + Deepgram + Azure
   accounts (Azure usually wants a card even for the $0 tier).
2. **Fully open-source / local:** self-hosted LiveKit server (Apache-2) +
   faster-whisper (STT) + Piper/Kokoro (TTS) + Silero VAD. $0 forever, no caps,
   no third-party accounts; but we run the compute and latency/quality are a bit
   lower with more setup.
3. **Speech-to-speech** (OpenAI Realtime / Gemini Live): lowest latency, but not
   free and — decisively — no separate transcript, which breaks scoring. Ruled
   out by architecture decision #10 regardless of cost.

## Decision
Keep cascaded STT→engine→TTS. Implement **managed free tiers first** (Deepgram +
Azure on LiveKit Cloud) for quality, but make the STT/TTS choice a **config
switch** (`VOICE_PROFILE=managed|local`) so the open-source profile (self-hosted
LiveKit + faster-whisper + Piper) is a swap, not a rewrite. Silero VAD and the
LiveKit turn-detector are open-source and used in both profiles. (Owner chose
"managed free tiers" on 2026-12-10.)

## Consequences
- **Easier:** fastest path to a natural-feeling demo; token endpoint (M5-T1) is
  provider-independent — self-hosted LiveKit uses the same `AccessToken` API, so
  nothing built in T1 is wasted. Swapping to OSS when caps bite is an env change.
- **Harder:** two code paths to keep working (the `local` profile is wired but
  only smoke-tested until needed); the managed profile needs three external
  accounts + keys before a live run, which the owner provisions.
- **Measure / revisit:** watch LiveKit agent-minutes and Azure TTS characters
  per month; if we approach ~50 sessions/mo, flip `VOICE_PROFILE=local` and
  self-host LiveKit. Revisit TTS quality if Piper's Indian-English voice is not
  good enough.

## Deviation from docs (why this is recorded)
docs/04 M5-T2 says the STT glossary is "generated from the topic taxonomy and the
question bank". There is **no standalone topic-taxonomy file** — the taxonomy
lives as `topic_ids` slugs on questions and skills. So `app/voice/glossary.py`
derives keyterms from the **question bank's `topic_ids`** (expanding slugs like
`ret.hybrid_fusion` → "hybrid fusion") plus a **curated seed**
(`content/voice_glossary.yaml`) of acronyms/names the slugs don't cover and that
STT mangles (QLoRA, HNSW, BM25, Qdrant, …). Same intent as the spec, adapted to
the actual data model. docs/07 already anticipated the OSS fallback ("self-host
LiveKit server; open-source TTS on CPU"), so the fallback profile is consistent
with, not a departure from, the deployment plan.
