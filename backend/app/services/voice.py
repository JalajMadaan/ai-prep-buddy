"""Voice service (M5-T1): mint LiveKit room-join tokens.

To join a LiveKit room a participant presents a JWT signed with our LiveKit API
secret, carrying a *video grant* (which room, publish/subscribe rights). We mint
one room per interview session (``interview-<session_id>``) so a mock's audio is
isolated and ties back to the transcript we already persist. Minting is local
signing (no network), so it is fully unit-testable without a LiveKit project.

The agent (``voice_agent/``) joins the same room with its own token; the engine
that drives the conversation is the shared interview engine, not voice-specific.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import timedelta

from livekit import api

from app.config import Settings, get_settings
from app.core.errors import UpstreamError


@dataclass(frozen=True)
class VoiceToken:
    token: str
    url: str
    room: str
    identity: str
    ttl_seconds: int


class VoiceService:
    def __init__(self, settings: Settings | None = None) -> None:
        self._s = settings or get_settings()

    @staticmethod
    def room_name(session_id: uuid.UUID) -> str:
        """One room per interview session."""
        return f"interview-{session_id}"

    def mint(self, *, session_id: uuid.UUID, identity: str, display_name: str) -> VoiceToken:
        """Sign a room-join token for ``identity`` to join this session's room.

        Raises :class:`UpstreamError` (502) when LiveKit is not configured, so a
        missing key surfaces as a clear "voice unavailable", not a 500.
        """
        if not (self._s.livekit_api_key and self._s.livekit_api_secret and self._s.livekit_url):
            raise UpstreamError("Voice is not configured (LiveKit keys missing)")

        room = self.room_name(session_id)
        ttl_minutes = self._s.livekit_token_ttl_minutes
        token = (
            api.AccessToken(self._s.livekit_api_key, self._s.livekit_api_secret)
            .with_identity(identity)
            .with_name(display_name)
            .with_ttl(timedelta(minutes=ttl_minutes))
            .with_grants(
                api.VideoGrants(
                    room_join=True,
                    room=room,
                    can_publish=True,
                    can_subscribe=True,
                )
            )
            .to_jwt()
        )
        return VoiceToken(
            token=token,
            url=self._s.livekit_url,
            room=room,
            identity=identity,
            ttl_seconds=ttl_minutes * 60,
        )
