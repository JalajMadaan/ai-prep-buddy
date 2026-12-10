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

import logging
from collections.abc import AsyncIterable
from typing import Any

from livekit.agents import Agent, AgentSession, JobContext, JobProcess
from livekit.plugins import azure, deepgram, openai, silero

from app.agents.interview.llm import GroqInterviewLLM
from app.config import get_settings
from app.core.logging import get_logger
from app.llm.gateway import Gateway
from app.voice.driver import VoiceInterviewDriver
from app.voice.glossary import build_keyterms
from app.voice.questions import load_voice_plan
from app.voice.sentences import SentenceAggregator, tts_safe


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
    def __init__(self, driver: VoiceInterviewDriver) -> None:
        super().__init__(instructions="You are a technical interviewer for AI/ML engineering roles.")
        self._driver = driver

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
        try:
            line = await self._driver.reply(candidate_text or "")
        except Exception as exc:  # e.g. a transient Groq rate-limit — don't kill the session
            logger.error("voice_reply_failed", error=str(exc))
            yield "Sorry, I hit a brief snag. Could you say that again?"
            return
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
    ~800 ms; doing it here keeps audio/turn handling responsive.
    """
    proc.userdata["vad"] = silero.VAD.load(min_silence_duration=0.6)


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


async def entrypoint(ctx: JobContext) -> None:
    await ctx.connect()
    s = get_settings()
    driver = VoiceInterviewDriver(GroqInterviewLLM(Gateway()), load_voice_plan())
    vad = ctx.proc.userdata.get("vad") or silero.VAD.load(min_silence_duration=0.6)
    session = AgentSession(
        llm=_pipeline_llm(s),
        vad=vad,
        stt=deepgram.STT(keyterm=build_keyterms(), api_key=s.deepgram_api_key),
        tts=azure.TTS(
            voice=s.azure_tts_voice,
            speech_key=s.azure_speech_key,
            speech_region=s.azure_speech_region,
        ),
        # VAD-based turn taking with room to think before a pause ends the turn.
        # Longer min delay = fewer mid-answer commits (each commit = an LLM call,
        # and the free Groq tier is 8k tok/min). The smart turn detector is M5-T4.
        turn_detection="vad",
        min_endpointing_delay=1.5,
        max_endpointing_delay=8.0,
    )
    logger.info("voice_interview_start", room=getattr(ctx.room, "name", "?"))
    await session.start(agent=InterviewVoiceAgent(driver), room=ctx.room)
