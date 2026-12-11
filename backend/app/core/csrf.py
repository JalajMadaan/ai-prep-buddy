"""CSRF protection (M7-T1): double-submit cookie for cookie-authenticated routes.

Because the session lives in a cookie the browser sends automatically, a mutating
request must also prove it came from our frontend. We set a readable ``csrf``
cookie at login; the frontend echoes it in an ``X-CSRF-Token`` header; this check
requires the two to match on unsafe methods. Safe methods, the auth endpoints
themselves, and ``dev_auth`` mode (local/tests) are exempt.

``csrf_ok`` is pure so it unit-tests directly; the middleware is a thin wrapper.
"""

from __future__ import annotations

import hmac
from collections.abc import Awaitable, Callable

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})
_EXEMPT_PREFIXES = ("/v1/auth/", "/healthz", "/readyz", "/metrics")


def csrf_ok(
    method: str, path: str, *, dev_auth: bool, header: str | None, cookie: str | None
) -> bool:
    """True if the request may proceed under the double-submit CSRF rule."""
    if dev_auth or method.upper() in _SAFE_METHODS:
        return True
    if any(path.startswith(p) for p in _EXEMPT_PREFIXES):
        return True
    if not header or not cookie:
        return False
    return hmac.compare_digest(header, cookie)  # constant-time compare


def make_csrf_middleware(
    *, csrf_cookie_name: str, dev_auth: bool
) -> Callable[[Request, Callable[[Request], Awaitable[Response]]], Awaitable[Response]]:
    async def middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        ok = csrf_ok(
            request.method,
            request.url.path,
            dev_auth=dev_auth,
            header=request.headers.get("X-CSRF-Token"),
            cookie=request.cookies.get(csrf_cookie_name),
        )
        if not ok:
            return JSONResponse(
                {"code": "CSRF_FAILED", "detail": "CSRF check failed"}, status_code=403
            )
        return await call_next(request)

    return middleware
