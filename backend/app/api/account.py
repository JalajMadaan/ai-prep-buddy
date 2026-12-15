"""Account API (M7-T10): the authenticated user's "delete my data" endpoint.

``DELETE /v1/me/data`` erases everything we hold about the caller (resume blob +
all cascading Postgres rows) and clears their auth cookies. The user id comes
from the verified session (``get_current_user``), never the body, so a caller can
only ever delete their own data.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.storage import get_blob_store
from app.api.deps import Principal, get_current_user
from app.config import Settings, get_settings
from app.db.session import get_session
from app.services.account import AccountService

router = APIRouter(prefix="/v1/me", tags=["account"])


@router.delete("/data")
async def delete_my_data(
    response: Response,
    user: Annotated[Principal, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    result = await AccountService(session, get_blob_store(settings)).delete_user_data(user.id)
    await session.commit()
    # Log the (now data-less) caller out.
    response.delete_cookie(settings.session_cookie_name, path="/")
    response.delete_cookie(settings.csrf_cookie_name, path="/")
    return result
