"""Unit tests for managed-Postgres URL normalization (app/db/url.py)."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

from app.db.url import normalize_db_url


def test_local_asyncpg_url_untouched() -> None:
    raw = "postgresql+asyncpg://app:app@localhost:5432/app"
    url, connect_args = normalize_db_url(raw)
    assert url == raw
    assert connect_args == {}


def test_local_plain_scheme_converted_but_no_tls() -> None:
    # localhost gets the asyncpg scheme but NO ssl / cache tweaks (it's local).
    url, connect_args = normalize_db_url("postgresql://app:app@127.0.0.1:5432/app")
    assert url.startswith("postgresql+asyncpg://")
    assert connect_args == {}


def test_neon_pooled_url_is_asyncpg_safe() -> None:
    raw = (
        "postgresql://u:p@ep-x-pooler.c-5.ap-southeast-1.aws.neon.tech/neondb"
        "?sslmode=require&channel_binding=require"
    )
    url, connect_args = normalize_db_url(raw)
    parts = urlsplit(url)
    query = parse_qs(parts.query)

    assert parts.scheme == "postgresql+asyncpg"
    # libpq-only params stripped (asyncpg rejects them)...
    assert "sslmode" not in query
    assert "channel_binding" not in query
    # ...and SQLAlchemy's prepared-statement cache disabled for the pooler.
    assert query["prepared_statement_cache_size"] == ["0"]
    # TLS + asyncpg statement cache handled via connect_args.
    assert connect_args == {"ssl": True, "statement_cache_size": 0}


def test_remote_without_params_still_gets_tls() -> None:
    url, connect_args = normalize_db_url("postgresql://u:p@db.example.com/app")
    assert url.startswith("postgresql+asyncpg://")
    assert connect_args["ssl"] is True
    assert connect_args["statement_cache_size"] == 0


def test_existing_prepared_cache_param_not_duplicated() -> None:
    raw = "postgresql://u:p@db.example.com/app?prepared_statement_cache_size=5"
    url, _ = normalize_db_url(raw)
    query = parse_qs(urlsplit(url).query)
    assert query["prepared_statement_cache_size"] == ["5"]
