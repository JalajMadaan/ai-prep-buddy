# Load tests (M7-T9)

Locust load tests for the two hot read paths — study (`/v1/study/ask`) and the
chat interview turn (`/v1/interviews/{id}/turns`) — plus the capacity note.

## Run

Locust is **not** a project dependency; run it with `uvx` (ephemeral env):

```bash
# Against local dev (start it first: `make up && make dev`)
uvx --from locust locust -f load/locustfile.py --host http://localhost:8000

# Headless: 20 users, ramp 2/s, 2 min, write CSVs to load/report_*.csv
uvx --from locust locust -f load/locustfile.py --host http://localhost:8000 \
    --headless -u 20 -r 2 -t 2m --csv load/report
```

Open http://localhost:8089 for the web UI (set users + spawn rate, watch p50/p95
and RPS live). With `DEV_AUTH=true` no auth cookie is needed (shared dev user).

> **Against prod:** point `--host` at the Render URL but keep users in the single
> digits. The free instance is one 0.1-CPU / 512 MB box and every answer is an LLM
> round-trip, so a few concurrent users already saturate it — and a burst will
> wake a sleeping instance (~50 s cold start skews the first samples). Load-test
> prod only deliberately, not as a habit.

## What to read

- **RPS** (throughput) and **p50 / p95 / p99** latency per endpoint.
- The **failure %** — 429s mean the rate limiter/quota kicked in (expected under
  load with `RATE_LIMIT_ENABLED=true`); 5xx means real saturation.
- The point where p95 climbs faster than RPS = the knee; that's your per-replica
  capacity for that route.

## Capacity note (how it scales)

These routes are **LLM-bound, not CPU-bound**: a study answer or interview turn
spends almost all its wall-clock waiting on Groq, not on our box. Implications:

- **Throughput per replica ≈ (concurrency the event loop can hold) ÷ (LLM
  latency).** FastAPI is async, so one replica can hold many in-flight requests
  cheaply while they await the LLM — the real ceilings are (a) the upstream
  **Groq TPM/RPM limit** (free tier ~8k tokens/min — shared across all users, so
  this is the global throughput cap, not our CPU), (b) the **per-user/IP rate
  limit + daily budget** (M7-T2/T3, which intentionally cap a single caller), and
  (c) **memory** on the 512 MB free box (why dense embeddings are offloaded to
  Cloudflare — ADR 0012 — and the reranker is off).
- **Scaling lever:** add replicas (horizontal) — the app is stateless (session in
  a cookie, data in Neon/Redis/Qdrant), so replicas scale linearly until the Groq
  account limit becomes the bottleneck; past that, the lever is a higher LLM tier
  or a second provider in the gateway fallback chain, not more app CPU.
- **Voice (deferred):** rooms per voice worker are **CPU-bound** (STT/TTS/VAD run
  per active room), a different profile from these HTTP routes — size voice
  workers by concurrent rooms, HTTP replicas by LLM-bound request concurrency.

### Observed (prod free tier, ~4 concurrent users, 2026-12-15)

```
# route                users   p50(ms)   p95(ms)   fail%   note
# POST /v1/study/ask    4       3800      13000     0       cold first hit ~12s (Render wake)
# POST /v1/interviews   4       ~950      -         100     see finding below
```

These reflect the single 0.1-CPU/512 MB free box, not the architecture's ceiling.
Study is healthy: ~3.8 s median (one LLM round-trip), tail driven by the ~12 s
cold-start wake on the first request. Record local numbers too for a warm baseline.

### Finding: interview create 500s on prod (not load-related)

The load run surfaced that **`POST /v1/interviews` returns 500 on Render for every
round**, failing in <0.5 s (before the LLM). It is **not** reproducible locally
against the same cloud Postgres/Redis/Groq — the full create path works there — so
it is **Render-environment-specific**, and pre-existing (interview create had only
ever been verified locally, never on the deployed box). Prime suspect: the LangGraph
**`AsyncPostgresSaver` (psycopg) running under `uvloop`** on Render, whereas dev/
tests run under the selector asyncio loop; the async SQLAlchemy/asyncpg study path
is unaffected. Fix pending the Render traceback (candidate: pin `uvicorn --loop
asyncio`, matching the tested loop). Tracked as a follow-up.
