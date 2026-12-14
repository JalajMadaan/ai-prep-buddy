"""Cloudflare Workers AI dense-embedding offload (app/rag/embeddings.py)."""

from __future__ import annotations

from typing import Any

import pytest

from app.config import Settings
from app.rag import embeddings


def _cf_settings() -> Settings:
    return Settings(cf_account_id="acct123", cf_api_token="tok123")


class _Resp:
    def __init__(self, data: list[list[float]]) -> None:
        self._data = data

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict[str, Any]:
        return {"result": {"data": self._data}}


def _fake_client(data: list[list[float]]) -> Any:
    class _Client:
        def __init__(self, *a: Any, **k: Any) -> None:
            pass

        def __enter__(self) -> _Client:
            return self

        def __exit__(self, *a: Any) -> bool:
            return False

        def post(self, *a: Any, **k: Any) -> _Resp:
            return _Resp(data)

    return _Client


def test_cf_enabled_requires_both() -> None:
    assert embeddings._cf_enabled(_cf_settings())
    assert not embeddings._cf_enabled(Settings(cf_account_id="x", cf_api_token=""))
    assert not embeddings._cf_enabled(Settings(cf_account_id="", cf_api_token="y"))


def test_embed_query_dense_uses_cloudflare(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(embeddings, "get_settings", _cf_settings)
    monkeypatch.setattr(embeddings.httpx, "Client", _fake_client([[0.1, 0.2, 0.3]]))

    def _boom() -> Any:  # the local ONNX model must NOT load when CF is configured
        raise AssertionError("local dense model should not be used")

    monkeypatch.setattr(embeddings, "_dense_model", _boom)

    assert embeddings.embed_query_dense("what is lora") == [0.1, 0.2, 0.3]


def test_embed_dense_batch_uses_cloudflare(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(embeddings, "get_settings", _cf_settings)
    monkeypatch.setattr(embeddings.httpx, "Client", _fake_client([[1.0], [2.0]]))
    assert embeddings.embed_dense(["a", "b"]) == [[1.0], [2.0]]
