"""Voice interview driver (M5-T2): turn the interview engine into a voice reply step.

The LiveKit agent is a thin transport; the *conversation* is driven here by the
same engine the chat interview uses. Each time the candidate finishes speaking,
``reply()`` runs the engine's assess → decide → say step (via
``interviewer_step``) and returns the interviewer's next line, advancing through
a short question plan. This is the "reply step calls the interview engine, not a
raw LLM" requirement — and it's pure enough to unit-test with a fake LLM.
"""

from __future__ import annotations

import time
from collections.abc import Callable

from app.agents.interview.state import InterviewLLM, PlanItem
from app.evals.interviewer_step import interviewer_step
from app.voice.turn_taking import is_thinking_request

_OPENING = "Hi, thanks for joining. I'll ask a few questions and follow up as we go. Let's start. "
_MOVE_ON = "Thanks. Let's move on. "
_CLOSING = "That's all the questions I had. Thanks — I'll put together your feedback."
_THINKING_ACK = "Sure, take your time."


class VoiceInterviewDriver:
    """Drives a spoken interview over a fixed question plan using the engine."""

    def __init__(
        self,
        llm: InterviewLLM,
        plan: list[PlanItem],
        *,
        planned_minutes: int = 20,
        now_fn: Callable[[], float] = time.time,
    ) -> None:
        if not plan:
            raise ValueError("plan must have at least one question")
        self._llm = llm
        self._plan = plan
        self._idx = 0
        self._q_turns: list[dict[str, str]] = []  # the current question's exchange
        self.transcript: list[dict[str, str]] = []  # full transcript (saved like chat)
        self._planned = planned_minutes
        self._now = now_fn

    @property
    def done(self) -> bool:
        return self._idx >= len(self._plan)

    def _interviewer_says(self, text: str) -> str:
        self.transcript.append({"speaker": "interviewer", "text": text})
        return text

    def opening(self) -> str:
        """The interviewer's first line: greeting + the first question."""
        return self._interviewer_says(_OPENING + self._plan[0]["text"])

    async def reply(self, candidate_text: str) -> str | None:
        """Handle one candidate utterance; return the interviewer's next line.

        Returns ``None`` once the interview is over (nothing left to say).
        """
        if self.done:
            return None
        text = candidate_text.strip()
        # Thinking pause: acknowledge and wait. Don't run the engine or record it
        # as an answer — otherwise "give me a sec" gets scored as a weak response.
        if is_thinking_request(text):
            return _THINKING_ACK
        # Tag the answer with the question it belongs to so the transcript can be
        # scored per question later (scoring groups candidate turns by question_id).
        qid = self._plan[self._idx]["question_id"]
        self._q_turns.append({"speaker": "candidate", "text": text})
        self.transcript.append({"speaker": "candidate", "text": text, "q": qid})

        question = self._plan[self._idx]
        line = await interviewer_step(
            llm=self._llm,
            question=question["text"],
            required_points=question["required_points"],
            turns=self._q_turns,
            planned_minutes=self._planned,
            now_fn=self._now,
        )
        if line:  # follow-up or hint on the same question
            self._q_turns.append({"speaker": "interviewer", "text": line})
            return self._interviewer_says(line)

        # Engine decided to move on: advance to the next question (or wrap up).
        self._idx += 1
        self._q_turns = []
        if self.done:
            return self._interviewer_says(_CLOSING)
        return self._interviewer_says(_MOVE_ON + self._plan[self._idx]["text"])
