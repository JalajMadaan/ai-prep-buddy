# ADR 0003: Voice fallback — live STT fallback, deferred open-source TTS, plus a filler

- **Status:** accepted
- **Date:** 2026-12-10
- **Milestone / ticket:** M5-T6

## Context
M5-T6 asks for resilience on the voice path: a short acknowledgement if the
engine is slow to answer ("filler"), an **STT fallback to Azure Speech**, and a
**TTS fallback to an open-source voice**. Constraints carried from ADR 0002:
free tiers, no surprise bills, every provider behind an adapter, and the
no-raw-PII rule. A practical constraint surfaced while building: the installed
`voice` dependency group has plugins for Azure, Deepgram, OpenAI and Silero
(VAD) only — **there is no open-source TTS plugin**, and `silero` here is VAD,
not TTS. Adding one (Piper, Coqui, Kokoro, …) means a new dependency plus a
model download, which the CLAUDE.md rules say I should not pull in unprompted.

## Options considered
1. **Ship STT fallback live; wire the TTS fallback structure but leave the OSS
   voice slot empty until a plugin is added.** STT = `FallbackAdapter([Deepgram,
   Azure])` (both keyed already; Azure biased with `phrase_list` = our
   glossary). TTS = `FallbackAdapter([Azure])` today, one line from adding an
   OSS voice under the `local` profile. Pros: real STT resilience now, honest
   about TTS, no new heavy dep. Cons: TTS has no cross-provider fallback yet, so
   an Azure outage still drops audio.
2. **Install an OSS TTS plugin now (e.g. Piper).** Pros: satisfies the ticket
   literally. Cons: a new dependency + model download pulled in without asking;
   extra weight in the `voice` group; more to maintain before it's needed.
3. **Use a second Azure voice as the "fallback".** Pros: trivial. Cons: not a
   real fallback (same provider/outage domain) and not open-source — misleading.

## Decision
Take **option 1**: STT fallback is live (Deepgram → Azure Speech); the TTS
`FallbackAdapter` chain is in place with Azure as the only provider for now, and
the open-source voice is a **deferred slot** added under `voice_profile=local`
when an OSS TTS plugin is installed (the same trigger ADR 0002 set for flipping
providers when a free tier depletes). Separately, a **filler** acknowledgement
is spoken when the engine takes longer than `voice_filler_threshold_seconds`
(0.7s) to produce its first sentence, decided by `app/voice/filler.py` and raced
in `llm_node`.

## Consequences
- **Easier:** Deepgram failures or free-tier exhaustion no longer kill the
  interview — STT rolls over to Azure automatically, still glossary-biased. The
  provider order is pure, testable logic (`providers.plan_providers`), so adding
  the OSS voice is a one-line, well-tested change. Perceived latency improves:
  no dead air while the Groq engine thinks.
- **Harder / open:** TTS has a single live provider, so an Azure TTS outage
  still means no audio until the OSS slot is filled. The filler adds one extra
  short TTS segment per slow turn (negligible cost, and it reduces perceived
  latency, which is the point).
- **Measure / revisit:** watch the M5-T5 latency panel (does the filler fire too
  often? tune the 0.7s threshold) and STT failure/fallback logs. Revisit the OSS
  TTS plugin when (a) the Azure free tier nears its 500k char/mo cap, or (b) we
  ship the `local` profile — whichever comes first.
