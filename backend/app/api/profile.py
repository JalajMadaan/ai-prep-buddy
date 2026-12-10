"""Profile API (M6-T1): upload a resume (parsed async) and read the facts.

Upload stores the PDF and enqueues a worker job, returning ``{status:
"processing"}`` immediately; the client polls ``GET /v1/profile`` until status
is ``ready``. The request path never parses the PDF or calls an LLM.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.storage import get_blob_store
from app.api.deps import Principal, get_current_user
from app.core.errors import ValidationError
from app.db.repositories.users import UserRepository
from app.db.session import get_session
from app.services.resume import ResumeService
from app.workers.main import enqueue_parse_resume

router = APIRouter(prefix="/v1/profile", tags=["profile"])

_MAX_BYTES = 5 * 1024 * 1024  # 5 MB is plenty for a resume


@router.post("/resume")
async def upload_resume(
    user: Annotated[Principal, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
    file: Annotated[UploadFile, File()],
) -> dict[str, str]:
    data = await file.read()
    if not data:
        raise ValidationError("empty upload")
    if len(data) > _MAX_BYTES:
        raise ValidationError("resume too large (max 5 MB)")
    if not data.startswith(b"%PDF"):
        raise ValidationError("file is not a PDF")

    await UserRepository(session).ensure(user.id, display_name=user.display_name)
    blob_key = f"{user.id}/resume.pdf"
    await get_blob_store().put(blob_key, data)
    await ResumeService(session).mark_processing(user.id, blob_key)
    await session.commit()

    await enqueue_parse_resume(user.id, blob_key)
    return {"status": "processing"}


@router.get("")
async def get_profile(
    user: Annotated[Principal, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict[str, Any]:
    return await ResumeService(session).view(user.id)
