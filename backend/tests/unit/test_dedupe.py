"""Tests for evals/tools/dedupe.py (eval-vs-training leakage guard).

dedupe lives under evals/ (outside the backend package), so we add it to the
path and inject a fake embedder — no ONNX model download, no network.
"""

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "evals"))

from tools.dedupe import Duplicate, _cosine, find_near_duplicates  # noqa: E402

# A tiny deterministic embedder: map known texts to fixed unit-ish vectors so we
# control exact cosine similarities without any model.
_VECTORS: dict[str, list[float]] = {
    "why divide attention scores by sqrt d_k": [1.0, 0.0, 0.0],
    "why scale attention logits by sqrt of the key dimension": [0.99, 0.1, 0.0],  # paraphrase
    "what is the capital of peru": [0.0, 1.0, 0.0],  # unrelated
}


def _fake_embed(texts: list[str]) -> list[list[float]]:
    return [_VECTORS.get(t, [0.0, 0.0, 1.0]) for t in texts]


def test_cosine_basics() -> None:
    assert _cosine([1.0, 0.0], [1.0, 0.0]) == 1.0
    assert _cosine([1.0, 0.0], [0.0, 1.0]) == 0.0
    assert _cosine([0.0, 0.0], [1.0, 1.0]) == 0.0  # zero vector guarded


def test_paraphrase_is_flagged_as_leakage() -> None:
    eval_texts = ["why divide attention scores by sqrt d_k"]
    train_texts = ["why scale attention logits by sqrt of the key dimension"]
    dups = find_near_duplicates(train_texts, eval_texts, embed_fn=_fake_embed, threshold=0.90)
    assert len(dups) == 1
    assert isinstance(dups[0], Duplicate)
    assert dups[0].index == 0
    assert dups[0].similarity >= 0.90


def test_unrelated_text_is_kept() -> None:
    dups = find_near_duplicates(
        ["what is the capital of peru"],
        ["why divide attention scores by sqrt d_k"],
        embed_fn=_fake_embed,
        threshold=0.90,
    )
    assert dups == []


def test_threshold_is_respected() -> None:
    train = ["why scale attention logits by sqrt of the key dimension"]
    evals = ["why divide attention scores by sqrt d_k"]
    # sim ~0.995; a threshold above that should not flag it.
    assert find_near_duplicates(train, evals, embed_fn=_fake_embed, threshold=0.999) == []
    assert find_near_duplicates(train, evals, embed_fn=_fake_embed, threshold=0.90)


def test_empty_inputs_return_no_duplicates() -> None:
    assert find_near_duplicates([], ["x"], embed_fn=_fake_embed) == []
    assert find_near_duplicates(["x"], [], embed_fn=_fake_embed) == []
    assert find_near_duplicates(["  "], ["x"], embed_fn=_fake_embed) == []
