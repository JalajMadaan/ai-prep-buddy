# Runbooks & observability (M7-T8)

How to tell if AI Prep Buddy is healthy, and what to do when it isn't. Keep entries
short and action-first: **symptom → diagnose → mitigate → verify**.

## Signals we emit

| Signal | Where | Notes |
|---|---|---|
| Liveness | `GET /healthz` | process up; no backing-service deps (so a cold dep can't fail a deploy) |
| Readiness | `GET /readyz` | checks Postgres + Redis + Qdrant; `{"status","checks":{...}}` |
| Prometheus metrics | `GET /metrics` | per-route latency histograms + custom metrics (below) |
| Structured logs | stdout (structlog JSON) | `request_id`, hashed `user_id`; **never raw user text / PII** |
| Traces (optional) | OTLP export | off unless `OTEL_EXPORTER_OTLP_ENDPOINT` is set (see below) |
| LLM traces/scores | Langfuse | off unless `LANGFUSE_*` keys set (`NullMonitor` otherwise) |

### Custom metrics (`app/core/metrics.py`)

- `llm_calls_total{model,outcome}` — per-model success/failure/skip counts.
- `llm_circuit_state{model}` — circuit-breaker state gauge (0 closed / 1 open / 2 half-open).
- `study_cache_requests_total{result}` — semantic-cache hit/miss (hit-rate = cost saved).
- `voice_*_delay` / `voice_response_latency` — voice turn-latency histograms (buckets straddle 1.5 s).
- Default `http_request_duration_seconds` per route — p50/p95/p99 latency.

## Enabling trace export (free OTLP backends)

Tracing is **off by default** (no overhead, no account). To turn it on, set
`OTEL_EXPORTER_OTLP_ENDPOINT` to a free OTLP/HTTP traces endpoint — e.g. **Grafana
Cloud** (free tier) or **Azure Monitor** — and redeploy. `setup_tracing` then exports
one span per HTTP request (method, path, status). A missing package or bad endpoint
logs a warning and disables tracing — it never breaks startup. For production, pin
`opentelemetry-sdk` + `opentelemetry-exporter-otlp` explicitly (today they're present
transitively via Langfuse).

## Alert thresholds (wire these into your dashboard's alerting)

| Alert | Condition (suggested) | Runbook |
|---|---|---|
| High error rate | 5xx rate > 2% over 5 min | [incident-api-5xx](incident-api-5xx.md) |
| Latency SLO breach | study `/ask` p95 > 20 s over 10 min | [incident-api-5xx](incident-api-5xx.md) |
| LLM provider degraded | `llm_circuit_state` = open, or `llm_calls_total{outcome="failure"}` spike | [incident-llm-degraded](incident-llm-degraded.md) |
| Daily cost overrun | budget guard rejections rising (`BUDGETS_ENABLED`) | [incident-llm-degraded](incident-llm-degraded.md) |
| Datastore down | `/readyz` check false (postgres/redis/qdrant) | [incident-datastore](incident-datastore.md) |
| OOM / restarts | Render instance restarts; 502s on study | [incident-study-oom](incident-study-oom.md) |
| Judge drift (quality) | `/v1/quality/summary` mean_overall moves > threshold | review grading queue (M4-T9) |

## Incident index

- [API returning 5xx / slow](incident-api-5xx.md)
- [Study OOM / 502 on the 512 MB tier](incident-study-oom.md)
- [LLM provider degraded / budget exhausted](incident-llm-degraded.md)
- [A datastore is down (Postgres / Redis / Qdrant)](incident-datastore.md)

## Known open incident

- **Interview create 500s on Render** (all rounds, <0.5 s, before the LLM) — not
  reproducible locally against the same cloud services, so Render-environment-specific.
  Suspect: LangGraph `AsyncPostgresSaver` (psycopg) under `uvloop` vs the selector
  loop in dev/tests. See `load/README.md` for the finding; fix pending the Render
  traceback (candidate: pin `uvicorn --loop asyncio`).
