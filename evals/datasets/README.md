# Eval datasets

Versioned evaluation data. Each file carries a `dataset_version` (in a header
line for JSONL, or a top-level key for YAML). Full spec: `docs/05_EVALS.md` §2.

## Golden rule: eval data never enters training data

Fine-tuning on an item that also appears in an eval set inflates the metrics and
hides overfitting. Before any training set is built (M8), run it through the
leakage check:

```bash
uv run --project backend python evals/tools/dedupe.py \
    --train training.jsonl --field text --out training.clean.jsonl
```

`tools/dedupe.py` embeds each training text and each eval text with the same
`bge-small` model the retriever uses, and flags any training item whose nearest
eval item has cosine ≥ 0.90 (tunable with `--threshold`). It exits non-zero when
leakage is found and no `--out` is given, so it can gate a pipeline.

## Files

| File | Purpose | Schema (key fields) | Spec |
|---|---|---|---|
| `rag_golden.jsonl` | RAG retrieval + faithfulness | `id, question, answerable, expected_doc_ids, reference_answer, topic_ids, difficulty` | §2.1 |
| `quiz_gen_review.jsonl` | Generated-question quality | `id, kind, question, …, verdict ∈ {valid, ambiguous, wrong_answer, not_in_source, duplicate}` | §2.2 |
| `human_grades.jsonl` | Judge calibration vs humans | `id, session_id, question_id, dimension, transcript_segment, grades{grader→1..5}` | §2.3 |
| `sim_candidates.yaml` | Bot-vs-engine judge stress test | `id, level, flaws[], style, expected{dim→[lo,hi]}, expected_flags[]` | §2.4 |
| `interviewer_scripts.jsonl` | Interviewer behaviour | `id, round, question, required_points[], turns[], expect{intent, must_not[]}` | §2.5 |

## Targets (grow over the project)

- `rag_golden`: 80 answerable + 15 unanswerable at M1 → 200 by M7.
- `human_grades`: **100+ at M4**, split **by session** 50/25/25 (train/dev/test)
  so no session leaks across splits (used by the DSPy judge optimisation, M4-T6).
- `sim_candidates`: ≥ 8 flaw types + a strong and a weak control.
- `interviewer_scripts`: ≥ 20 scripts across all behaviour rules.

## Agreement before trust (M4-T3)

For `human_grades`, always report **human-vs-human** agreement (weighted kappa)
*before* judge-vs-human. If the humans don't agree on a dimension, that's a
rubric problem, not a judge problem.
