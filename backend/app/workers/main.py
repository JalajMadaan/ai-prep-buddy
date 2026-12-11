"""arq worker entrypoint + re-exported enqueue helpers.

Run with ``make worker`` (``arq app.workers.main.WorkerSettings``). Enqueue
helpers live in :mod:`app.workers.enqueue` (importable without the event-loop
policy change below); they're re-exported here for the existing API imports.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import ClassVar

from app.config import get_settings
from app.core.eventloop import configure_event_loop
from app.workers.enqueue import (
    _redis_settings,
    enqueue_parse_resume,
    enqueue_persist_voice_transcript,
    enqueue_score,
)
from app.workers.tasks import parse_resume, persist_voice_transcript, score_session

configure_event_loop()  # psycopg async needs a SelectorEventLoop on Windows

__all__ = [
    "WorkerSettings",
    "enqueue_parse_resume",
    "enqueue_persist_voice_transcript",
    "enqueue_score",
]


class WorkerSettings:
    """arq worker config (discovered by the ``arq`` CLI)."""

    functions: ClassVar[list[Callable[..., object]]] = [
        score_session,
        persist_voice_transcript,
        parse_resume,
    ]
    redis_settings = _redis_settings()
    poll_delay = get_settings().arq_poll_delay_seconds
