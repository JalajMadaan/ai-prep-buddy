# ADR 0011: Deploy v1 on Render via Blueprint, with external free-tier data services

- **Status:** accepted
- **Date:** 2026-12-11
- **Milestone / ticket:** M7-T6

## Context
M7-T6 is the first real deployment. docs/04 wrote this as Terraform + Azure
Container Apps, but the owner's hard constraint is "free, ideally no credit card."
Azure requires a card and *meters* usage (real billing risk). We need a public
backend (FastAPI + arq worker), managed Postgres/Redis/vectors, and a frontend,
all on free tiers, deployed reproducibly.

## Options considered
1. **Terraform + Azure Container Apps (as speced).** Best IaC/system-design
   learning, scale-to-zero. But needs a credit card and metered billing can bite;
   rejected for v1 (kept as a `validate`-only learning artifact — writing it needs
   no account).
2. **Render via a `render.yaml` Blueprint + external free data services.** Card-free
   backend host; Blueprint is infra-as-code (committed, reproducible); data on
   Neon (Postgres), Upstash (Redis), Qdrant Cloud (vectors). Trade-offs: free
   instances sleep when idle (~50s cold start), free tier has no separate worker
   process, and only 512 MB RAM.
3. **Fly.io / a hand-clicked Render service.** Fly needs a card even for the free
   allowance; hand-clicking isn't reproducible or reviewable.

## Decision
Take **option 2**. A repo-root `render.yaml` provisions one Docker web service from
`infra/docker/Dockerfile` (the `api` target). Specifics:
- **Secrets never in git:** connection strings/keys are `sync: false` env vars set
  in the Render dashboard; `JWT_SECRET` uses `generateValue: true`. A git-ignored
  `.env.prod` is the owner's paste-in cheat-sheet.
- **Managed-Postgres URL normalization** (`app/db/url.py`, used by the engine *and*
  Alembic): rewrite `postgresql://` -> `postgresql+asyncpg://`, strip libpq-only
  params (`sslmode`, `channel_binding`), require TLS via `connect_args={"ssl": True}`,
  and disable prepared-statement caching (`statement_cache_size=0` +
  `prepared_statement_cache_size=0`) so Neon's PgBouncer *pooler* works with asyncpg.
  Local URLs are left untouched.
- **Migrations** run in the start command (`alembic upgrade head && uvicorn ...`),
  idempotent, so no reliance on a paid pre-deploy hook.
- **Health check = `/healthz`** (liveness only), so a cold/unauthenticated backing
  service can't fail the deploy; `/readyz` now also sends the Qdrant api-key.
- **Worker:** deferred from the first deploy (API-only) to fit 512 MB; it runs
  in the same container as a documented fast-follow (one combined start command).
  `arq_poll_delay_seconds` (raised to 2 in prod) keeps idle polling inside
  Upstash's monthly command budget.
- Region **Singapore** (co-located with Neon + Upstash; Qdrant free only offers
  Seoul in APAC, which is fine — it's hit ~once per study query vs a multi-second LLM call).

## Consequences
- **Easier:** card-free, reproducible (Blueprint in git), secrets stay out of the
  repo, and the same Dockerfile serves local/CD/host. The URL normalizer means the
  owner pastes Neon's string verbatim.
- **Harder / limits:** free instances cold-start after idle; **512 MB is tight** for
  a RAG app with ONNX embedding + reranker models, so the worker is a fast-follow
  and `RERANK_ENABLED=false` is the first lever if we OOM. `qdrant-client` stays
  1.12 against a 1.20 cloud server (a cosmetic version-skew warning; our REST ops
  are stable) — the pin is widened to `<1.21` so we can upgrade if a real
  incompatibility appears.
- **Revisit:** if traffic or memory outgrows the free tier, move the worker to its
  own service and/or bump the instance; the Azure Terraform remains a documented
  alternative.
