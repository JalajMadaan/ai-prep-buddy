"""Auth primitives (M7-T1): signed session tokens, OAuth state, CSRF, email hash.

Pure functions over PyJWT (HS256) and ``secrets`` — no FastAPI, no I/O, so they
unit-test directly. The session token carries the user id (``sub``) and display
name; the OAuth ``state`` token is a short-lived signed value so the login flow is
stateless yet forge-proof (an attacker can't mint a valid state, which is what
stops login CSRF).

Emails are never stored raw (CLAUDE.md): only a salted-less SHA-256 hash is kept,
enough to dedupe/lookup without retaining the address.
"""

from __future__ import annotations

import hashlib
import secrets
import time
from typing import Any

import jwt

_ALGO = "HS256"


class AuthError(Exception):
    """A session/state token was missing, malformed, expired or tampered."""


def create_session_token(user_id: str, display_name: str, *, secret: str, ttl: int) -> str:
    now = int(time.time())
    payload = {
        "sub": user_id,
        "name": display_name,
        "typ": "session",
        "iat": now,
        "exp": now + ttl,
    }
    return jwt.encode(payload, secret, algorithm=_ALGO)


def decode_session_token(token: str, *, secret: str) -> dict[str, Any]:
    try:
        claims: dict[str, Any] = jwt.decode(token, secret, algorithms=[_ALGO])
    except jwt.InvalidTokenError as exc:  # expired, bad signature, malformed
        raise AuthError(str(exc)) from exc
    if claims.get("typ") != "session":
        raise AuthError("wrong token type")
    return claims


def create_state_token(*, secret: str, ttl: int, **extra: Any) -> str:
    now = int(time.time())
    payload = {
        "typ": "oauth_state",
        "nonce": secrets.token_urlsafe(16),
        "iat": now,
        "exp": now + ttl,
    }
    payload.update(extra)
    return jwt.encode(payload, secret, algorithm=_ALGO)


def verify_state_token(token: str, *, secret: str) -> dict[str, Any]:
    try:
        claims: dict[str, Any] = jwt.decode(token, secret, algorithms=[_ALGO])
    except jwt.InvalidTokenError as exc:
        raise AuthError(str(exc)) from exc
    if claims.get("typ") != "oauth_state":
        raise AuthError("wrong token type")
    return claims


def new_csrf_token() -> str:
    """An unguessable value for the double-submit CSRF cookie + header."""
    return secrets.token_urlsafe(32)


def hash_email(email: str) -> str:
    """Stable SHA-256 of a normalised email — stored instead of the raw address."""
    return hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()
