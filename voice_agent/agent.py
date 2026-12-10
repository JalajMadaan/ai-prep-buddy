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

from collections.abc import AsyncIterable
from typing import Any

from livekit.agents import Agent, AgentSession, JobContext
from livekit.plugins import azure, deepgram, silero

from app.agents.interview.llm import GroqInterviewLLM
from app.config import get_settings
from app.core.logging import get_logger
from app.llm.gateway import Gateway
from app.voice.driver import VoiceInterviewDriver
from app.voice.glossary import build_keyterms
from app.voice.questions import load_voice_plan
from app.voice.sentences import SentenceAggregator

logger = get_logger("voice_agent")


class InterviewVoiceAgent(Agent):
    def __init__(self, driver: VoiceInterviewDriver) -> None:
        super().__init__(instructions="You are a technical interviewer for AI/ML engineering roles.")
        self._driver = driver

    async def on_enter(self) -> None:
        # Open the interview with the first question.
        await self.session.say(self._driver.opening())

    async def llm_node(
        self, chat_ctx: Any, tools: Any, model_settings: Any
    ) -> AsyncIterable[str]:
        # Reply step: run the engine on the latest candidate utterance, stream
        # the interviewer's line to TTS sentence-by-sentence for lower latency.
        user_msgs = [m for m in chat_ctx.items if getattr(m, "role", None) == "user"]
        candidate_text = user_msgs[-1].text_content if user_msgs else ""
        line = await self._driver.reply(candidate_text or "")
        if not line:
            return
        agg = SentenceAggregator()
        for sentence in agg.push(line):
            yield sentence
        tail = agg.flush()
        if tail:
            yield tail


def _turn_detection() -> Any:
    """LiveKit turn-detector model (better endpointing); fall back to VAD."""
    try:
        from livekit.plugins.turn_detector.english import EnglishModel

        return EnglishModel()
    except Exception as exc:  # model files missing / plugin unavailable
        logger.warning("turn_detector_unavailable_fallback_vad", error=str(exc))
        return "vad"


async def entrypoint(ctx: JobContext) -> None:
    await ctx.connect()
    s = get_settings()
    driver = VoiceInterviewDriver(GroqInterviewLLM(Gateway()), load_voice_plan())
    session = AgentSession(
        vad=silero.VAD.load(min_silence_duration=0.6),  # a little patience for thinking pauses
        stt=deepgram.STT(keyterm=build_keyterms(), api_key=s.deepgram_api_key),
        tts=azure.TTS(
            voice=s.azure_tts_voice,
            speech_key=s.azure_speech_key,
            speech_region=s.azure_speech_region,
        ),
        turn_detection=_turn_detection(),
    )
    logger.info("voice_interview_start", room=getattr(ctx.room, "name", "?"))
    await session.start(agent=InterviewVoiceAgent(driver), room=ctx.room)
