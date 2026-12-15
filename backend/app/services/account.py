"""Account service (M7-T10): the "delete my data" purge.

Privacy requirement: a user must be able to erase everything we hold about them.
Because every user-owned table has an ``ON DELETE CASCADE`` foreign key on
``users.id``, deleting the user row removes all of their Postgres data in one go;
the only thing outside Postgres is the uploaded resume PDF in blob storage, which
we delete first (best-effort — a missing/failed blob must not block the account
deletion). Qdrant holds only the shared knowledge base (no user data), so there
is nothing to purge there.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.storage import BlobStore
from app.core.logging import get_logger
from app.db.models.profile import Profile
from app.db.repositories.users import UserRepository

logger = get_logger("services.account")


class AccountService:
    def __init__(self, session: AsyncSession, blob_store: BlobStore) -> None:
        self._session = session
        self._blob = blob_store

    async def delete_user_data(self, user_id: UUID) -> dict[str, Any]:
        """Delete the user's resume blob then the user row (cascades the rest).

        Returns a small summary. The caller owns the transaction (commit after).
        """
        profile = await self._session.get(Profile, user_id)
        blob_key = profile.resume_blob_key if profile else None

        blob_deleted = False
        if blob_key:
            try:
                await self._blob.delete(blob_key)
                blob_deleted = True
            except Exception as exc:  # a stuck blob must not block erasure
                logger.warning("resume_blob_delete_failed", error=str(exc))

        existed = await UserRepository(self._session).delete(user_id)
        logger.info("user_data_deleted", existed=existed, resume_blob_deleted=blob_deleted)
        return {
            "status": "deleted" if existed else "not_found",
            "resume_blob_deleted": blob_deleted,
        }
