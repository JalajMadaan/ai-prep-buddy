"""Tests for voice provider planning (app/voice/providers.py)."""

from __future__ import annotations

from app.config import Settings
from app.voice.providers import ProviderPlan, plan_providers


def test_both_keys_prefer_deepgram_then_azure() -> None:
    plan = plan_providers(Settings(deepgram_api_key="d", azure_speech_key="a"))
    assert plan.stt == ("deepgram", "azure")  # Deepgram primary, Azure fallback
    assert plan.tts == ("azure",)


def test_deepgram_only_has_no_tts() -> None:
    plan = plan_providers(Settings(deepgram_api_key="d", azure_speech_key=""))
    assert plan.stt == ("deepgram",)
    assert plan.tts == ()  # Azure keys drive TTS; none here


def test_azure_only_serves_both() -> None:
    plan = plan_providers(Settings(deepgram_api_key="", azure_speech_key="a"))
    assert plan.stt == ("azure",)
    assert plan.tts == ("azure",)


def test_no_keys_empty_plan() -> None:
    plan = plan_providers(Settings(deepgram_api_key="", azure_speech_key=""))
    assert plan == ProviderPlan(stt=(), tts=())
