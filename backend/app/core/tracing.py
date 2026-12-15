"""OpenTelemetry trace export (M7-T8) — config-gated, off by default.

When ``otel_exporter_otlp_endpoint`` is set, we stand up a ``TracerProvider`` with
an OTLP/HTTP span exporter and a per-request HTTP span, so traces land in a free
OTLP backend (Grafana Cloud / Azure Monitor). When it is empty (the default) this
is a complete no-op: OpenTelemetry is never imported, there is zero request
overhead, and dev/tests behave exactly as before. Imports are lazy and guarded so
a missing package or a bad endpoint logs a warning and *disables* tracing rather
than breaking app startup — telemetry must never take the app down.
"""

from __future__ import annotations

from typing import Any

from app.config import get_settings
from app.core.logging import get_logger

logger = get_logger("core.tracing")


def setup_tracing(app: Any) -> bool:
    """Wire OTLP trace export onto ``app`` if configured. Returns whether enabled."""
    settings = get_settings()
    endpoint = settings.otel_exporter_otlp_endpoint
    if not endpoint:
        return False

    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
    except Exception as exc:  # package not installed in this image
        logger.warning("otel_unavailable", error=str(exc))
        return False

    try:
        resource = Resource.create(
            {"service.name": "ai-prep-buddy-api", "deployment.environment": settings.app_env}
        )
        provider = TracerProvider(resource=resource)
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
        trace.set_tracer_provider(provider)
        _install_http_span_middleware(app, trace.get_tracer("app.http"))
        logger.info("otel_tracing_enabled", endpoint=endpoint)
        return True
    except Exception as exc:
        logger.warning("otel_setup_failed", error=str(exc))
        return False


def _install_http_span_middleware(app: Any, tracer: Any) -> None:
    """Add one span per HTTP request (method, path, status) — the HTTP trace."""

    async def _trace(request: Any, call_next: Any) -> Any:
        with tracer.start_as_current_span(f"{request.method} {request.url.path}") as span:
            span.set_attribute("http.method", request.method)
            span.set_attribute("http.target", request.url.path)
            response = await call_next(request)
            span.set_attribute("http.status_code", response.status_code)
            return response

    # Register by call (not decorator syntax) so mypy keeps _trace's own typing.
    app.middleware("http")(_trace)
