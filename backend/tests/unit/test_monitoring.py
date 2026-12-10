"""Tests for the quality-monitoring adapter (app/adapters/monitoring.py)."""

from __future__ import annotations

from app.adapters.monitoring import (
    LangfuseMonitor,
    NullMonitor,
    get_monitor,
)
from app.config import Settings


def test_get_monitor_is_null_without_keys() -> None:
    settings = Settings(langfuse_public_key="", langfuse_secret_key="")
    monitor = get_monitor(settings)
    assert isinstance(monitor, NullMonitor)
    # No-op: records nothing, raises nothing.
    assert monitor.record_score("interview_overall", 4.0, session_id="s1") is None


def test_get_monitor_is_langfuse_with_keys() -> None:
    settings = Settings(langfuse_public_key="pk", langfuse_secret_key="sk")
    monitor = get_monitor(settings)
    assert isinstance(monitor, LangfuseMonitor)


def test_langfuse_monitor_degrades_to_noop_when_sdk_absent() -> None:
    # langfuse is not a dependency, so _get_client returns None and record_score
    # must swallow it (observability never breaks the caller).
    settings = Settings(langfuse_public_key="pk", langfuse_secret_key="sk")
    monitor = LangfuseMonitor(settings)
    assert monitor.record_score("interview_overall", 3.0, session_id="s1") is None
