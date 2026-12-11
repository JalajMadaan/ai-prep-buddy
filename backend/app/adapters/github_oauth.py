"""GitHub OAuth adapter (M7-T1): the only place that talks to GitHub.

Behind a small interface so the API layer never calls httpx directly and tests can
inject a fake. Implements the OAuth2 authorization-code flow: build the authorize
URL, exchange the code for an access token, then fetch the user's profile.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlencode

import httpx

from app.core.auth import AuthError

_AUTHORIZE = "https://github.com/login/oauth/authorize"
_TOKEN = "https://github.com/login/oauth/access_token"
_USER = "https://api.github.com/user"


@dataclass(frozen=True)
class GitHubUser:
    github_id: str
    login: str
    name: str
    email: str | None


class GitHubOAuth:
    def __init__(self, client_id: str, client_secret: str, redirect_uri: str) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._redirect_uri = redirect_uri

    def authorize_url(self, state: str) -> str:
        """The URL to redirect the browser to, to start the GitHub login."""
        query = urlencode(
            {
                "client_id": self._client_id,
                "redirect_uri": self._redirect_uri,
                "scope": "read:user user:email",
                "state": state,
                "allow_signup": "true",
            }
        )
        return f"{_AUTHORIZE}?{query}"

    async def exchange_code(self, code: str) -> str:
        """Exchange the callback ``code`` for a user access token."""
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                _TOKEN,
                headers={"Accept": "application/json"},
                data={
                    "client_id": self._client_id,
                    "client_secret": self._client_secret,
                    "code": code,
                    "redirect_uri": self._redirect_uri,
                },
            )
        resp.raise_for_status()
        token = resp.json().get("access_token")
        if not token:
            raise AuthError("GitHub did not return an access token")
        return str(token)

    async def fetch_user(self, access_token: str) -> GitHubUser:
        """Fetch the authenticated user's profile with the access token."""
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                _USER,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Accept": "application/vnd.github+json",
                },
            )
        resp.raise_for_status()
        data = resp.json()
        return GitHubUser(
            github_id=str(data["id"]),
            login=str(data.get("login", "")),
            name=str(data.get("name") or data.get("login") or "GitHub user"),
            email=data.get("email"),
        )
