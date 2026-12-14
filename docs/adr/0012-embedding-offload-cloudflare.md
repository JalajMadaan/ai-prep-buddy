# ADR 0012: Offload dense embeddings to Cloudflare Workers AI (fit a 512 MB free host)

- **Status:** accepted
- **Date:** 2026-12-12
- **Milestone / ticket:** M7-T6 (deploy)

## Context
The API is live on Render's free tier, but **Study (RAG) OOM-crashes**: loading the
`bge-small` ONNX embedding model *in-process* pushes the app past Render's **512 MB**.
This is a RAM problem, **not** Qdrant (Qdrant is remote and uses none of our RAM).
Research ruled out the obvious escapes: HF Spaces' 16 GB is now gated behind **PRO
($9/mo)** (Docker/Gradio SDKs paid), HF's free Inference API is gone, and free
no-card hosts all cap around **512 MB** (same wall). The owner wants free + no card.

## Options considered
1. **Pay** — HF PRO ($9/mo, 16 GB Docker Space) or a bigger Render instance. Simplest,
   zero code, reranker back on. Rejected for now: not free.
2. **Move to a bigger free host** — none exist card-free at >=1 GB in 2026.
3. **Offload the embedding model off-process** to a free embedding API, so the 512 MB
   box only runs the API. The documented "RAG on a 512 MB server" pattern.
4. **Shrink/avoid the model locally** (smaller model, fewer threads) — still OOMs; the
   base RAG imports + any ONNX model are already near the limit.

## Decision
Take **option 3** with **Cloudflare Workers AI**: it serves `@cf/baai/bge-small-en-v1.5`
— the *exact* model we indexed with (384-dim) — **free, no credit card, 10k calls/day**.
Dense embeddings (both query and batch) route to Cloudflare when `cf_account_id` +
`cf_api_token` are set; otherwise local fastembed (dev/tests unchanged). Because it's
the same model, the **existing Qdrant index stays valid — no re-indexing**. Sparse
(BM25) stays local (lightweight); the cross-encoder reranker stays **off** on the free
tier (a separate ONNX model). Creds are `sync: false` env vars on Render.

## Consequences
- **Easier:** the API fits 512 MB (the ~130 MB ONNX model never loads); stays fully
  free + card-free; Qdrant index unchanged; one small, injectable code seam
  (`_cf_embed_dense`) with local fallback, so local dev and the test suite are
  untouched; 3 unit tests cover it.
- **Harder / limits:** one network hop per query embedding (a sync call that briefly
  blocks the event loop — fine at demo scale; make it async if traffic grows); a new
  free account (Cloudflare) + token; Cloudflare's 10k/day cap (ample for a demo, 429s
  beyond it); the reranker is disabled on the free tier (retrieval falls back to fused
  RRF order). The planner's `embed_dense` path is also offloaded by the same switch.
- **Revisit:** make embedding async; offload the reranker to CF `bge-reranker` to turn
  it back on; or move to a paid RAM tier if usage outgrows the free Cloudflare cap.
