---
title: AI Prep Buddy API
emoji: 🎯
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
---

# AI Prep Buddy — backend API

FastAPI backend (RAG study, quiz, interview, planner) for AI Prep Buddy.
Built from the public repo: https://github.com/JalajMadaan/ai-prep-buddy

Runs on Hugging Face Spaces (free CPU basic, 16 GB RAM) because the RAG
embedding + reranker models need more memory than a 512 MB tier. Data lives in
external free tiers: Neon (Postgres), Upstash (Redis), Qdrant Cloud (vectors).

Secrets (set in Space Settings -> Variables and secrets): `DATABASE_URL`,
`REDIS_URL`, `QDRANT_URL`, `QDRANT_API_KEY`, `GROQ_API_KEY`, and the variable
`CORS_ALLOW_ORIGIN_REGEX`.
