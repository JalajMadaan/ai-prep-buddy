# ADR 0007: Canonical taxonomy file + broadened scope to full DS/ML/AI interviews

- **Status:** accepted
- **Date:** 2026-12-11
- **Milestone / ticket:** M6-T3 (with a product-scope note the owner raised here)

## Context
M6-T3 maps free-text job posts to skill-map topics. That needs (a) a canonical set
of valid topic ids and (b) an embeddable description per topic for nearest-neighbour
matching. Until now there was **no taxonomy file**: `docs/01 §4` listed a v1 taxonomy
but the only machine-readable source was the topic-id slugs scattered across the
question bank (the voice glossary even says "the slugs ARE the taxonomy"). Terse
slugs (`ret.hybrid_fusion`) embed poorly and aren't authoritative.

Separately, the owner asked to make the product **vast across the whole data
science / ML / AI interview surface** — classical ML, deep learning, computer
vision, time series, statistics & experimentation, SQL/analytics, data engineering,
DSA/programming, product/business — not just the ~70 GenAI-engineering topics the v1
taxonomy covered. The original product one-liner scoped it to "AI/ML/GenAI
engineering interviews"; the owner wants the broader DS/ML/AI landscape.

## Options considered
1. **Derive the taxonomy from question-bank slugs** (status quo). No new file, but
   slugs are terse (bad for embedding), not authoritative, and don't carry the
   broader areas the owner wants.
2. **Canonical `content/taxonomy.yaml`** with `id / area / label / aliases`, used as
   both the valid-id set and the embedding corpus (label + aliases), and broadened
   to the full DS/ML/AI surface. Costs: a file to maintain; `docs/01 §4` and the
   glossary note go partly stale and must be reconciled.
3. **Hard-code the taxonomy in Python.** Easy to import, but mixes content with
   code, is awkward to diff/review as it grows, and non-engineers can't edit it.

## Decision
Take **option 2**: `content/taxonomy.yaml` is the canonical taxonomy — ~128 topics
across 14 areas, broadened well beyond the GenAI core to the full data-science /
ML / AI interview landscape. `app/services/taxonomy.py` loads it (cached) and
exposes the id set, a catalog string for prompts, and the embedding text per topic.

## Consequences
- **Easier:** one authoritative, reviewable, non-engineer-editable source for every
  module that references topics (question bank, skill map, planner, job-post
  mapping); rich `label + aliases` makes embedding NN far more accurate than slugs;
  broadening the product is now a content edit, not a code change.
- **Harder / stale:** `docs/01 §4` is no longer the source of truth — it's updated
  here to name the new areas and point at the file. The voice glossary still
  derives keyterms from the question bank (unchanged); it *may* later read the
  taxonomy file instead. The question bank itself is still GenAI-heavy — the
  broadened topics have **few or no questions yet** (content backfill is follow-on
  work), so the skill map will show many "untested" topics until the bank grows.
- **Product scope:** the one-liner "AI/ML/GenAI engineering" is now too narrow;
  the broader framing (DS/ML/AI interviews with multiple round types, difficulty,
  company/industry and role targeting) is a larger product decision tracked in the
  dimensions proposal — some of it (round taxonomy, industry field, role enum) is
  new work beyond M6-T3 and will land as doc/plan updates and new tickets.
- **Measure / revisit:** the job-post P/R/F1 eval (M6-T3 [YOU-WRITE]) tells us
  whether the taxonomy + aliases are good enough for mapping; grow aliases where
  recall is low. Revisit a per-topic `kind` (knowledge vs skill vs behavioural) if
  the planner needs it.
