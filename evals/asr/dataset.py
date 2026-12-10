"""ASR dataset manifest (M5-T7).

A JSONL manifest in ``evals/datasets/asr/manifest.jsonl``: one jargon-heavy
utterance per line with a hand transcript (``reference``) and the path to its
recorded audio. Once a clip is transcribed by Deepgram twice — with and without
the keyterm glossary — the resulting text is stored back on the row
(``hyp_with_keyterms`` / ``hyp_without_keyterms``) so the WER delta can be
computed offline and re-run deterministically.

Pure parsing, no audio or ASR dependency, so it unit-tests directly.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AsrExample:
    id: str
    audio: str  # path relative to the manifest's directory
    reference: str  # the hand transcript (ground truth)
    domain: str = ""
    hyp_with_keyterms: str | None = None
    hyp_without_keyterms: str | None = None


def parse_examples(lines: Iterable[str]) -> list[AsrExample]:
    """Parse JSONL lines (ignoring blanks and ``#`` comments) into examples."""
    examples: list[AsrExample] = []
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        d = json.loads(line)
        examples.append(
            AsrExample(
                id=d["id"],
                audio=d["audio"],
                reference=d["reference"],
                domain=d.get("domain", ""),
                hyp_with_keyterms=d.get("hyp_with_keyterms"),
                hyp_without_keyterms=d.get("hyp_without_keyterms"),
            )
        )
    return examples


def load_manifest(path: Path) -> list[AsrExample]:
    """Load the manifest at ``path``."""
    return parse_examples(path.read_text(encoding="utf-8").splitlines())
