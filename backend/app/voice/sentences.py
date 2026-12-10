"""Streaming sentence aggregation (M5-T2).

The interview engine streams its reply as text chunks (tokens). To keep voice
latency low we send whole *sentences* to TTS as soon as they complete, instead
of waiting for the full turn — the user hears the first sentence while the rest
is still being generated. This buffers chunks and emits a sentence each time a
terminator (``.?!``) is followed by whitespace or end of input.

Pure string handling, no TTS dependency, so it unit-tests directly.
"""

from __future__ import annotations

import re

# A sentence ends at .?! (optionally followed by a quote/bracket) then whitespace.
_BOUNDARY = re.compile(r"(.*?[.!?]['\")\]]?)(\s+)", re.DOTALL)


class SentenceAggregator:
    """Feed streaming text; get back complete sentences as they form."""

    def __init__(self) -> None:
        self._buf = ""

    def push(self, chunk: str) -> list[str]:
        """Add a chunk; return any sentences that completed (possibly none)."""
        self._buf += chunk
        out: list[str] = []
        while True:
            match = _BOUNDARY.match(self._buf)
            if not match:
                break
            sentence = match.group(1).strip()
            if sentence:
                out.append(sentence)
            self._buf = self._buf[match.end() :]
        return out

    def flush(self) -> str | None:
        """Return any trailing text (a final sentence without a terminator), once."""
        tail = self._buf.strip()
        self._buf = ""
        return tail or None


def tts_safe(text: str) -> str:
    """Spell out XML-special characters before sending text to SSML-based TTS.

    Azure Neural TTS wraps text in SSML, so a raw ``<`` (e.g. a question that says
    "Target < 1.2s") produces invalid SSML and a 400. Spelling them out also reads
    more naturally aloud ("less than 1.2s").
    """
    replaced = text.replace("&", " and ").replace("<", " less than ").replace(">", " greater than ")
    return " ".join(replaced.split())  # collapse the doubled spaces we introduced
