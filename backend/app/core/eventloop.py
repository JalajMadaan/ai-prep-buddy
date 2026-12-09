"""Event-loop policy shim.

psycopg's async driver (used by the LangGraph Postgres checkpointer) cannot run
on Windows' default ProactorEventLoop — it needs a SelectorEventLoop. This is a
Windows-dev concern only; on Linux (prod) it is a no-op.
"""

from __future__ import annotations

import asyncio
import sys


def configure_event_loop() -> None:
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
