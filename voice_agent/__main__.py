"""`python -m voice_agent dev` — run the LiveKit agent worker.

Puts ``backend/`` on the path so the worker imports the shared ``app`` code,
then hands off to the LiveKit Agents CLI. If the ``voice`` dependency group
isn't installed, it prints how to install it rather than a bare ImportError.
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "backend"))


def main() -> int:
    try:
        from livekit.agents import WorkerOptions, cli  # type: ignore[import-not-found]
    except ImportError:
        print(
            "livekit-agents is not installed. Install the voice extras:\n"
            "  uv sync --project backend --group voice\n"
            "then rerun:  uv run --project backend --group voice python -m voice_agent dev",
            file=sys.stderr,
        )
        return 1

    from voice_agent.agent import entrypoint, prewarm

    cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint, prewarm_fnc=prewarm))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
