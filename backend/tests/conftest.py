"""Pytest bootstrap: set a psycopg-compatible event loop before loops are created."""

from app.core.eventloop import configure_event_loop

configure_event_loop()
