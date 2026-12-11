"""Auth API (M7-T1): GitHub OAuth login, callback, logout, me.

Stateless authorization-code flow: ``/login`` redirects to GitHub with a signed
``state`` token; ``/callback`` verifies it, exchanges the code, upserts the user,
and sets a signed session JWT in an HttpOnly cookie (plus a readable CSRF cookie).
Downstream, :func:`app.api.deps.get_current_user` reads that cookie.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.github_oauth import GitHubOAuth
from app.api.deps import Principal, get_current_user
from app.config import Settings, get_settings
from app.core.auth import (
    AuthError,
    create_session_token,
    create_state_token,
    hash_email,
    new_csrf_token,
    verify_state_token,
)
from app.core.errors import AppError, UnauthorizedError
from app.db.repositories.users import UserRepository
from app.db.session import get_session

router = APIRouter(prefix="/v1/auth", tags=["auth"])


class OAuthNotConfiguredError(AppError):
    code = "OAUTH_NOT_CONFIGURED"
    status_code = 503


def _oauth(settings: Settings) -> GitHubOAuth:
    if not (settings.github_client_id and settings.github_client_secret):
        raise OAuthNotConfiguredError("GitHub OAuth is not configured")
    return GitHubOAuth(
        settings.github_client_id, settings.github_client_secret, settings.oauth_redirect_uri
    )


def _set_auth_cookies(resp: RedirectResponse, token: str, settings: Settings) -> None:
    common: dict[str, Any] = {
        "secure": settings.cookie_secure,
        "samesite": settings.cookie_samesite,
        "max_age": settings.session_ttl_seconds,
        "path": "/",
    }
    resp.set_cookie(settings.session_cookie_name, token, httponly=True, **common)
    # CSRF cookie is readable by JS so the frontend can echo it in a header.
    resp.set_cookie(settings.csrf_cookie_name, new_csrf_token(), httponly=False, **common)


@router.get("/login")
async def login(settings: Annotated[Settings, Depends(get_settings)]) -> RedirectResponse:
    oauth = _oauth(settings)
    state = create_state_token(secret=settings.jwt_secret, ttl=settings.oauth_state_ttl_seconds)
    return RedirectResponse(oauth.authorize_url(state))


@router.get("/callback")
async def callback(
    settings: Annotated[Settings, Depends(get_settings)],
    session: Annotated[AsyncSession, Depends(get_session)],
    code: Annotated[str, Query()],
    state: Annotated[str, Query()],
) -> RedirectResponse:
    oauth = _oauth(settings)
    try:
        verify_state_token(state, secret=settings.jwt_secret)
    except AuthError as exc:
        raise UnauthorizedError("Invalid OAuth state") from exc

    access_token = await oauth.exchange_code(code)
    gh_user = await oauth.fetch_user(access_token)

    repo = UserRepository(session)
    user = await repo.get_by_github_id(gh_user.github_id)
    if user is None:
        email_hash = hash_email(gh_user.email) if gh_user.email else None
        user = await repo.create(
            display_name=gh_user.name, github_id=gh_user.github_id, email_hash=email_hash
        )
    await session.commit()

    token = create_session_token(
        str(user.id),
        user.display_name,
        secret=settings.jwt_secret,
        ttl=settings.session_ttl_seconds,
    )
    resp = RedirectResponse(settings.frontend_url)
    _set_auth_cookies(resp, token, settings)
    return resp


@router.post("/logout")
async def logout(
    response: Response, settings: Annotated[Settings, Depends(get_settings)]
) -> dict[str, str]:
    # FastAPI applies cookies set on the injected Response to the real response.
    response.delete_cookie(settings.session_cookie_name, path="/")
    response.delete_cookie(settings.csrf_cookie_name, path="/")
    return {"status": "logged_out"}


@router.get("/me")
async def me(user: Annotated[Principal, Depends(get_current_user)]) -> dict[str, str]:
    return {"id": str(user.id), "display_name": user.display_name}
