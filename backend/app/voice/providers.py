"""Voice provider planning (M5-T6): which STT/TTS providers, in what order.

The agent should degrade gracefully when a provider fails or a free tier runs
dry. livekit's ``FallbackAdapter`` wraps an ordered list of providers and falls
back automatically; this module decides *that list* from config — which keys are
present and the voice profile — as pure logic, so it unit-tests without livekit.
The agent turns the plan into real provider objects.

Order = preference. STT prefers Deepgram (keyterm biasing, low latency) then
Azure Speech as a live fallback. TTS is Azure Neural now; the open-source voice
is a deferred slot (ADR 0003) added under the ``local`` profile when a plugin is
installed — so ``tts`` currently returns ``("azure",)``.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.config import Settings


@dataclass(frozen=True)
class ProviderPlan:
    """Ordered provider names (primary first) for each stage."""

    stt: tuple[str, ...]
    tts: tuple[str, ...]


def plan_providers(settings: Settings) -> ProviderPlan:
    """Decide the STT/TTS fallback chains from configured keys and profile."""
    stt: list[str] = []
    if settings.deepgram_api_key:
        stt.append("deepgram")
    if settings.azure_speech_key:
        stt.append("azure")

    tts: list[str] = []
    if settings.azure_speech_key:
        tts.append("azure")
    # Open-source TTS fallback is deferred: no OSS TTS plugin is installed yet
    # (ADR 0003). When one is, append "oss" here under the local profile.

    return ProviderPlan(stt=tuple(stt), tts=tuple(tts))
