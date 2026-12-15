"""Blob storage adapter (M6-T1): store uploaded files behind an interface.

Resumes (and later audio, eval reports) are binary blobs we don't want in
Postgres. Per CLAUDE.md every external dependency is an adapter: ``BlobStore`` is
the interface, with a local-filesystem implementation (default, for dev) and an
Azure Blob implementation (prod) selected by ``blob_backend``. The Azure SDK is
imported lazily so it isn't a hard dependency until someone runs on Azure.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol

from app.config import Settings, get_settings


class BlobStore(Protocol):
    async def put(self, key: str, data: bytes) -> None: ...
    async def get(self, key: str) -> bytes: ...
    async def delete(self, key: str) -> None: ...


class LocalBlobStore:
    """Store blobs under a local directory (one file per key)."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def _path(self, key: str) -> Path:
        # Resolve and confine to root so a crafted key can't escape the dir.
        path = (self._root / key).resolve()
        if path != self._root and self._root not in path.parents:
            raise ValueError(f"invalid blob key: {key!r}")
        return path

    async def put(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    async def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    async def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


class AzureBlobStore:
    """Store blobs in an Azure Blob container (prod). SDK imported lazily."""

    def __init__(self, connection_string: str, container: str) -> None:
        self._conn = connection_string
        self._container = container

    def _client(self) -> Any:
        from azure.storage.blob.aio import BlobServiceClient

        return BlobServiceClient.from_connection_string(self._conn).get_container_client(
            self._container
        )

    async def put(self, key: str, data: bytes) -> None:
        async with self._client() as container:
            await container.upload_blob(name=key, data=data, overwrite=True)

    async def get(self, key: str) -> bytes:
        async with self._client() as container:
            downloader = await container.download_blob(key)
            data: bytes = await downloader.readall()
            return data

    async def delete(self, key: str) -> None:
        import contextlib

        from azure.core.exceptions import ResourceNotFoundError

        async with self._client() as container:
            # Deletion is idempotent — a missing blob is not an error.
            with contextlib.suppress(ResourceNotFoundError):
                await container.delete_blob(key)


def get_blob_store(settings: Settings | None = None) -> BlobStore:
    """Return the configured blob store (local by default, Azure in prod)."""
    settings = settings or get_settings()
    if settings.blob_backend == "azure":
        return AzureBlobStore(settings.azure_storage_connection_string, settings.blob_container)
    return LocalBlobStore(Path(settings.blob_local_dir) / settings.blob_container)
