"""Tests for LiveKit room-join token minting (app/services/voice.py)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import jwt
import pytest

from app.config import Settings
from app.core.errors import UpstreamError
from app.services.voice import VoiceService

# >= 32 bytes so pyjwt doesn't warn about a short HMAC key.
_SECRET = "dev-secret-0123456789-0123456789-abc"


def _configured() -> Settings:
    return Settings(
        livekit_url="wss://proj.livekit.cloud",
        livekit_api_key="devkey",
        livekit_api_secret=_SECRET,
        livekit_token_ttl_minutes=30,
    )


def test_room_name_is_per_session() -> None:
    sid = uuid.uuid4()
    assert VoiceService.room_name(sid) == f"interview-{sid}"


def test_mint_produces_a_valid_livekit_token() -> None:
    sid = uuid.uuid4()
    minted = VoiceService(_configured()).mint(
        session_id=sid, identity="user-1", display_name="Jalaj"
    )

    assert minted.url == "wss://proj.livekit.cloud"
    assert minted.room == f"interview-{sid}"
    assert minted.identity == "user-1"
    assert minted.ttl_seconds == 30 * 60

    claims = jwt.decode(minted.token, _SECRET, algorithms=["HS256"])
    assert claims["iss"] == "devkey"  # LiveKit uses the API key as issuer
    assert claims["sub"] == "user-1"
    assert claims["name"] == "Jalaj"
    assert claims["video"]["room"] == f"interview-{sid}"
    assert claims["video"]["roomJoin"] is True
    assert claims["exp"] > datetime.now(UTC).timestamp()


def test_mint_raises_when_livekit_unconfigured() -> None:
    svc = VoiceService(Settings(livekit_url="", livekit_api_key="", livekit_api_secret=""))
    with pytest.raises(UpstreamError):
        svc.mint(session_id=uuid.uuid4(), identity="u", display_name="n")


# ---- endpoint guard (called directly; no DB/HTTP) ----

from app.api.deps import Principal  # noqa: E402
from app.api.voice import TokenRequest, token  # noqa: E402
from app.core.errors import ForbiddenError, NotFoundError  # noqa: E402


class _FakeSession:
    """Stands in for AsyncSession.get() in the route unit tests."""

    def __init__(self, obj: object | None) -> None:
        self._obj = obj

    async def get(self, _model: object, _pk: object) -> object | None:
        return self._obj


def _principal() -> Principal:
    return Principal(id=uuid.uuid4(), display_name="Owner")


async def test_token_endpoint_404_when_session_missing() -> None:
    req = TokenRequest(session_id=uuid.uuid4())
    with pytest.raises(NotFoundError):
        await token(req, user=_principal(), session=_FakeSession(None))  # type: ignore[arg-type]


async def test_token_endpoint_403_when_not_owner() -> None:
    user = _principal()
    other_owner = type("I", (), {"user_id": uuid.uuid4()})()  # different user
    req = TokenRequest(session_id=uuid.uuid4())
    with pytest.raises(ForbiddenError):
        await token(req, user=user, session=_FakeSession(other_owner))  # type: ignore[arg-type]
