"""Voice latency core (M5-T5): measure where the turn-around time goes.

The number that matters for a voice interview is **end of candidate speech →
first audio out**. It decomposes into three measurable stages:

- ``eou_delay`` — end of speech (VAD) → the decision that the turn is over
  (livekit's ``EOUMetrics.end_of_utterance_delay``);
- ``engine_ttft`` — our interview engine's think-time to its first sentence
  (measured inside ``llm_node``, because the engine replaces the LLM so livekit
  emits no ``LLMMetrics`` for it);
- ``tts_ttfb`` — TTS time-to-first-byte (livekit's ``TTSMetrics.ttfb``).

``transcription_delay`` is kept for diagnostics but *not* summed — it overlaps
``eou_delay`` (both start at end of speech), so adding it would double-count.

Everything here is pure (dataclasses, arithmetic) and unit-tested; the livekit
wiring lives in ``voice_agent/agent.py``. ``p50`` vs ``p95`` is the whole point:
the mean hides the slow tail users actually feel, so we report percentiles.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class TurnLatency:
    """One turn's latency breakdown, all in seconds."""

    eou_delay: float = 0.0
    transcription_delay: float = 0.0
    engine_ttft: float = 0.0
    tts_ttfb: float = 0.0

    @property
    def response_latency(self) -> float:
        """End of speech → first audio (the headline figure)."""
        return self.eou_delay + self.engine_ttft + self.tts_ttfb

    def to_dict(self) -> dict[str, float]:
        return {
            "eou_delay": self.eou_delay,
            "transcription_delay": self.transcription_delay,
            "engine_ttft": self.engine_ttft,
            "tts_ttfb": self.tts_ttfb,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TurnLatency:
        return cls(
            eou_delay=float(data.get("eou_delay", 0.0)),
            transcription_delay=float(data.get("transcription_delay", 0.0)),
            engine_ttft=float(data.get("engine_ttft", 0.0)),
            tts_ttfb=float(data.get("tts_ttfb", 0.0)),
        )


def percentile(values: Sequence[float], q: float) -> float | None:
    """Linear-interpolation percentile (``q`` in [0, 100]); ``None`` if empty.

    Uses the same method as numpy's default: rank = (n-1)·q/100, interpolate
    between the two nearest order statistics. Small-N friendly (our window is a
    few hundred turns), no dependency.
    """
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (len(ordered) - 1) * (q / 100.0)
    low = int(rank)
    high = min(low + 1, len(ordered) - 1)
    frac = rank - low
    return ordered[low] + (ordered[high] - ordered[low]) * frac


def _ms(seconds: float | None) -> int | None:
    return round(seconds * 1000) if seconds is not None else None


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def summarize(samples: Sequence[TurnLatency], *, target_seconds: float = 1.5) -> dict[str, Any]:
    """Aggregate turn latencies into the panel payload (times in milliseconds).

    Reports p50/p95/p99 of the headline response latency, the mean of each stage
    (so you can see where the time goes), the count, and whether p95 is within
    ``target_seconds``.
    """
    response = [s.response_latency for s in samples]
    p95 = percentile(response, 95)
    return {
        "count": len(samples),
        "target_ms": _ms(target_seconds),
        "response_ms": {
            "p50": _ms(percentile(response, 50)),
            "p95": _ms(p95),
            "p99": _ms(percentile(response, 99)),
        },
        "stage_mean_ms": {
            "eou_delay": _ms(_mean([s.eou_delay for s in samples])),
            "transcription_delay": _ms(_mean([s.transcription_delay for s in samples])),
            "engine_ttft": _ms(_mean([s.engine_ttft for s in samples])),
            "tts_ttfb": _ms(_mean([s.tts_ttfb for s in samples])),
        },
        "meets_target": (p95 is not None and p95 <= target_seconds),
    }


class TurnLatencyBuilder:
    """Assemble one ``TurnLatency`` from stage signals arriving during a turn.

    A cascaded voice turn is strictly sequential — the agent finishes speaking
    before it listens again — so we don't need to correlate stages by speech id;
    we fill one in-flight turn and emit it when the first audio (TTS TTFB) lands.

    ``add_tts_ttfb`` returns the completed ``TurnLatency`` (and resets) once the
    turn has an ``eou_delay`` anchor; otherwise it returns ``None`` (e.g. a second
    TTS segment of the same turn, whose partial was already emitted and cleared).
    """

    def __init__(self) -> None:
        self._p: dict[str, float] = {}

    def add_eou(self, *, eou_delay: float, transcription_delay: float = 0.0) -> None:
        self._p["eou_delay"] = max(0.0, eou_delay)
        self._p["transcription_delay"] = max(0.0, transcription_delay)

    def add_engine_ttft(self, seconds: float) -> None:
        self._p["engine_ttft"] = max(0.0, seconds)

    def add_tts_ttfb(self, seconds: float) -> TurnLatency | None:
        if "eou_delay" not in self._p:
            return None  # stray/secondary segment with no turn anchor — ignore
        turn = TurnLatency(
            eou_delay=self._p.get("eou_delay", 0.0),
            transcription_delay=self._p.get("transcription_delay", 0.0),
            engine_ttft=self._p.get("engine_ttft", 0.0),
            tts_ttfb=max(0.0, seconds),
        )
        self._p = {}
        return turn
