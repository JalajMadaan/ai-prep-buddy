"""Prometheus metrics (M5-T5): voice latency histograms.

These use the default prometheus_client registry, the same one the API's
``/metrics`` endpoint exposes (via prometheus-fastapi-instrumentator). The voice
worker is a *separate process*, so it observes into its own copy of these and
exposes them on its own port (``voice_metrics_port``); for the in-app dashboard
panel we use the Redis rolling window instead (see ``services/voice_latency``).

Histograms (not gauges) because we care about the *distribution* — p95, the slow
tail users feel — not an instantaneous value. Buckets straddle the 1.5 s target.
"""

from __future__ import annotations

from prometheus_client import Histogram

from app.voice.latency import TurnLatency

# Seconds; buckets chosen around the <1.5 s (now) / <1.2 s (post-M7) targets.
_BUCKETS = (0.1, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0, 5.0)

VOICE_EOU_DELAY = Histogram(
    "voice_eou_delay_seconds", "End of speech to end-of-turn decision", buckets=_BUCKETS
)
VOICE_ENGINE_TTFT = Histogram(
    "voice_engine_ttft_seconds", "Interview engine think-time to first sentence", buckets=_BUCKETS
)
VOICE_TTS_TTFB = Histogram(
    "voice_tts_ttfb_seconds", "TTS time to first audio byte", buckets=_BUCKETS
)
VOICE_RESPONSE_LATENCY = Histogram(
    "voice_response_latency_seconds", "End of speech to first audio out", buckets=_BUCKETS
)


def observe_turn_latency(turn: TurnLatency) -> None:
    """Record one turn's stages into the latency histograms."""
    VOICE_EOU_DELAY.observe(turn.eou_delay)
    VOICE_ENGINE_TTFT.observe(turn.engine_ttft)
    VOICE_TTS_TTFB.observe(turn.tts_ttfb)
    VOICE_RESPONSE_LATENCY.observe(turn.response_latency)
