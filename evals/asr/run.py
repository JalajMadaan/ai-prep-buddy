"""ASR eval runner (M5-T7): corpus WER with vs without keyterm biasing.

Two modes:

- default — load the manifest, compute WER over whatever hypotheses are already
  filled in, and write a markdown report. Fully offline/deterministic.
- ``--transcribe`` — first transcribe each recorded clip with Deepgram twice
  (with and without our keyterm glossary) and write the hypotheses back into the
  manifest. Needs the ``voice`` group + ``DEEPGRAM_API_KEY`` and recorded audio.
  The Deepgram SDK call is version-sensitive — verify it against current docs on
  first run (CLAUDE.md: check a library's current docs before using its API).

Run:  python evals/asr/run.py [--transcribe]
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parents[1]
sys.path.insert(0, str(_HERE))  # local: dataset, wer
sys.path.insert(0, str(_ROOT / "backend"))  # app.voice.glossary for keyterms

from dataset import AsrExample, load_manifest  # noqa: E402
from wer import keyterm_comparison  # noqa: E402

_MANIFEST = _ROOT / "evals" / "datasets" / "asr" / "manifest.jsonl"
_REPORTS = _ROOT / "evals" / "reports"


def _pct(v: float | None) -> str:
    return "n/a" if v is None else f"{v * 100:.1f}%"


def _render(cmp_dict: dict[str, object]) -> str:
    wer_with = cmp_dict["wer_with_keyterms"]
    wer_without = cmp_dict["wer_without_keyterms"]
    imp = cmp_dict["improvement"]
    lines = [
        "# ASR WER report",
        "",
        f"- transcribed with keyterms: {cmp_dict['n_with']}",
        f"- transcribed without keyterms: {cmp_dict['n_without']}",
        f"- WER with keyterms: {_pct(wer_with) if isinstance(wer_with, float | type(None)) else wer_with}",  # noqa: E501
        f"- WER without keyterms: {_pct(wer_without) if isinstance(wer_without, float | type(None)) else wer_without}",  # noqa: E501
        f"- improvement (without - with): {_pct(imp) if isinstance(imp, float | type(None)) else imp}",  # noqa: E501
        "",
        "A positive improvement means keyterm biasing lowered the error rate on",
        "domain jargon - the reason we bias STT.",
    ]
    return "\n".join(lines)


def _transcribe(examples: list[AsrExample]) -> list[AsrExample]:
    """Fill hypotheses by transcribing each clip with Deepgram twice.

    Best-effort and version-sensitive: imports the Deepgram SDK lazily and skips
    a clip (with a message) if its audio is missing or a call fails.
    """
    from app.config import get_settings  # noqa: PLC0415
    from app.voice.glossary import build_keyterms  # noqa: PLC0415

    try:
        from deepgram import DeepgramClient, PrerecordedOptions  # noqa: PLC0415
    except ImportError:
        print("deepgram SDK not installed (install the voice group); skipping --transcribe")
        return examples

    settings = get_settings()
    client = DeepgramClient(settings.deepgram_api_key)
    keyterms = build_keyterms()
    audio_dir = _MANIFEST.parent

    def _one(path: Path, with_keyterms: bool) -> str | None:
        opts = PrerecordedOptions(
            model="nova-3",
            smart_format=True,
            keyterm=keyterms if with_keyterms else None,
        )
        with path.open("rb") as fh:
            source = {"buffer": fh.read()}
        resp = client.listen.rest.v("1").transcribe_file(source, opts)
        return str(resp.results.channels[0].alternatives[0].transcript)

    updated: list[AsrExample] = []
    for ex in examples:
        clip = audio_dir / ex.audio
        if not clip.exists():
            print(f"missing audio, skipping: {ex.id}")
            updated.append(ex)
            continue
        try:
            with_kt = _one(clip, True)
            without_kt = _one(clip, False)
        except Exception as exc:  # noqa: BLE001 - verify SDK/API; don't crash the batch
            print(f"transcription failed for {ex.id}: {exc}")
            updated.append(ex)
            continue
        updated.append(
            AsrExample(
                id=ex.id,
                audio=ex.audio,
                reference=ex.reference,
                domain=ex.domain,
                hyp_with_keyterms=with_kt,
                hyp_without_keyterms=without_kt,
            )
        )
    return updated


def _write_manifest(examples: list[AsrExample], path: Path) -> None:
    rows = []
    for ex in examples:
        row: dict[str, object] = {"id": ex.id, "audio": ex.audio, "reference": ex.reference}
        if ex.domain:
            row["domain"] = ex.domain
        if ex.hyp_with_keyterms is not None:
            row["hyp_with_keyterms"] = ex.hyp_with_keyterms
        if ex.hyp_without_keyterms is not None:
            row["hyp_without_keyterms"] = ex.hyp_without_keyterms
        rows.append(json.dumps(row))
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="ASR WER eval (with/without keyterms)")
    parser.add_argument("--manifest", type=Path, default=_MANIFEST)
    parser.add_argument("--transcribe", action="store_true", help="fill hypotheses via Deepgram")
    args = parser.parse_args()

    examples = load_manifest(args.manifest)
    if args.transcribe:
        examples = _transcribe(examples)
        _write_manifest(examples, args.manifest)

    cmp = keyterm_comparison(
        [e.reference for e in examples],
        [e.hyp_with_keyterms for e in examples],
        [e.hyp_without_keyterms for e in examples],
    )
    report = _render(cmp.as_dict())
    print(report)

    _REPORTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    (_REPORTS / f"asr_wer_{stamp}.md").write_text(report, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
