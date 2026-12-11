"""Shared API dependencies: the current authenticated principal.

In dev mode (``DEV_AUTH=true``) we return a fixed local user so the app is usable
without login. Otherwise the principal comes from a signed JWT in the HttpOnly
session cookie (set by the GitHub OAuth flow in :mod:`app.api.auth`). The user id
is read from the *verified token*, never from the request body — that is what
stops one user acting as another.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import Request
from pydantic import BaseModel

from app.config import get_settings
from app.core.auth import AuthError, decode_session_token
from app.core.context import set_user_id
from app.core.errors import UnauthorizedError

# Stable id for the local dev user (not a UUIDv7 — it is a fixed constant).
DEV_USER_ID = UUID("00000000-0000-0000-0000-000000000001")


class Principal(BaseModel):
    """The authenticated caller, as the API layer sees it."""

    id: UUID
    display_name: str


def get_current_user(request: Request) -> Principal:
    """Return the current principal, or raise if auth is required but absent."""
    settings = get_settings()
    if settings.dev_auth:
        set_user_id(str(DEV_USER_ID))
        return Principal(id=DEV_USER_ID, display_name="Local Dev")

    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise UnauthorizedError("Authentication required")
    try:
        claims = decode_session_token(token, secret=settings.jwt_secret)
        principal = Principal(id=UUID(claims["sub"]), display_name=str(claims.get("name", "")))
    except (AuthError, KeyError, ValueError) as exc:
        raise UnauthorizedError("Invalid or expired session") from exc
    # Bind for the LLM gateway's per-user budget/quota accounting (M7-T3).
    set_user_id(str(principal.id))
    return principal
