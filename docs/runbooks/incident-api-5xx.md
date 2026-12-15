# Incident: API returning 5xx / slow

**Symptom:** elevated 5xx on `/metrics` (or user reports), or study `/ask` p95 far
above ~15 s.

## Diagnose
1. `GET /healthz` — is the process even up? If it flaps, suspect OOM/restarts →
   [incident-study-oom](incident-study-oom.md).
2. `GET /readyz` — which backing service is false? → [incident-datastore](incident-datastore.md).
3. Logs (Render → Logs): find the `request_id` of a failing call; look for the
   exception type. Errors are masked to the client (`INTERNAL_ERROR`) but logged in full.
4. Is it one route or all? One route → a code path (check recent deploys / that
   service). All routes → infra (DB pool exhausted, Redis, memory).
5. Check `llm_circuit_state` / `llm_calls_total` — if the LLM is the dependency that's
   slow or failing → [incident-llm-degraded](incident-llm-degraded.md).

## Mitigate
- **Bad deploy:** roll back to the previous image. CD publishes `sha-<short>` tags to
  GHCR; redeploy the last-good sha (Render: point the service at it / revert the commit).
- **Overload:** confirm the rate limiter/quotas are on (`RATE_LIMIT_ENABLED`,
  `QUOTA_ENABLED`); 429s under load are *expected* protection, not an outage.
- **DB pool exhausted:** bounce the instance; check for a connection leak (every
  request should use the request-scoped session).

## Verify
- `/readyz` all-green; a live `POST /v1/study/ask` returns a cited answer; 5xx rate back to baseline.

## Notes
- Cold starts on Render free wake in ~50 s — the first request after idle is slow by
  design, not an incident.
