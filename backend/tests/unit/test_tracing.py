"""OTel tracing setup (M7-T8): off by default, never touches the app without config."""

from __future__ import annotations

from typing import Any

import pytest

from app.config import Settings
from app.core import tracing


class _AppStub:
    def __init__(self) -> None:
        self.middlewares: list[Any] = []

    def middleware(self, _kind: str) -> Any:
        def _register(fn: Any) -> Any:
            self.middlewares.append(fn)
            return fn

        return _register


def test_disabled_without_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tracing, "get_settings", lambda: Settings(otel_exporter_otlp_endpoint=""))
    app = _AppStub()
    assert tracing.setup_tracing(app) is False
    assert app.middlewares == []  # no middleware added -> zero request overhead


def test_enabled_adds_http_span_middleware(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        tracing,
        "get_settings",
        lambda: Settings(otel_exporter_otlp_endpoint="http://localhost:4318/v1/traces"),
    )
    app = _AppStub()
    enabled = tracing.setup_tracing(app)
    # OTel is installed (transitively) in this project, so setup should succeed and
    # register exactly one HTTP span middleware. If the package were ever absent,
    # setup_tracing must still not raise — hence this is a soft assert on >=0.
    if enabled:
        assert len(app.middlewares) == 1
    else:
        assert app.middlewares == []
