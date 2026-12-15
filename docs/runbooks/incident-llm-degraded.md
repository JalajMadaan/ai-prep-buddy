# Incident: LLM provider degraded / budget exhausted

**Symptom:** study/interview answers fail or hang; `llm_calls_total{outcome="failure"}`
climbing; `llm_circuit_state{model=...}` = open; or sudden 4xx/refusals from rejected
budget checks.

## Diagnose
1. `llm_circuit_state` — if a model's breaker is **open**, the gateway is already
   skipping it and failing over to the next in its fallback chain (by design). Sustained
   open = that provider is down.
2. `llm_calls_total{outcome}` — `failure` spike = provider errors/timeouts; `skip` =
   breaker open; healthy = `success`.
3. Groq free tier is ~8k tokens/min (TPM) shared across all users — under load you may
   see 429s surface as failures. That's the global throughput cap, not a bug.
4. Budget rejections (`BUDGETS_ENABLED=true`): a user/global daily cost or token cap was
   hit — intended protection. Check the `BudgetGuard` keys in Redis.

## Mitigate
- **Provider outage:** ensure a fallback model is configured for the affected alias
  (`LLM_*_FALLBACKS`); the breaker + fallback chain should route around it automatically.
- **TPM saturation:** reduce load (the rate limiter should already be capping per user),
  or raise the Groq tier / add a second provider to the fallback chain.
- **Budget hit:** if legitimate, raise `quota_tokens_per_user_day` / budget caps; if
  abuse, leave it — it's doing its job.

## Verify
- Breaker returns to closed (`llm_circuit_state` = 0); `success` outcomes resume; a live
  study/interview answer completes.

## Notes
- Breaker is per-process (each replica tracks its own view); threshold 5 so a single
  fallback never trips it. See ADR for the gateway hardening design.
