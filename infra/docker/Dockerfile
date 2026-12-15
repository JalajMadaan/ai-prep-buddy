# syntax=docker/dockerfile:1
#
# Multi-stage, multi-target image for the three backend processes.
#
#   --target api     FastAPI (uvicorn app.main:app)         <- default (last stage)
#   --target worker  arq worker (app.workers.main)
#   --target voice   LiveKit voice agent (python -m voice_agent)
#
# One builder resolves deps from uv.lock (reproducible); each runtime target is a
# slim, non-root image that carries only the venv + the code it needs. Build
# context is the REPO ROOT so the voice target can copy both backend/ and
# voice_agent/. Example:
#   docker build -f infra/docker/Dockerfile --target api    -t prep-api:dev    .
#   docker build -f infra/docker/Dockerfile --target worker -t prep-worker:dev .

# ---------------------------------------------------------------------------
# Stage 1: builder — resolve and install dependencies only (no project, no dev).
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS builder

# uv pinned to the version that produced uv.lock, so the resolver matches.
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Copy only the manifests first so the (slow) dependency layer is cached and
# only rebuilds when pyproject.toml / uv.lock change. The backend is a virtual
# (non-package) project, so --no-install-project installs just the dependencies.
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# ---------------------------------------------------------------------------
# Stage 1b: builder-voice — same, plus the `voice` dependency group (LiveKit).
# ---------------------------------------------------------------------------
FROM builder AS builder-voice
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project --group voice

# ---------------------------------------------------------------------------
# Stage 2: runtime-base — slim, non-root, shared by every target.
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS runtime-base

# libgomp1: OpenMP runtime required by onnxruntime (fastembed embeddings + reranker).
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgomp1 \
 && rm -rf /var/lib/apt/lists/*

# Non-root runtime user (fixed uid for predictable file ownership on mounts).
RUN useradd --create-home --uid 10001 appuser

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONPATH=/app \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app
USER appuser

# ---------------------------------------------------------------------------
# worker — arq background worker (scoring, reports, resume parsing, nightly jobs).
# ---------------------------------------------------------------------------
FROM runtime-base AS worker
COPY --from=builder --chown=appuser:appuser /app/.venv /app/.venv
COPY --chown=appuser:appuser backend/app /app/app
CMD ["arq", "app.workers.main.WorkerSettings"]

# ---------------------------------------------------------------------------
# voice — LiveKit voice agent. Needs the voice venv + both app/ and voice_agent/.
# Deferred from the first deploy; built here so the ticket's AC is complete.
# ---------------------------------------------------------------------------
FROM runtime-base AS voice
COPY --from=builder-voice --chown=appuser:appuser /app/.venv /app/.venv
COPY --chown=appuser:appuser backend/app /app/app
COPY --chown=appuser:appuser voice_agent /app/voice_agent
CMD ["python", "-m", "voice_agent", "start"]

# ---------------------------------------------------------------------------
# api — FastAPI (LAST stage = the default target a host builds with no --target).
# Carries alembic too so a pre-deploy step can run `alembic upgrade head`.
# Binds 0.0.0.0 and honours $PORT (Render/Fly/Azure inject it); defaults to 8000.
# ---------------------------------------------------------------------------
FROM runtime-base AS api
COPY --from=builder --chown=appuser:appuser /app/.venv /app/.venv
COPY --chown=appuser:appuser backend/app /app/app
COPY --chown=appuser:appuser backend/alembic /app/alembic
COPY --chown=appuser:appuser backend/alembic.ini /app/alembic.ini
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD ["python", "-c", "import os,sys,urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8000')+'/healthz',timeout=4).status==200 else 1)"]
# --loop asyncio (not uvloop): the LangGraph Postgres checkpointer uses psycopg,
# whose async I/O is event-loop-sensitive; dev/tests run on the asyncio selector
# loop, so we run prod on it too (an LLM-bound app gains nothing from uvloop).
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --loop asyncio"]
