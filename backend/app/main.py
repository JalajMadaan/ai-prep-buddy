"""FastAPI application factory.

Wires the request-id middleware and domain-error handlers (M0-T2), CORS, the
health router, and Prometheus metrics. `uvicorn app.main:app` serves the module
-level ``app``; `make dev` runs it with reload.
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_fastapi_instrumentator import Instrumentator

from app.api.account import router as account_router
from app.api.admin import router as admin_router
from app.api.auth import router as auth_router
from app.api.feedback import router as feedback_router
from app.api.grading import router as grading_router
from app.api.health import router as health_router
from app.api.interviews import router as interviews_router
from app.api.jobpost import router as jobpost_router
from app.api.plans import router as plans_router
from app.api.profile import router as profile_router
from app.api.quality import router as quality_router
from app.api.quiz import router as quiz_router
from app.api.skills import router as skills_router
from app.api.study import router as study_router
from app.api.voice import router as voice_router
from app.config import get_settings
from app.core.csrf import make_csrf_middleware
from app.core.errors import register_exception_handlers
from app.core.eventloop import configure_event_loop
from app.core.logging import setup_logging
from app.core.middleware import request_id_middleware
from app.core.tracing import setup_tracing

configure_event_loop()  # psycopg async needs a SelectorEventLoop on Windows (no-op on Linux)


def create_app() -> FastAPI:
    """Build and configure the FastAPI app."""
    settings = get_settings()
    setup_logging(settings.log_level)

    app = FastAPI(title="AI Prep Buddy", version="0.1.0")

    app.middleware("http")(request_id_middleware)
    app.middleware("http")(
        make_csrf_middleware(csrf_cookie_name=settings.csrf_cookie_name, dev_auth=settings.dev_auth)
    )
    # OTel trace export (M7-T8): a no-op unless OTEL_EXPORTER_OTLP_ENDPOINT is set.
    setup_tracing(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_url] if settings.frontend_url else [],
        # Regex lets any Vercel origin (prod + preview deploys) call the API in prod
        # without hardcoding one URL; empty -> None (only frontend_url allowed).
        allow_origin_regex=settings.cors_allow_origin_regex or None,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_exception_handlers(app)
    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(account_router)
    app.include_router(study_router)
    app.include_router(admin_router)
    app.include_router(quiz_router)
    app.include_router(skills_router)
    app.include_router(interviews_router)
    app.include_router(feedback_router)
    app.include_router(grading_router)
    app.include_router(quality_router)
    app.include_router(voice_router)
    app.include_router(profile_router)
    app.include_router(jobpost_router)
    app.include_router(plans_router)
    if settings.eval_mode:  # eval-only endpoints, never mounted in production
        from app.api.evals import router as evals_router

        app.include_router(evals_router)

    # /metrics + per-route latency histograms (hidden from the OpenAPI schema).
    Instrumentator().instrument(app).expose(app, endpoint="/metrics", include_in_schema=False)

    return app


app = create_app()
