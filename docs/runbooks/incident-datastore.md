# Incident: a datastore is down (Postgres / Redis / Qdrant)

**Symptom:** `GET /readyz` returns a `false` check; features depending on that store fail.

## Postgres (Neon)
- **Diagnose:** `/readyz` postgres:false; logs show connect/pool errors. Neon pooler
  (`-pooler` host) uses PgBouncer transaction mode — asyncpg needs TLS via connect_args
  and prepared-statement caching disabled (handled in `app/db/url.py`).
- **Mitigate:** check Neon status/branch is awake (free tier auto-suspends when idle —
  first query wakes it, ~1 s). Verify `DATABASE_URL` has no stray whitespace. If pooler
  flakes, the direct (non-pooled) endpoint is a fallback for low connection counts.
- **Verify:** `/readyz` postgres:true; a write path (e.g. create conversation) succeeds.

## Redis (Upstash)
- **Diagnose:** `/readyz` redis:false. Redis backs rate limits, quotas, budgets, and the
  study cache. These are **gated** (`*_ENABLED`) and the study cache is injected — the app
  runs without Redis, just without those protections/cache.
- **Mitigate:** check Upstash dashboard (monthly command budget — `ARQ_POLL_DELAY_SECONDS`
  is tuned to conserve it); verify `REDIS_URL` (rediss:// TLS). Temporarily disable the
  Redis-backed flags if Upstash is hard-down and you must stay up.
- **Verify:** `/readyz` redis:true; a rate-limited route returns normal 200s.

## Qdrant (Qdrant Cloud, Seoul)
- **Diagnose:** `/readyz` qdrant:false. A **stray space in `QDRANT_URL`** has caused this
  before. `_check_qdrant` must send the `api-key` header (403 without auth = reachable).
- **Mitigate:** fix `QDRANT_URL`/`QDRANT_API_KEY` env (no whitespace); confirm the cluster
  is running. Study abstains/falls back if retrieval is empty, so this degrades Study, it
  doesn't crash it (the fallback router → web/model tiers still answer).
- **Verify:** `curl $QDRANT_URL/collections` with the api-key returns 200; `/readyz`
  qdrant:true; a study query cites KB sources again.

## Notes
- Qdrant holds only the shared knowledge base (no user data). Postgres holds all user
  data; Redis is ephemeral (caches/counters) and safe to lose.
