"""Tests for voice latency (app/voice/latency.py + services/voice_latency.py)."""

from __future__ import annotations

from typing import Any

import pytest

from app.services.voice_latency import VoiceLatencyStore
from app.voice.latency import (
    TurnLatency,
    TurnLatencyBuilder,
    percentile,
    summarize,
)

# ---------------------------------------------------------------- TurnLatency


def test_response_latency_sums_the_right_stages() -> None:
    tl = TurnLatency(eou_delay=0.2, transcription_delay=0.1, engine_ttft=0.5, tts_ttfb=0.3)
    # transcription_delay overlaps eou and is NOT summed.
    assert tl.response_latency == pytest.approx(1.0)


def test_turn_latency_dict_roundtrip() -> None:
    tl = TurnLatency(eou_delay=0.2, transcription_delay=0.1, engine_ttft=0.5, tts_ttfb=0.3)
    assert TurnLatency.from_dict(tl.to_dict()) == tl


# ----------------------------------------------------------------- percentile


def test_percentile_empty_and_single() -> None:
    assert percentile([], 50) is None
    assert percentile([5.0], 95) == 5.0


def test_percentile_interpolates() -> None:
    vals = [float(i) for i in range(11)]  # 0..10
    assert percentile(vals, 0) == 0.0
    assert percentile(vals, 50) == 5.0
    assert percentile(vals, 100) == 10.0
    assert percentile(vals, 95) == pytest.approx(9.5)  # rank 9.5 → between 9 and 10


# ------------------------------------------------------------------ summarize


def test_summarize_empty() -> None:
    s = summarize([])
    assert s["count"] == 0
    assert s["response_ms"]["p95"] is None
    assert s["meets_target"] is False


def test_summarize_reports_ms_stages_and_target() -> None:
    s = summarize([TurnLatency(eou_delay=0.2, engine_ttft=0.5, tts_ttfb=0.3)], target_seconds=1.5)
    assert s["count"] == 1
    assert s["response_ms"]["p50"] == 1000  # 1.0 s -> 1000 ms
    assert s["stage_mean_ms"]["engine_ttft"] == 500
    assert s["target_ms"] == 1500
    assert s["meets_target"] is True


def test_summarize_flags_over_target() -> None:
    s = summarize([TurnLatency(eou_delay=1.0, engine_ttft=1.0, tts_ttfb=0.5)], target_seconds=1.5)
    assert s["response_ms"]["p95"] == 2500
    assert s["meets_target"] is False


# ---------------------------------------------------------- TurnLatencyBuilder


def test_builder_emits_on_tts_after_eou() -> None:
    b = TurnLatencyBuilder()
    b.add_eou(eou_delay=0.3, transcription_delay=0.1)
    b.add_engine_ttft(0.6)
    tl = b.add_tts_ttfb(0.4)
    assert tl is not None
    assert (tl.eou_delay, tl.engine_ttft, tl.tts_ttfb) == (0.3, 0.6, 0.4)
    assert tl.response_latency == pytest.approx(1.3)


def test_builder_ignores_tts_without_eou_anchor() -> None:
    assert TurnLatencyBuilder().add_tts_ttfb(0.4) is None


def test_builder_second_tts_segment_does_not_reemit() -> None:
    b = TurnLatencyBuilder()
    b.add_eou(eou_delay=0.3)
    assert b.add_tts_ttfb(0.4) is not None
    assert b.add_tts_ttfb(0.2) is None  # partial already cleared -> no anchor


def test_builder_resets_between_turns() -> None:
    b = TurnLatencyBuilder()
    b.add_eou(eou_delay=0.3)
    b.add_engine_ttft(0.5)
    b.add_tts_ttfb(0.4)
    b.add_eou(eou_delay=0.2)
    b.add_engine_ttft(0.3)
    tl2 = b.add_tts_ttfb(0.1)
    assert tl2 is not None
    assert (tl2.eou_delay, tl2.engine_ttft, tl2.tts_ttfb) == (0.2, 0.3, 0.1)


def test_builder_clamps_negative_ttft() -> None:
    b = TurnLatencyBuilder()
    b.add_eou(eou_delay=0.2)
    b.add_engine_ttft(-1.0)  # livekit uses -1 for "no tokens"; clamp to 0
    tl = b.add_tts_ttfb(0.3)
    assert tl is not None and tl.engine_ttft == 0.0


# ---------------------------------------------------- VoiceLatencyStore (fake)


class _FakeRedis:
    """Minimal in-memory stand-in for the redis list ops we use."""

    def __init__(self) -> None:
        self.data: dict[str, list[str]] = {}

    async def lpush(self, name: str, *values: Any) -> int:
        lst = self.data.setdefault(name, [])
        for v in values:
            lst.insert(0, v)  # newest first
        return len(lst)

    async def ltrim(self, name: str, start: int, end: int) -> bool:
        lst = self.data.get(name, [])
        self.data[name] = lst[start : end + 1]
        return True

    async def lrange(self, name: str, start: int, end: int) -> list[str]:
        lst = self.data.get(name, [])
        return lst[start:] if end == -1 else lst[start : end + 1]


async def test_store_records_and_summarizes() -> None:
    store = VoiceLatencyStore(_FakeRedis(), cap=100, target_seconds=1.5)
    await store.record(TurnLatency(eou_delay=0.2, engine_ttft=0.5, tts_ttfb=0.3))  # 1.0 s
    await store.record(TurnLatency(eou_delay=0.3, engine_ttft=0.7, tts_ttfb=0.5))  # 1.5 s
    s = await store.summary()
    assert s["count"] == 2
    assert s["response_ms"]["p50"] is not None
    assert s["meets_target"] is True  # p95 == 1.5 s, at target


async def test_store_caps_the_window() -> None:
    store = VoiceLatencyStore(_FakeRedis(), cap=3, target_seconds=1.5)
    for i in range(5):
        await store.record(TurnLatency(eou_delay=0.1 * i))
    s = await store.summary()
    assert s["count"] == 3  # trimmed to the cap


# --------------------------------------------------------- Prometheus observe


def test_observe_turn_latency_does_not_raise() -> None:
    from app.core.metrics import observe_turn_latency

    observe_turn_latency(TurnLatency(eou_delay=0.1, engine_ttft=0.2, tts_ttfb=0.1))
