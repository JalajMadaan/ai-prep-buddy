"""Locust load tests for the study and chat-interview routes (M7-T9).

Run (no project dependency needed — uvx fetches locust into an ephemeral env):

    # Web UI (pick users + spawn rate in the browser, then watch charts):
    uvx --from locust locust -f load/locustfile.py --host http://localhost:8000

    # Headless, e.g. 20 users, spawn 2/s, for 2 minutes, CSV report:
    uvx --from locust locust -f load/locustfile.py --host http://localhost:8000 \
        --headless -u 20 -r 2 -t 2m --csv load/report

Point --host at the deployed API to test prod, but keep the numbers LOW there:
the free Render instance is a single 0.1-CPU/512MB box and answers are LLM-bound,
so a handful of concurrent users already saturates it (that's the finding, not a
bug). Auth: with DEV_AUTH=true every request is the shared dev user, so no cookie
is needed. See load/README.md for the capacity note + how to read the results.
"""

from __future__ import annotations

import random
import uuid

from locust import HttpUser, between, task

_QUESTIONS = [
    "What is LoRA and why is it parameter-efficient?",
    "Explain QLoRA's 4-bit quantization.",
    "Why does attention scale by 1/sqrt(d_k)?",
    "What is retrieval-augmented generation?",
    "How does reciprocal rank fusion combine rankings?",
    "What is a cross-encoder reranker?",
    "Explain contrastive learning in CLIP.",
    "What is speculative decoding?",
]
_STYLES = ["concise", "interview", "deep"]


def _drain(response: object) -> None:
    """Consume an SSE body so the timing covers the full streamed answer."""
    # requests already buffered the body into .text; touching it is enough.
    getattr(response, "text", None)


class StudyUser(HttpUser):
    """Hammers POST /v1/study/ask — the RAG read path (retrieve+rerank+LLM)."""

    wait_time = between(1, 3)

    @task
    def ask(self) -> None:
        payload = {"question": random.choice(_QUESTIONS), "style": random.choice(_STYLES)}
        with self.client.post(
            "/v1/study/ask", json=payload, name="POST /v1/study/ask", catch_response=True
        ) as resp:
            if resp.status_code == 200:
                _drain(resp)
                resp.success()
            else:
                resp.failure(f"status {resp.status_code}")


class InterviewUser(HttpUser):
    """Creates one chat interview, then sends turns — the agent step path."""

    wait_time = between(2, 5)

    def on_start(self) -> None:
        self.session_id: str | None = None
        resp = self.client.post(
            "/v1/interviews",
            json={"round": "ml_fundamentals", "persona": "strict", "planned_minutes": 20},
            name="POST /v1/interviews",
        )
        if resp.status_code == 200:
            self.session_id = resp.json().get("session_id")

    @task
    def turn(self) -> None:
        if not self.session_id:
            return
        with self.client.post(
            f"/v1/interviews/{self.session_id}/turns",
            json={"text": "It reduces trainable parameters by learning low-rank update matrices."},
            headers={"Idempotency-Key": str(uuid.uuid4())},
            name="POST /v1/interviews/{id}/turns",
            catch_response=True,
        ) as resp:
            if resp.status_code == 200:
                _drain(resp)
                resp.success()
            else:
                resp.failure(f"status {resp.status_code}")
