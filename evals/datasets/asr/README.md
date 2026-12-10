# ASR eval dataset (M5-T7)

Measures how well streaming STT (Deepgram) transcribes **AI/ML jargon**, and
whether biasing it with our keyterm glossary (`app/voice/glossary.py`) lowers the
word error rate. This is the thing that decides whether "QLoRA", "HNSW" and
"bge-small" come through correctly in a spoken interview.

## Files
- `manifest.jsonl` — one utterance per line: `id`, `audio` (path relative to this
  dir), `reference` (hand transcript / ground truth), `domain`, and — once
  transcribed — `hyp_with_keyterms` / `hyp_without_keyterms`.
- `audio/` — the recorded clips (`.wav`, mono, 16 kHz). **Not in git** beyond
  this placeholder; record them locally.

## How to build it (target: 100 clips)
1. The seed ships **30 reference sentences** in our own words. Add more lines
   (jargon-heavy, varied domains) until there are ~100. Keep them things a real
   candidate would say; don't copy from interview sites (CLAUDE.md rule).
2. **Record** each `audio/asr-XXXX.wav` reading the `reference` aloud (your own
   voice is fine; vary pace/accent for coverage). Mono 16 kHz.
3. **Transcribe twice** with Deepgram — once with `keyterm=build_keyterms()` and
   once with no keyterms — and write the results into `hyp_with_keyterms` and
   `hyp_without_keyterms` on each row. `evals/asr/run.py --transcribe` automates
   this when the `voice` group + `DEEPGRAM_API_KEY` are set (verify the Deepgram
   SDK call against current docs on first run).
4. **Score**: `make eval-asr` (or `python evals/asr/run.py`) computes corpus WER
   with vs without keyterms and writes a report to `evals/reports/`.

## What "good" looks like
Keyterm biasing should **reduce** WER on these domain terms — a positive
`improvement` (WER_without − WER_with). If it doesn't, the glossary needs the
missing terms, or the terms are being hurt by over-biasing. The gate metric
`asr.wer_with_keyterms` lives in `evals/thresholds.yaml` once we have real audio.
