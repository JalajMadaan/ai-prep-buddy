"""Tests for interview-mode turn-taking (app/voice/turn_taking.py)."""

from __future__ import annotations

import pytest

from app.voice.turn_taking import TurnEvent, false_interruption_rate, is_thinking_request


@pytest.mark.parametrize(
    "text",
    [
        "give me a moment",
        "Give me a sec.",
        "umm, let me think",
        "hold on",
        "Can I have a moment?",
        "   one second   ",
        "I need a moment here",
    ],
)
def test_is_thinking_request_true_for_short_requests(text: str) -> None:
    assert is_thinking_request(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "The answer is to use a write-through cache.",
        # trigger phrase buried in a real, long answer must NOT count
        "let me think of it as a write-through cache that fronts the database layer",
        "I would shard by tenant id and replicate across zones",
    ],
)
def test_is_thinking_request_false_for_answers_and_empty(text: str) -> None:
    assert is_thinking_request(text) is False


def test_no_agent_responses_returns_zero() -> None:
    # Only candidate turns, or an opening agent turn with no candidate before it.
    turns = [
        TurnEvent("agent", 0.0, 3.0),  # opening: no candidate precedes it
        TurnEvent("candidate", 4.0, 9.0),
    ]
    assert false_interruption_rate(turns) == 0.0
    assert false_interruption_rate([]) == 0.0


def test_clean_response_is_not_false() -> None:
    # Candidate finishes, 2.0 s of silence (>= 1.5), agent responds, end of session.
    turns = [
        TurnEvent("candidate", 0.0, 5.0),
        TurnEvent("agent", 7.0, 9.0),
    ]
    assert false_interruption_rate(turns) == 0.0


def test_short_pause_with_resume_is_false() -> None:
    # Gap 0.8 s (< 1.5) and the candidate resumes right after -> false interruption.
    turns = [
        TurnEvent("candidate", 0.0, 5.0),
        TurnEvent("agent", 5.8, 7.0),
        TurnEvent("candidate", 7.2, 10.0),
    ]
    assert false_interruption_rate(turns) == 1.0


def test_overlap_counts_as_false_when_candidate_resumes() -> None:
    # Agent starts before the candidate even finished (gap = -0.5) -> false.
    turns = [
        TurnEvent("candidate", 0.0, 5.0),
        TurnEvent("agent", 4.5, 6.0),
        TurnEvent("candidate", 6.1, 8.0),
    ]
    assert false_interruption_rate(turns) == 1.0


def test_short_pause_without_resume_is_not_false() -> None:
    # Snappy response (gap 0.8 < 1.5) but the candidate does NOT resume -> fine.
    turns = [
        TurnEvent("candidate", 0.0, 5.0),
        TurnEvent("agent", 5.8, 7.0),
    ]
    assert false_interruption_rate(turns) == 0.0


def test_mixed_session_one_of_two_is_false() -> None:
    turns = [
        TurnEvent("candidate", 0.0, 5.0),
        TurnEvent("agent", 5.5, 7.0),  # gap 0.5 < 1.5, resumes next -> FALSE
        TurnEvent("candidate", 7.3, 12.0),
        TurnEvent("agent", 14.0, 16.0),  # gap 2.0 >= 1.5 -> not false
        TurnEvent("candidate", 16.5, 20.0),
    ]
    assert false_interruption_rate(turns) == 0.5


def test_agent_turn_following_agent_is_not_a_response() -> None:
    # The second agent turn's predecessor is the agent, so it isn't counted as a
    # response to the candidate (denominator excludes it).
    turns = [
        TurnEvent("candidate", 0.0, 5.0),
        TurnEvent("agent", 7.0, 9.0),  # clean response (gap 2.0), no resume
        TurnEvent("agent", 9.1, 10.0),  # follows agent -> ignored entirely
    ]
    assert false_interruption_rate(turns) == 0.0


def test_pause_threshold_is_configurable() -> None:
    # Gap 1.0 s with resume: false under the default 1.5, fine under a 0.5 bar.
    turns = [
        TurnEvent("candidate", 0.0, 5.0),
        TurnEvent("agent", 6.0, 7.0),
        TurnEvent("candidate", 7.2, 10.0),
    ]
    assert false_interruption_rate(turns) == 1.0
    assert false_interruption_rate(turns, pause_threshold=0.5) == 0.0
