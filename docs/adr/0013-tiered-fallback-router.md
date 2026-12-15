# ADR 0013: Tiered fallback router for Study (KB → web → model → abstain)

- **Status:** accepted
- **Date:** 2026-12-14
- **Milestone / ticket:** post-M7 (coverage follow-up)

## Context
The knowledge base is small and curated (a handful of docs), but AI/ML/DS is vast.
Ask Study about a topic we haven't written up (e.g. OpenAI CLIP) and it dead-ends
with "This isn't covered in the knowledge base yet." That abstention is *correct*
grounded behaviour — it's the anti-hallucination design — but as a daily learning
tool a flat refusal on every long-tail topic is a poor experience. We want to expand
coverage **without losing the trust guarantee** on topics we *do* have notes for, and
stay on free, no-card infrastructure.

A sharp constraint: on the 512 MB free tier the cross-encoder reranker is **off**, so
the retriever returns RRF-fused scores. RRF scores reflect *rank*, not semantic
distance, so an out-of-KB query still gets a "normal-looking" top score — a numeric
`abstain_threshold` can't reliably detect a miss when rerank is off.

## Options considered
1. **Grow the curated KB only.** Highest answer quality, real citations, no new deps —
   but manual and never complete; every session finds a new gap.
2. **Labelled parametric fallback.** On a miss, answer from the model's own knowledge,
   clearly stamped "not from your notes". Zero new deps, fixes the dead-end today; risk
   is hallucination, mitigated by the label + a conservative prompt.
3. **Web-search fallback.** On a miss, ground on live web results with URL citations.
   Unbounded, current coverage; needs an external search API and web quality varies.
4. **Tiered router combining 2+3+4** behind a confidence ladder (adaptive/agentic RAG).

## Decision
Take **option 4**: `StudyService.ask` is now a **tiered router**. Tier 1 = KB (grounded,
cited — today's path). Tier 2 = **web** (Tavily, free/no-card) when wired. Tier 3 =
**model knowledge** (clearly labelled, no fabricated citations). Tier 4 = honest abstain.
Every tier emits the same event stream plus `meta.source ∈ {kb, web, model, none}` so
the UI badges provenance.

Because a threshold is unreliable with rerank off, the **miss signal is the grounded
model's own judgment**: Tier 1 succeeds only if its answer keeps ≥1 valid citation and
isn't the KB refusal sentinel; otherwise the router falls through. Web search is a
swappable adapter (`WebSearchAdapter` + `TavilyWebSearch`/`NullWebSearch`), and
`build_web_search` returns `None` when the tier is off or unconfigured, so a missing
Tavily key degrades to Tier 3 rather than failing. Only **KB** answers are cached
(web/model answers are live and provenance-specific).

## Consequences
- **Easier:** no more dead-ends — a KB miss still produces a useful, provenance-labelled
  answer; the KB trust guarantee is unchanged (📚 badge, real citations); web is
  opt-in and fails safe; the whole ladder is injectable and unit-tested with fakes.
- **Harder / limits:** Tier 1's safety-net costs one extra LLM call on a miss (the KB
  attempt) before falling through — fine at demo scale. Parametric answers can be wrong
  (labelled, conservative prompt, but caveat emptor). Web adds a network hop + a free
  tier cap (Tavily ~1k/mo) and its own quality variance. Caching no longer stores
  abstains (legacy abstain cache entries are ignored on lookup).
- **Revisit:** restore a calibrated miss threshold once the reranker (or a Cloudflare
  `bge-reranker`) is back on; cache web/model answers with a short TTL if cost warrants;
  add a second web provider behind the same interface; let the user force "notes-only".
