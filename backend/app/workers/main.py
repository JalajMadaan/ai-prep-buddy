"""arq worker entrypoint + a helper to enqueue jobs from the API.

Run with ``make worker`` (``arq app.workers.main.WorkerSettings``). The API
enqueues jobs via :func:`enqueue_score`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import ClassVar

from arq import create_pool
from arq.connections import RedisSettings

from app.config import get_settings
from app.core.eventloop import configure_event_loop
from app.workers.tasks import score_session

configure_event_loop()  # psycopg async needs a SelectorEventLoop on Windows


def _redis_settings() -> RedisSettings:
    return RedisSettings.from_dsn(get_settings().redis_url)


async def enqueue_score(session_id: uuid.UUID) -> None:
    """Enqueue a scoring job for a finished interview."""
    pool = await create_pool(_redis_settings())
    try:
        await pool.enqueue_job("score_session", str(session_id))
    finally:
        await pool.aclose()


class WorkerSettings:
    """arq worker config (discovered by the ``arq`` CLI)."""

    functions: ClassVar[list[Callable[..., object]]] = [score_session]
    redis_settings = _redis_settings()
