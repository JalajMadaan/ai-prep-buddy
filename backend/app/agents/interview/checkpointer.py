"""LangGraph Postgres checkpointer wiring (thread_id = interview session id)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from app.config import get_settings

_setup_done = False


def pg_conn_string() -> str:
    # psycopg (the checkpointer's driver) wants a plain postgresql:// URL.
    return get_settings().database_url.replace("+asyncpg", "")


@asynccontextmanager
async def interview_saver() -> AsyncIterator[Any]:
    """Open a Postgres checkpointer; create its tables once per process."""
    global _setup_done
    async with AsyncPostgresSaver.from_conn_string(pg_conn_string()) as saver:
        if not _setup_done:
            await saver.setup()
            _setup_done = True
        yield saver
