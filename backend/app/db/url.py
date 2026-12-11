"""Normalize a Postgres URL for SQLAlchemy's asyncpg driver.

Managed Postgres (Neon, Supabase, ...) hands out libpq-style URLs like
``postgresql://u:p@host/db?sslmode=require&channel_binding=require``, usually via
a PgBouncer *pooler* host. The asyncpg driver we use:

* needs the ``postgresql+asyncpg://`` scheme,
* rejects libpq-only query params (``sslmode``, ``channel_binding``, ...),
* wants TLS via a connect arg (not a URL param), and
* breaks behind a transaction-mode pooler unless prepared-statement caching is
  disabled (both asyncpg's own cache and SQLAlchemy's).

:func:`normalize_db_url` turns such a URL into ``(url, connect_args)`` asyncpg
accepts. Local URLs (``localhost``/already ``+asyncpg``) are left untouched so
dev and tests behave exactly as before.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# Hosts we treat as local (no TLS, no pooler workarounds).
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", ""}
# libpq connection params asyncpg does not accept as query-string args.
_LIBPQ_ONLY = {"sslmode", "channel_binding", "options", "gssencmode"}


def normalize_db_url(raw: str) -> tuple[str, dict[str, Any]]:
    """Return ``(sqlalchemy_url, connect_args)`` for an async engine.

    Idempotent for already-normalized local URLs.
    """
    parts = urlsplit(raw)
    scheme = "postgresql+asyncpg" if parts.scheme in {"postgres", "postgresql"} else parts.scheme

    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if k.lower() not in _LIBPQ_ONLY
    ]
    connect_args: dict[str, Any] = {}

    is_async_pg = scheme == "postgresql+asyncpg"
    is_remote = (parts.hostname or "") not in _LOCAL_HOSTS
    if is_async_pg and is_remote:
        # Managed/remote Postgres: require TLS, and be safe behind a transaction-
        # mode pooler by disabling prepared-statement caching at both layers.
        connect_args["ssl"] = True  # default SSL context: verifies the (valid) cert
        connect_args["statement_cache_size"] = 0  # asyncpg's own cache
        if not any(k.lower() == "prepared_statement_cache_size" for k, _ in query):
            # Consumed by SQLAlchemy's asyncpg dialect (not passed to asyncpg).
            query.append(("prepared_statement_cache_size", "0"))

    url = urlunsplit((scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))
    return url, connect_args
