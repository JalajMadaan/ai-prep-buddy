# ADR 0009: Study semantic cache as a capped Redis bucket (not a vector DB)

- **Status:** accepted
- **Date:** 2026-12-11
- **Milestone / ticket:** M7-T4

## Context
M7-T4 adds a semantic cache for study answers: a question that's a paraphrase of
one already answered should return the stored answer (cache key = `kb_version +
style + embedding similarity ≥ 0.95`) instead of running retrieve + rerank + LLM.
We already have bge-small embeddings and Qdrant (for the knowledge base). The
question is where the *cache* entries live and how nearest-neighbour lookup runs.

## Options considered
1. **A Qdrant collection for the cache.** Reuses our vector store; real ANN search.
   Cost: a second collection to manage/version, a network hop per lookup, and ANN
   is overkill for a small, short-lived, per-`(kb_version, style)` cache that we
   want to expire and cap cheaply.
2. **A capped Redis list per `(kb_version, style)`** of `{embedding, answer,
   citations, abstained}`, scanned with a pure cosine `best_match` in Python.
   bge-small is 384-dim and the list is capped (500), so a full scan is sub-ms.
   `kb_version` in the key gives instant invalidation on a KB rebuild; a TTL and
   `LTRIM` keep it bounded. Mirrors the `voice_latency` capped-list pattern.
3. **A dedicated semantic-cache library (e.g. GPTCache).** Batteries included, but
   a heavy new dependency + its own storage/config for something we can express in
   ~40 lines against infra we already run.

## Decision
Take **option 2**: the cache is a capped Redis list per `(kb_version, style)` with a
pure cosine `best_match`. Gated by `study_cache_enabled` (needs Redis), injected into
`StudyService` so it's off by default locally/in tests.

## Consequences
- **Easier:** no new store or dependency; `kb_version` keying = free invalidation on
  a KB rebuild; TTL + `LTRIM` bound memory; the matcher is a pure, tested function;
  the cached answer is the *citation-verified* one, so a hit's faithfulness equals
  the original miss's (no separate faithfulness guarantee needed).
- **Harder / limits:** a linear scan per lookup — fine at cap 500 per bucket, but if
  a bucket needed thousands of entries we'd move to Qdrant ANN; cross-bucket reuse
  isn't possible (a `kb_version` bump drops the warm cache, which is the correct,
  safe behaviour). Similarity is a blunt instrument: two genuinely different
  questions that embed close could collide — mitigated by the high 0.95 threshold
  and measured by the eval's cross-group false-hit rate.
- **Measure / revisit:** `study_cache_requests_total{result}` gives the live hit
  rate; `make eval-cache` reports intra-group hit rate and cross-group false-hit
  rate on a paraphrase set. Revisit Qdrant-backed caching if buckets grow large or
  cross-version reuse becomes worthwhile.
