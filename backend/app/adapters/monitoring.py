"""Quality-monitoring adapter (M4-T9): push scores to Langfuse, behind an interface.

Per CLAUDE.md every external dependency is an adapter so it can be swapped or
turned off by config. Langfuse is an *observability* sink, not on the product
path, so:

- the default is a no-op (`NullMonitor`) — dev, tests and CI push nothing and
  need no network, no secret and no `langfuse` package installed;
- `LangfuseMonitor` is used only when both Langfuse keys are set; it imports the
  SDK lazily and degrades to a no-op (with a warning) if the package is absent
  or the call fails, so a monitoring outage can never break scoring.

`record_score` attaches a named numeric score to a session (e.g. the judge's
overall, or a fairness verdict mapped to 1/0), which Langfuse shows over time.
"""

from __future__ import annotations

from typing import Protocol

from app.config import Settings, get_settings
from app.core.logging import get_logger

logger = get_logger("adapters.monitoring")


class QualityMonitor(Protocol):
    def record_score(
        self, name: str, value: float, *, session_id: str, comment: str | None = None
    ) -> None: ...


class NullMonitor:
    """No-op sink: the default when Langfuse is not configured."""

    def record_score(
        self, name: str, value: float, *, session_id: str, comment: str | None = None
    ) -> None:
        return None


class LangfuseMonitor:
    """Push scores to Langfuse Cloud. Best-effort: never raises to the caller."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: object | None = None

    def _get_client(self) -> object | None:
        if self._client is not None:
            return self._client
        try:
            from langfuse import Langfuse  # type: ignore[import-not-found]
        except ImportError:
            logger.warning("langfuse_not_installed; scores not sent")
            return None
        self._client = Langfuse(
            public_key=self._settings.langfuse_public_key,
            secret_key=self._settings.langfuse_secret_key,
            host=self._settings.langfuse_host,
        )
        return self._client

    def record_score(
        self, name: str, value: float, *, session_id: str, comment: str | None = None
    ) -> None:
        client = self._get_client()
        if client is None:
            return
        try:
            # Langfuse SDK: attach a score to a session id.
            client.create_score(  # type: ignore[attr-defined]
                name=name, value=value, session_id=session_id, comment=comment
            )
        except Exception as exc:  # observability must never break the caller
            logger.warning("langfuse_score_failed", error=str(exc))


def get_monitor(settings: Settings | None = None) -> QualityMonitor:
    """Return the configured monitor: Langfuse when keyed, else a no-op."""
    settings = settings or get_settings()
    if settings.langfuse_public_key and settings.langfuse_secret_key:
        return LangfuseMonitor(settings)
    return NullMonitor()
