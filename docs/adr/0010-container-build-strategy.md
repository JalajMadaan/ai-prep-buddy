# ADR 0010: One multi-stage, multi-target Dockerfile for api / worker / voice

- **Status:** accepted
- **Date:** 2026-12-11
- **Milestone / ticket:** M7-T5

## Context
M7-T5 containerises the three backend processes (FastAPI API, arq worker, LiveKit
voice agent) so they can be built reproducibly, run non-root, and deployed to a
real host (Render chosen for v1; see the M7-T6 note). They share one virtual uv
project under `backend/`; the voice agent additionally lives at the repo root and
imports `app`, and needs the extra `voice` dependency group. We need slim images,
reproducible installs from `uv.lock`, and an artifact the CD pipeline (M7-T7) and
local compose can both consume.

## Options considered
1. **Three separate Dockerfiles.** Clear one-file-per-process, but three copies of
   the builder/runtime boilerplate drift apart, and the shared dependency layer is
   built three times (slow, no cache reuse across them).
2. **One multi-stage, multi-target Dockerfile.** A single `builder` resolves deps
   once; `builder-voice` adds the `voice` group; a shared `runtime-base` (slim,
   non-root) is specialised into `worker`, `voice`, and `api` targets. `--target`
   selects a process; the last stage (`api`) is the default so a host with no
   `--target` flag builds the API. DRY, one dependency resolution, one place for
   the base-image/user/env policy. Cost: the file is more intricate (stage order,
   copying the venv so interpreter paths line up).
3. **No Dockerfile — buildpacks / Nixpacks.** The host autodetects and builds. Zero
   control over base image, user, or layers; not portable across hosts; teaches
   nothing about the build. Rejected for a project whose second goal is learning.

## Decision
Take **option 2**: `infra/docker/Dockerfile`, build context = repo root, stages
`builder -> builder-voice -> runtime-base -> worker -> voice -> api`. uv is pinned
to `0.13.7` (the version that produced `uv.lock`) and copied from its official
image; deps install with `uv sync --frozen --no-dev --no-install-project` (the
project is virtual, so only dependencies are installed). Runtime is `python:3.12-
slim` + `libgomp1` (onnxruntime/fastembed), a fixed-uid non-root `appuser`, the
venv on `PATH` and `PYTHONPATH=/app`. The API binds `0.0.0.0:$PORT` (default 8000),
has a `HEALTHCHECK` on `/healthz`, and carries `alembic/` for a pre-deploy
`alembic upgrade head`. A thorough `.dockerignore` keeps `.env`, `.venv`,
`frontend/`, `content/`, docs and caches out of the context.

## Consequences
- **Easier:** one dependency resolution cached and reused by all targets; one place
  for base-image/user/security policy; the same file drives local compose, CD
  (`docker build --target worker ...`) and the host; non-root + slim shrinks the
  attack surface; `.dockerignore` makes leaking a secret into an image hard.
- **Harder / limits:** a multi-target file is harder to read than three simple ones;
  Render cannot pass `--target`, so ordering `api` last (its default build) is what
  makes Render work without a wrapper — worker/voice still need an explicit target
  from CD or compose. The `voice` target is built but **not deployed** in v1.
- **Deferred / revisit:** embedding + reranker models are **not** baked into the
  image, so the first request after a cold start downloads ~150 MB via fastembed.
  On a free host that sleeps when idle this is a real cold-start cost; the fix
  (bake models at build time, or mount a persistent model cache) is a known M7-T6
  perf follow-up. `content/` is excluded, so knowledge-base ingestion runs as a
  separate step against Qdrant, not inside these images.
