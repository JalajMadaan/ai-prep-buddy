"""Unit tests for the LLM BudgetGuard (M7-T3) against a fake Redis."""

from __future__ import annotations

from typing import Any

import pytest

from app.core.errors import BudgetExceededError, QuotaExceededError
from app.llm.budget import BudgetGuard


class _FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, float] = {}
        self.expires: dict[str, int] = {}

    async def get(self, name: str) -> Any:
        v = self.store.get(name)
        return str(v).encode() if v is not None else None

    async def incrbyfloat(self, name: str, amount: float) -> Any:
        self.store[name] = float(self.store.get(name, 0.0)) + amount
        return self.store[name]

    async def incrby(self, name: str, amount: int) -> Any:
        self.store[name] = int(self.store.get(name, 0)) + amount
        return self.store[name]

    async def expire(self, name: str, seconds: int) -> Any:
        self.expires[name] = seconds
        return True


def _guard(**kw: Any) -> BudgetGuard:
    defaults = {"per_user_usd": 10.0, "global_usd": 100.0, "tokens_per_user": 100_000}
    defaults.update(kw)
    return BudgetGuard(_FakeRedis(), **defaults)  # type: ignore[arg-type]


async def test_check_passes_under_all_limits() -> None:
    await _guard().check("u1")  # fresh counters -> no raise


async def test_user_budget_blocks_after_record() -> None:
    g = _guard(per_user_usd=0.5)
    await g.check("u1")
    await g.record("u1", 0.6, 10)  # user spend now 0.6 >= 0.5
    with pytest.raises(BudgetExceededError):
        await g.check("u1")
    assert any(v > 0 for v in g._r.expires.values())  # type: ignore[attr-defined]


async def test_global_budget_is_shared_across_users() -> None:
    g = _guard(global_usd=0.5)
    await g.record("userX", 0.6, 0)  # global now 0.6
    with pytest.raises(BudgetExceededError):
        await g.check("someone_else")  # global cap hits every user


async def test_token_quota_blocks() -> None:
    g = _guard(tokens_per_user=100)
    await g.record("u1", 0.0, 100)
    with pytest.raises(QuotaExceededError):
        await g.check("u1")
