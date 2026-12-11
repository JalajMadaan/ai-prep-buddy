"""Async engine, session factory, and the FastAPI session dependency.

The engine owns the connection pool and is created once (cached). Request code
depends on :func:`get_session`, which yields a session scoped to the request.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from functools import lru_cache

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import get_settings
from app.db.url import normalize_db_url


@lru_cache
def get_engine() -> AsyncEngine:
    """Return the process-wide async engine (one connection pool)."""
    settings = get_settings()
    url, connect_args = normalize_db_url(settings.database_url)
    return create_async_engine(
        url,
        pool_pre_ping=True,  # detect dropped connections before handing them out
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        connect_args=connect_args,
    )


@lru_cache
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    """Return the cached session factory bound to the engine."""
    return async_sessionmaker(get_engine(), expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: yield a session, always closed at request end."""
    async with get_sessionmaker()() as session:
        yield session
