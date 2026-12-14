"""Embeddings — dense (bge-small) and sparse (BM25).

Dense runs either locally via fastembed (CPU, ONNX) or, when Cloudflare Workers AI
is configured (``cf_account_id`` + ``cf_api_token``), off-box via Cloudflare's
``@cf/baai/bge-small-en-v1.5`` — the *same* model, so the index stays valid, and
the ~130 MB ONNX model never loads in-process (lets the API fit a 512 MB host).
Sparse (BM25) is lightweight and always local. Models load lazily and cache.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from functools import lru_cache

import httpx
from fastembed import SparseTextEmbedding, TextEmbedding

from app.config import Settings, get_settings


@dataclass(frozen=True)
class SparseVector:
    indices: list[int]
    values: list[float]


@lru_cache
def _dense_model() -> TextEmbedding:
    return TextEmbedding(model_name=get_settings().embed_model)


@lru_cache
def _sparse_model() -> SparseTextEmbedding:
    return SparseTextEmbedding(model_name=get_settings().sparse_model)


def _cf_enabled(settings: Settings) -> bool:
    return bool(settings.cf_account_id and settings.cf_api_token)


def _cf_embed_dense(texts: list[str]) -> list[list[float]]:
    """Dense embeddings via Cloudflare Workers AI (same bge-small model).

    Retries a few times so a cold model / transient 429 doesn't fail the request.
    """
    s = get_settings()
    url = (
        f"https://api.cloudflare.com/client/v4/accounts/{s.cf_account_id}/ai/run/{s.cf_embed_model}"
    )
    headers = {"Authorization": f"Bearer {s.cf_api_token}"}
    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            with httpx.Client(timeout=s.cf_embed_timeout_s) as client:
                resp = client.post(url, headers=headers, json={"text": texts})
                resp.raise_for_status()
                data = resp.json()["result"]["data"]
            return [[float(x) for x in row] for row in data]
        except Exception as exc:  # cold model / 429 / transient network
            last_exc = exc
            time.sleep(0.5 * (attempt + 1))
    raise RuntimeError(f"Cloudflare dense embedding failed: {last_exc}")


def embed_dense(texts: list[str]) -> list[list[float]]:
    """Dense embeddings for a batch of document texts."""
    if _cf_enabled(get_settings()):
        return _cf_embed_dense(texts)
    return [vector.tolist() for vector in _dense_model().embed(texts)]


def embed_sparse(texts: list[str]) -> list[SparseVector]:
    """Sparse (BM25) embeddings for a batch of document texts."""
    return [
        SparseVector(indices=e.indices.tolist(), values=e.values.tolist())
        for e in _sparse_model().embed(texts)
    ]


def embed_query_dense(text: str) -> list[float]:
    """Dense embedding for a single query."""
    if _cf_enabled(get_settings()):
        return _cf_embed_dense([text])[0]
    vector: list[float] = next(iter(_dense_model().query_embed(text))).tolist()
    return vector


def embed_query_sparse(text: str) -> SparseVector:
    """Sparse (BM25) embedding for a single query."""
    e = next(iter(_sparse_model().query_embed(text)))
    return SparseVector(indices=e.indices.tolist(), values=e.values.tolist())
