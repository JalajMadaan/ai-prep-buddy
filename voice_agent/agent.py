"""The voice interview agent (M5-T2).

Wires the managed voice pipeline — Silero VAD, Deepgram streaming STT (biased
with our jargon keyterms), Azure Neural TTS, LiveKit turn detection — and drives
the reply with the **shared interview engine** via ``VoiceInterviewDriver``, not
a raw LLM. We override ``Agent.llm_node`` so each candidate turn runs the engine
step; the opening question is spoken in ``on_enter``.

Needs the ``voice`` dependency group + LiveKit/Deepgram/Azure keys in ``.env``.
Run it:  uv run --project backend --group voice python -m voice_agent console
(``console`` = talk on your own mic/speakers; ``dev`` = connect to LiveKit Cloud.)
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import AsyncIterable
from typing import Any

from livekit.agents import Agent, AgentSession, JobContext, JobProcess, stt, tts
from livekit.plugins import azure, deepgram, openai, silero

from app.adapters.monitoring import get_monitor
from app.agents.interview.llm import GroqInterviewLLM
from app.config import Settings, get_settings
from app.core.logging import get_logger
from app.core.metrics import observe_turn_latency
from app.llm.gateway import Gateway
from app.services.voice_latency import VoiceLatencyStore
from app.voice.barge_in import interruption_log_fields, interruption_settings
from app.voice.driver import VoiceInterviewDriver
from app.voice.filler import pick_filler
from app.voice.glossary import build_keyterms
from app.voice.latency import TurnLatency, TurnLatencyBuilder
from app.voice.providers import plan_providers
from app.voice.questions import load_voice_plan
from app.voice.sentences import SentenceAggregator, tts_safe
from app.workers.enqueue import enqueue_persist_voice_transcript


def _session_id_from_room(room_name: str) -> uuid.UUID | None:
    """Recover the interview session id from the room name ``interview-<uuid>``."""
    prefix = "interview-"
    if not room_name.startswith(prefix):
        return None
    try:
        return uuid.UUID(room_name[len(prefix) :])
    except ValueError:
        return None


def _quiet_noisy_loggers() -> None:
    """Silence LiteLLM/httpx DEBUG spam.

    In console mode these log at DEBUG via a synchronous rich handler, which
    floods the terminal AND blocks the agent's audio loop (~130 ms per print).
    We keep our own structlog ``llm_call`` lines (cost/latency) — those are ours.
    """
    for name in ("litellm", "LiteLLM", "httpx", "httpcore", "openai"):
        logging.getLogger(name).setLevel(logging.WARNING)
    try:
        import litellm

        litellm.suppress_debug_info = True
    except Exception:  # pragma: no cover - best effort
        pass


_quiet_noisy_loggers()
logger = get_logger("voice_agent")


class InterviewVoiceAgent(Agent):
    def __init__(
        self,
        driver: VoiceInterviewDriver,
        latency: TurnLatencyBuilder,
        *,
        filler_enabled: bool,
        filler_threshold: float,
    ) -> None:
        super().__init__(instructions="You are a technical interviewer for AI/ML engineering roles.")
        self._driver = driver
        self._latency = latency
        self._filler_enabled = filler_enabled
        self._filler_threshold = filler_threshold
        self._turn_index = 0

    async def on_enter(self) -> None:
        # Open the interview with the first question.
        await self.session.say(tts_safe(self._driver.opening()))

    async def llm_node(
        self, chat_ctx: Any, tools: Any, model_settings: Any
    ) -> AsyncIterable[str]:
        # Reply step: run the engine on the latest candidate utterance, stream
        # the interviewer's line to TTS sentence-by-sentence for lower latency.
        user_msgs = [m for m in chat_ctx.items if getattr(m, "role", None) == "user"]
        candidate_text = user_msgs[-1].text_content if user_msgs else ""
        start = time.perf_counter()
        # Race the engine against the filler threshold: if it's slow to produce
        # the first sentence, speak a short acknowledgement to cover the dead air
        # (shield so the timeout doesn't cancel the in-flight engine call).
        task: asyncio.Task[str | None] = asyncio.ensure_future(
            self._driver.reply(candidate_text or "")
        )
        ttft_recorded = False
        try:
            try:
                line = await asyncio.wait_for(
                    asyncio.shield(task), timeout=self._filler_threshold
                )
            except asyncio.TimeoutError:
                if self._filler_enabled:
                    self._turn_index += 1
                    self._latency.add_engine_ttft(time.perf_counter() - start)
                    ttft_recorded = True
                    yield tts_safe(pick_filler(self._turn_index))
                line = await task
        except Exception as exc:  # e.g. a transient Groq rate-limit — don't kill the session
            logger.error("voice_reply_failed", error=str(exc))
            yield "Sorry, I hit a brief snag. Could you say that again?"
            return
        # Engine think-time to first spoken output: livekit emits no LLMMetrics
        # for a custom llm_node, so we time it ourselves (at the filler if one
        # was said, else now) and feed the latency builder.
        if not ttft_recorded:
            self._latency.add_engine_ttft(time.perf_counter() - start)
        if not line:
            return
        agg = SentenceAggregator()
        for sentence in agg.push(line):
            yield tts_safe(sentence)
        tail = agg.flush()
        if tail:
            yield tts_safe(tail)


def prewarm(proc: JobProcess) -> None:
    """Load Silero VAD on the worker's MAIN thread, before any job runs.

    Loading it inside ``entrypoint`` (the job thread) blocks the async loop
    ~800 ms; doing it here keeps audio/turn handling responsive. Also start the
    worker's Prometheus exposition (once per process) if a port is configured.
    """
    proc.userdata["vad"] = silero.VAD.load(min_silence_duration=0.6)
    port = get_settings().voice_metrics_port
    if port:
        try:
            from prometheus_client import start_http_server

            start_http_server(port)
            logger.info("voice_metrics_exposed", port=port)
        except Exception as exc:  # pragma: no cover - best effort, never block a job
            logger.warning("voice_metrics_expose_failed", error=str(exc))


def _pipeline_llm(settings: Any) -> Any:
    """A real LLM the AgentSession needs to run its reply step.

    The session skips generation entirely when ``llm is None``; our ``llm_node``
    override then never runs. So we give it a Groq-backed LLM to satisfy that,
    but ``llm_node`` ignores it and drives the interview engine instead. (It is
    the fallback only if the engine override ever fails.)
    """
    return openai.LLM(
        model=settings.llm_fast_model.removeprefix("groq/") or "openai/gpt-oss-20b",
        api_key=settings.groq_api_key,
        base_url="https://api.groq.com/openai/v1",
    )


def _build_stt(s: Settings, vad: Any) -> Any:
    """STT with automatic fallback (Deepgram primary -> Azure Speech).

    Both are biased with our jargon glossary (Deepgram ``keyterm``, Azure
    ``phrase_list``). A single provider is returned directly; two or more are
    wrapped in a ``FallbackAdapter`` that retries the next on failure.
    """
    providers: list[Any] = []
    for name in plan_providers(s).stt:
        if name == "deepgram":
            providers.append(deepgram.STT(keyterm=build_keyterms(), api_key=s.deepgram_api_key))
        elif name == "azure":
            providers.append(
                azure.STT(
                    speech_key=s.azure_speech_key,
                    speech_region=s.azure_speech_region,
                    phrase_list=build_keyterms(),
                )
            )
    if not providers:
        raise RuntimeError("no STT provider configured (set DEEPGRAM_API_KEY or AZURE_SPEECH_KEY)")
    if len(providers) == 1:
        return providers[0]
    return stt.FallbackAdapter(providers, vad=vad)


def _build_tts(s: Settings) -> Any:
    """TTS with a fallback chain (Azure Neural now; OSS voice deferred, ADR 0003).

    No open-source TTS plugin is installed, so the chain is Azure-only today. The
    ``FallbackAdapter`` structure is kept so adding an OSS voice under the
    ``local`` profile is a one-line change; ``providers.plan_providers`` decides
    the order.
    """
    providers: list[Any] = []
    for name in plan_providers(s).tts:
        if name == "azure":
            providers.append(
                azure.TTS(
                    voice=s.azure_tts_voice,
                    speech_key=s.azure_speech_key,
                    speech_region=s.azure_speech_region,
                )
            )
    if not providers:
        raise RuntimeError("no TTS provider configured (set AZURE_SPEECH_KEY)")
    if len(providers) == 1:
        return providers[0]
    return tts.FallbackAdapter(providers)


async def entrypoint(ctx: JobContext) -> None:
    await ctx.connect()
    s = get_settings()
    plan = load_voice_plan()
    driver = VoiceInterviewDriver(GroqInterviewLLM(Gateway()), plan)
    vad = ctx.proc.userdata.get("vad") or silero.VAD.load(min_silence_duration=0.6)
    session = AgentSession(
        llm=_pipeline_llm(s),
        vad=vad,
        stt=_build_stt(s, vad),
        tts=_build_tts(s),
        # One unified turn-handling policy. 1.9 replaced the standalone
        # turn_detection=/min_endpointing_delay=/min_interruption_* kwargs with
        # this TurnHandlingOptions dict (plain dict == the TypedDict at runtime).
        # VAD turn-taking with room to think before a pause ends the turn (longer
        # min delay = fewer mid-answer commits, each of which is a Groq call on an
        # 8k tok/min tier). Barge-in is enabled with a word/duration gate so a
        # backchannel ("uh", "yeah") doesn't stop the interviewer. Tunables live
        # in config. The smart turn-detector model is M5-T4.
        turn_handling={
            "turn_detection": "vad",
            "endpointing": {
                "mode": "fixed",
                "min_delay": s.voice_endpointing_min_delay,
                "max_delay": s.voice_endpointing_max_delay,
            },
            "interruption": interruption_settings(
                s.voice_min_interruption_words,
                s.voice_min_interruption_duration,
            ),
        },
    )

    @session.on("speech_created")
    def _log_interruptions(ev: Any) -> None:
        # One log line per interruption. There is no dedicated interruption event,
        # so we attach a done-callback to each interviewer speech; when it finishes
        # we report what was actually spoken before the cut (the framework trims
        # the committed history to the audio that played — that is the trimming).
        def _on_done(handle: Any) -> None:
            fields = interruption_log_fields(handle)
            if fields:
                logger.info("voice_interruption", **fields)

        ev.speech_handle.add_done_callback(_on_done)

    # --- Persist the transcript at end of call so it gets scored ------------
    # The room is interview-<session_id>; at shutdown we hand the plan + the
    # in-memory transcript to an arq job that writes the turns and scores them
    # (DB work stays in the worker, off the agent's event loop).
    room_name = getattr(ctx.room, "name", "?")
    sid = _session_id_from_room(room_name)

    async def _persist_transcript() -> None:
        if sid is None or not driver.transcript:
            return
        try:
            await enqueue_persist_voice_transcript(sid, list(plan), driver.transcript)
            logger.info("voice_transcript_enqueued", room=room_name, turns=len(driver.transcript))
        except Exception as exc:  # telemetry/persistence must never block shutdown
            logger.warning("voice_persist_enqueue_failed", error=str(exc))

    ctx.add_shutdown_callback(_persist_transcript)

    # --- Latency instrumentation (M5-T5) ------------------------------------
    latency = TurnLatencyBuilder()
    monitor = get_monitor(s)
    try:
        store: VoiceLatencyStore | None = VoiceLatencyStore.from_settings(s)
    except Exception as exc:  # pragma: no cover - telemetry must never block the call
        logger.warning("voice_latency_store_unavailable", error=str(exc))
        store = None

    async def _persist(turn: TurnLatency) -> None:
        if store is None:
            return
        try:
            await store.record(turn)
        except Exception as exc:  # telemetry must never break the interview
            logger.warning("voice_latency_record_failed", error=str(exc))

    @session.on("metrics_collected")
    def _on_metrics(ev: Any) -> None:
        # EOU + TTS come from livekit; engine TTFT is fed by llm_node. A turn
        # completes when the first audio (TTS TTFB) lands after an EOU anchor.
        m = ev.metrics
        mtype = getattr(m, "type", "")
        turn: TurnLatency | None = None
        if mtype == "eou_metrics":
            latency.add_eou(
                eou_delay=getattr(m, "end_of_utterance_delay", 0.0),
                transcription_delay=getattr(m, "transcription_delay", 0.0),
            )
        elif mtype == "tts_metrics":
            turn = latency.add_tts_ttfb(getattr(m, "ttfb", 0.0))
        if turn is None:
            return
        observe_turn_latency(turn)
        response_ms = round(turn.response_latency * 1000)
        logger.info(
            "voice_latency",
            room=room_name,
            response_ms=response_ms,
            eou_ms=round(turn.eou_delay * 1000),
            engine_ms=round(turn.engine_ttft * 1000),
            tts_ms=round(turn.tts_ttfb * 1000),
        )
        # PII-safe: only the numeric latency + room name (not transcript text).
        monitor.record_score("voice_response_latency_ms", response_ms, session_id=room_name)
        try:
            asyncio.create_task(_persist(turn))
        except RuntimeError:  # pragma: no cover - no running loop (shouldn't happen)
            pass

    logger.info("voice_interview_start", room=room_name)
    agent = InterviewVoiceAgent(
        driver,
        latency,
        filler_enabled=s.voice_filler_enabled,
        filler_threshold=s.voice_filler_threshold_seconds,
    )
    await session.start(agent=agent, room=ctx.room)
