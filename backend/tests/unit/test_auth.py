"""Unit tests for M7-T1 auth: tokens, CSRF rule, principal resolution, GitHub URL."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from uuid import UUID

import pytest

from app.adapters.github_oauth import GitHubOAuth
from app.api.deps import DEV_USER_ID, get_current_user
from app.core.auth import (
    AuthError,
    create_session_token,
    create_state_token,
    decode_session_token,
    hash_email,
    verify_state_token,
)
from app.core.csrf import csrf_ok

# >= 32 bytes so PyJWT doesn't warn about short HMAC keys.
_SECRET = "test-secret-0123456789abcdef-0123456789"


# ---- session tokens ----


def test_session_token_round_trip() -> None:
    tok = create_session_token("u-1", "Jalaj", secret=_SECRET, ttl=60)
    claims = decode_session_token(tok, secret=_SECRET)
    assert claims["sub"] == "u-1" and claims["name"] == "Jalaj"


def test_session_token_rejects_tamper_and_wrong_secret() -> None:
    tok = create_session_token("u-1", "x", secret=_SECRET, ttl=60)
    with pytest.raises(AuthError):
        decode_session_token(tok, secret="other-secret-0123456789abcdef-0123456789")
    with pytest.raises(AuthError):
        decode_session_token(tok + "x", secret=_SECRET)


def test_session_token_expires() -> None:
    tok = create_session_token("u-1", "x", secret=_SECRET, ttl=-1)  # already expired
    with pytest.raises(AuthError):
        decode_session_token(tok, secret=_SECRET)


def test_state_token_type_is_checked() -> None:
    # A session token must not pass as an OAuth state token (and vice versa).
    session = create_session_token("u-1", "x", secret=_SECRET, ttl=60)
    with pytest.raises(AuthError):
        verify_state_token(session, secret=_SECRET)
    state = create_state_token(secret=_SECRET, ttl=60)
    with pytest.raises(AuthError):
        decode_session_token(state, secret=_SECRET)
    assert verify_state_token(state, secret=_SECRET)["typ"] == "oauth_state"


def test_hash_email_is_stable_and_not_the_raw_value() -> None:
    h = hash_email("Jalaj@Example.com ")
    assert h == hash_email("jalaj@example.com")
    assert "@" not in h and "example" not in h


# ---- CSRF rule ----


def test_csrf_allows_safe_methods_and_dev_and_auth_routes() -> None:
    assert csrf_ok("GET", "/v1/quiz/today", dev_auth=False, header=None, cookie=None)
    assert csrf_ok("POST", "/v1/quiz/answer", dev_auth=True, header=None, cookie=None)
    assert csrf_ok("GET", "/v1/auth/callback", dev_auth=False, header=None, cookie=None)
    assert csrf_ok("POST", "/v1/auth/logout", dev_auth=False, header=None, cookie=None)


def test_csrf_blocks_mutation_without_matching_token() -> None:
    assert not csrf_ok("POST", "/v1/plans", dev_auth=False, header=None, cookie="abc")
    assert not csrf_ok("POST", "/v1/plans", dev_auth=False, header="abc", cookie=None)
    assert not csrf_ok("POST", "/v1/plans", dev_auth=False, header="abc", cookie="xyz")
    assert csrf_ok("POST", "/v1/plans", dev_auth=False, header="abc", cookie="abc")


# ---- principal resolution (the id comes from the token, never the body) ----


def _request(cookies: dict[str, str]) -> Any:
    return SimpleNamespace(cookies=cookies)


def test_dev_auth_returns_fixed_local_user() -> None:
    # dev_auth defaults to true in settings -> fixed local user, no cookie needed.
    principal = get_current_user(_request({}))
    assert principal.id == DEV_USER_ID


def test_cookie_principal_is_the_token_subject(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.api import deps

    uid = "11111111-1111-1111-1111-111111111111"
    settings = deps.get_settings()
    monkeypatch.setattr(settings, "dev_auth", False)
    token = create_session_token(uid, "A", secret=settings.jwt_secret, ttl=60)

    principal = get_current_user(_request({settings.session_cookie_name: token}))
    assert principal.id == UUID(uid) and principal.display_name == "A"


def test_missing_or_invalid_cookie_is_unauthorized(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.api import deps
    from app.core.errors import UnauthorizedError

    settings = deps.get_settings()
    monkeypatch.setattr(settings, "dev_auth", False)

    with pytest.raises(UnauthorizedError):
        get_current_user(_request({}))
    with pytest.raises(UnauthorizedError):
        get_current_user(_request({settings.session_cookie_name: "not-a-jwt"}))


# ---- GitHub adapter (pure part) ----


def test_authorize_url_contains_client_and_state() -> None:
    oauth = GitHubOAuth("cid", "secret", "http://localhost:8000/v1/auth/callback")
    url = oauth.authorize_url("state-123")
    assert url.startswith("https://github.com/login/oauth/authorize?")
    assert "client_id=cid" in url and "state=state-123" in url
    assert "redirect_uri=http" in url
