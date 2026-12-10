"""Deterministic sampling (M4-T9).

Online monitoring samples ~N% of sessions into the human review queue. The
decision must be **deterministic per key**, not ``random()``: interview scoring
is idempotent and may re-run, so a second score of the same session must make
the *same* sample decision — otherwise re-scores would keep leaking extra
sessions into the queue. We hash the key to a stable fraction in [0, 1) and
compare to the rate; over many distinct keys the hit rate converges to ``rate``.
"""

from __future__ import annotations

import hashlib

_MAX = 2**64


def sample_fraction(key: str) -> float:
    """Stable fraction in [0, 1) derived from ``key`` (blake2b, first 8 bytes)."""
    digest = hashlib.blake2b(key.encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "big") / _MAX


def should_sample(key: str, rate: float) -> bool:
    """True for ~``rate`` fraction of distinct keys, deterministically per key.

    ``rate <= 0`` never samples; ``rate >= 1`` always samples.
    """
    if rate <= 0.0:
        return False
    if rate >= 1.0:
        return True
    return sample_fraction(key) < rate
