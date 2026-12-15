# Incident: Study OOM / 502 on the 512 MB tier

**Symptom:** `POST /v1/study/ask` returns 502 or an empty 200, the instance restarts,
memory near the 512 MB cap. (Streaming responses send HTTP 200 before the generator
runs, so an OOM mid-stream can look like "200 with empty body".)

## Root cause (known)
A RAG app's in-process embedding model (fastembed bge-small ONNX ~130 MB +
onnxruntime + base app) exceeds 512 MB. **Qdrant is not the cause** — it's remote and
uses no local RAM. Fix shipped in ADR 0012: dense embeddings run off-box on
**Cloudflare Workers AI** (same model), so the ONNX model never loads here.

## Diagnose
1. Confirm `CF_ACCOUNT_ID` + `CF_API_TOKEN` are set in the environment (embeddings
   offloaded). If missing, the app falls back to the local ONNX model → OOM.
2. Confirm `RERANK_ENABLED=false` and `OMP_NUM_THREADS=1` (free-tier memory levers).
3. Check Cloudflare isn't 429ing (10k calls/day free cap) — a CF failure surfaces as a
   study error, not OOM.

## Mitigate
- Re-set the `CF_*` env vars and redeploy (embeddings off-box → fits 512 MB).
- If over the CF daily cap: wait for reset, or move dense embeddings to a paid tier /
  another provider behind the same `embeddings.py` seam.
- Last resort: scale to a larger RAM instance and re-enable the local model + reranker.

## Verify
- `/readyz` qdrant:true; `POST /v1/study/ask` returns a cited answer with no restart;
  memory stays well under 512 MB.

## Notes
- The reranker (a second ONNX model) stays **off** on the free tier; retrieval falls
  back to fused RRF order. Re-enable on a larger instance or offload to CF bge-reranker.
