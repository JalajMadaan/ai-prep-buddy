"""Gateway hardening tests (M7-T3): circuit breaker skip + budget check/record."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import litellm
import pytest

from app.core.context import set_user_id
from app.core.errors import BudgetExceededError
from app.llm.circuit import CircuitBreakerRegistry
from app.llm.gateway import AliasConfig, Gateway


def _resp(content: str) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=3, completion_tokens=5),
    )


def _gateway(**kw: Any) -> Gateway:
    return Gateway(
        aliases={"fast": AliasConfig(models=("primary/model", "fallback/model"), timeout_s=4.0)},
        max_retries=0,
        retry_base_s=0.0,
        retry_max_delay_s=0.0,
        **kw,
    )


async def test_open_breaker_skips_the_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    async def fake_acompletion(**kwargs: Any) -> SimpleNamespace:
        calls.append(kwargs["model"])
        if kwargs["model"] == "primary/model":
            raise RuntimeError("primary down")
        return _resp("from-fallback")

    monkeypatch.setattr(litellm, "acompletion", fake_acompletion)
    monkeypatch.setattr(litellm, "completion_cost", lambda **k: 0.0)

    gw = _gateway(breaker=CircuitBreakerRegistry(threshold=1, cooldown=1000))

    r1 = await gw.complete([{"role": "user", "content": "hi"}], alias="fast")
    assert r1.model == "fallback/model"
    assert "primary/model" in calls  # attempted once, then its breaker opened

    calls.clear()
    r2 = await gw.complete([{"role": "user", "content": "hi"}], alias="fast")
    assert r2.model == "fallback/model"
    assert "primary/model" not in calls  # breaker open -> skipped entirely


class _BudgetStub:
    def __init__(self, *, block: bool = False) -> None:
        self.block = block
        self.recorded: list[tuple[str, float, int]] = []

    async def check(self, user_id: str) -> None:
        if self.block:
            raise BudgetExceededError("over budget")

    async def record(self, user_id: str, cost_usd: float, tokens: int) -> None:
        self.recorded.append((user_id, cost_usd, tokens))


async def test_budget_check_blocks_before_any_model_call(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {"n": 0}

    async def fake_acompletion(**kwargs: Any) -> SimpleNamespace:
        called["n"] += 1
        return _resp("x")

    monkeypatch.setattr(litellm, "acompletion", fake_acompletion)
    set_user_id("u1")
    try:
        gw = _gateway(budget=_BudgetStub(block=True))  # type: ignore[arg-type]
        with pytest.raises(BudgetExceededError):
            await gw.complete([{"role": "user", "content": "hi"}], alias="fast")
        assert called["n"] == 0  # refused up front, no provider hit
    finally:
        set_user_id(None)


async def test_budget_records_cost_and_tokens_after_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(litellm, "acompletion", lambda **k: _resp("ok"))

    async def fake_acompletion(**kwargs: Any) -> SimpleNamespace:
        return _resp("ok")

    monkeypatch.setattr(litellm, "acompletion", fake_acompletion)
    monkeypatch.setattr(litellm, "completion_cost", lambda **k: 0.0004)

    budget = _BudgetStub()
    set_user_id("u1")
    try:
        gw = _gateway(budget=budget)  # type: ignore[arg-type]
        await gw.complete([{"role": "user", "content": "hi"}], alias="fast")
        assert budget.recorded == [("u1", 0.0004, 8)]  # tokens 3 + 5
    finally:
        set_user_id(None)
