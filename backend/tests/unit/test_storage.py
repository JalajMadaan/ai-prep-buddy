"""Tests for the local blob store (app/adapters/storage.py)."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.adapters.storage import LocalBlobStore


async def test_put_get_roundtrip(tmp_path: Path) -> None:
    store = LocalBlobStore(tmp_path)
    await store.put("resumes/abc.pdf", b"%PDF-1.7 data")
    assert await store.get("resumes/abc.pdf") == b"%PDF-1.7 data"


async def test_nested_keys_create_dirs(tmp_path: Path) -> None:
    store = LocalBlobStore(tmp_path)
    await store.put("a/b/c/file.bin", b"x")
    assert (tmp_path / "a" / "b" / "c" / "file.bin").read_bytes() == b"x"


async def test_overwrite(tmp_path: Path) -> None:
    store = LocalBlobStore(tmp_path)
    await store.put("k", b"one")
    await store.put("k", b"two")
    assert await store.get("k") == b"two"


def test_path_traversal_is_rejected(tmp_path: Path) -> None:
    store = LocalBlobStore(tmp_path)
    with pytest.raises(ValueError):
        store._path("../escape.txt")
