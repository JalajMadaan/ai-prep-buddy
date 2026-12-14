# AI Prep Buddy API on Hugging Face Spaces (free CPU basic: 2 vCPU, 16 GB RAM).
#
# This is the file to paste into a Docker Space's `Dockerfile`. It builds the API
# straight from the PUBLIC GitHub repo, so the Space itself only needs this file
# plus a README. "Factory rebuild" the Space to pull the latest main.
#
# Non-secret config is baked in as ENV below; SECRETS (connection strings + keys)
# and the CORS regex are set in the Space's Settings -> "Variables and secrets".

FROM python:3.12-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
RUN apt-get update \
 && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /src
RUN git clone --depth 1 https://github.com/JalajMadaan/ai-prep-buddy .
WORKDIR /src/backend
RUN uv sync --frozen --no-dev --no-install-project

FROM python:3.12-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgomp1 \
 && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 10001 appuser

# Non-secret config (16 GB here, so the reranker stays ON — no memory squeeze).
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONPATH=/app \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    APP_ENV=prod \
    DEV_AUTH=true \
    COOKIE_SECURE=true \
    COOKIE_SAMESITE=none \
    RATE_LIMIT_ENABLED=true \
    QUOTA_ENABLED=true \
    BUDGETS_ENABLED=true \
    STUDY_CACHE_ENABLED=true \
    LLM_FAST_MODEL=groq/openai/gpt-oss-20b \
    LLM_STRONG_MODEL=groq/openai/gpt-oss-120b \
    LLM_JUDGE_MODEL=groq/openai/gpt-oss-120b \
    LLM_TIMEOUT_FAST_S=30

WORKDIR /app
COPY --from=builder --chown=appuser:appuser /src/backend/.venv /app/.venv
COPY --from=builder --chown=appuser:appuser /src/backend/app /app/app
COPY --from=builder --chown=appuser:appuser /src/backend/alembic /app/alembic
COPY --from=builder --chown=appuser:appuser /src/backend/alembic.ini /app/alembic.ini
USER appuser
EXPOSE 7860
# Run migrations (idempotent), then serve on the port HF proxies (app_port=7860).
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-7860}"]
