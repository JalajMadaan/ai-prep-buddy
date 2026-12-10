# ADR 0004: Scoring voice mocks — agent-owned, arq-mediated transcript persistence

- **Status:** accepted
- **Date:** 2026-12-10
- **Milestone / ticket:** M5 (post-T8 deferred increment)

## Context
A chat mock is scored by `score_session`, which reads the session's `plan` and
the candidate `Turn` rows (grouped by `question_id`) and judges each answer. A
voice mock (M5-T2…T8) produced none of that: the LiveKit agent drove its own
in-memory plan/transcript and never wrote `Turn` rows, so a spoken interview got
no report. We want voice mocks scored identically — without a second scorer.

Constraints: (1) the LiveKit agent is a **separate process** and, on Windows,
psycopg-async needs a SelectorEventLoop that we must not force onto the agent's
event loop; (2) the voice plan's question "keys" are YAML strings, but
`Turn.question_id` is a UUID column and scoring groups answers by it; (3) a
voice session already exists (created `mode="voice"`) before the call starts.

## Options considered
1. **Agent writes `Turn` rows to Postgres directly.** Simplest data flow, but
   puts psycopg on the LiveKit event loop — the exact Windows landmine we hit in
   M5-T5, and it couples the agent to the DB.
2. **Agent calls an internal REST endpoint that writes the turns.** Decouples
   the DB, but needs an authenticated machine-to-machine call (no real auth until
   M7) and a new endpoint whose only caller is our own worker.
3. **Agent enqueues an arq job (over Redis) at end of call; the worker writes
   the turns and scores.** Redis is already how the agent talks to the backend
   (M5-T5), it's event-loop-safe, and the arq worker already configures the
   SelectorEventLoop and owns all DB writes. One JSON payload: `{session_id,
   plan, transcript}`.

For question ids: either (a) resolve YAML keys to real DB question UUIDs in the
worker, or (b) map each key to a deterministic `uuid5` used for both the stored
plan and the turns. Scoring never looks a question up to score it (only the
skill-map update does, and it skips gracefully) so (b) suffices.

## Decision
Take **option 3** with **uuid5 keys**. The agent, at `add_shutdown_callback`,
enqueues `persist_voice_transcript` over Redis with the plan + in-memory
transcript (keyed by the session id parsed from the room name `interview-<id>`).
The arq task writes `session.plan` (keys → `uuid5`) and the `Turn` rows
(candidate turns tagged with the same `uuid5`), marks the session ended, then
calls the existing `score_session`. The browser's "leave" only disconnects, so
scoring is triggered once, by the agent, after the transcript exists.

## Consequences
- **Easier:** voice mocks now produce the same rubric report as chat, reusing the
  entire scoring/skill/monitoring path. The agent stays Redis-only (no DB, no
  event-loop change, no auth). Persistence is idempotent (turns cleared then
  rewritten) so a re-delivered job is safe.
- **Harder / known gaps:** the `uuid5`s aren't real question rows, so the
  **skill-map update is skipped for voice** (logged, graceful) — acceptable until
  we resolve keys to real questions. If the agent process dies before shutdown,
  the mock isn't scored (best-effort); a reconciliation sweep could catch
  "ended-but-unscored" voice sessions later.
- **Measure / revisit:** confirm a browser `dev`-mode run yields a report; revisit
  real-question resolution when voice should also move the skill map, and add the
  M7 auth story if persistence ever moves to a REST path.
