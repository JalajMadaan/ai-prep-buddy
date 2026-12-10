"""Injection guard (M6-T2): a layered verdict over untrusted uploaded text.

Combines the fast deterministic heuristic (:func:`app.core.injection.scan_for_injection`)
with an optional LLM classifier. The heuristic is free and always runs; the LLM
check catches paraphrases the regex misses and runs only when a gateway is given
(the worker) — unit tests pass a fake gateway or skip the LLM leg entirely.

The guard does **not** block extraction. Framing (``wrap_untrusted``) is the real
defence; the guard produces telemetry so detections are logged and can inform
downstream (planner/scorer) later. A fine-tuned classifier replaces the LLM leg
in a future ticket, behind this same interface.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from pydantic import BaseModel

from app.core.injection import scan_for_injection, wrap_untrusted
from app.core.logging import get_logger
from app.llm.gateway import Gateway
from app.prompts.registry import render_prompt

logger = get_logger("services.injection")


class _InjectionCheck(BaseModel):
    """Structured output of the LLM injection classifier."""

    injected: bool = False
    reason: str = ""


@dataclass(frozen=True)
class InjectionVerdict:
    """The combined result of the heuristic and (optional) LLM checks."""

    detected: bool
    reasons: list[str] = field(default_factory=list)
    source: str = "none"  # "heuristic" | "llm" | "both" | "none"


class InjectionGuard:
    """Run the heuristic and, when configured, the LLM classifier over text."""

    def __init__(self, gateway: Gateway | None = None, *, use_llm: bool = True) -> None:
        self._gateway = gateway
        self._use_llm = use_llm

    async def check(self, text: str) -> InjectionVerdict:
        """Scan ``text`` for injection attempts; never raises on the LLM leg."""
        heuristic = scan_for_injection(text)
        llm_reasons: list[str] = []

        if self._use_llm and self._gateway is not None and text.strip():
            try:
                prompt = render_prompt("injection_check", 1, document=wrap_untrusted(text))
                verdict = await self._gateway.structured(
                    [{"role": "user", "content": prompt}], _InjectionCheck, alias="fast"
                )
                if verdict.injected:
                    llm_reasons.append(f"llm:{verdict.reason[:120]}" if verdict.reason else "llm")
            except Exception as exc:  # classifier failure must not break the pipeline
                logger.warning("injection_check_failed", error=str(exc))

        reasons = [*(f"heuristic:{r}" for r in heuristic), *llm_reasons]
        if heuristic and llm_reasons:
            source = "both"
        elif heuristic:
            source = "heuristic"
        elif llm_reasons:
            source = "llm"
        else:
            source = "none"
        return InjectionVerdict(detected=bool(reasons), reasons=reasons, source=source)
