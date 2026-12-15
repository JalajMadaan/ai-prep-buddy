"""Application settings: one typed place for all environment-driven config.

Follows 12-factor: configuration comes from the environment. Every tunable has
a default here and can be overridden by an env var (or the repo-root ``.env``
file locally). Code reads config through :func:`get_settings`, never ``os.getenv``.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/config.py -> parents[2] is the repo root, where .env lives.
_REPO_ROOT = Path(__file__).resolve().parents[2]

Environment = Literal["local", "staging", "prod"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class Settings(BaseSettings):
    """Typed settings loaded from the environment.

    Field names map case-insensitively to env vars (``app_env`` <- ``APP_ENV``).
    LLM, voice and auth settings are added in their own tickets (M0-T6, M5, M7)
    to avoid carrying config that nothing reads yet.
    """

    model_config = SettingsConfigDict(
        env_file=_REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ---------- App ----------
    app_env: Environment = "local"
    log_level: LogLevel = "INFO"
    eval_mode: bool = False
    dev_auth: bool = True
    public_base_url: str = "http://localhost:8000"
    frontend_url: str = "http://localhost:3000"
    # Extra CORS origins by regex (empty = none). Set in prod to allow any Vercel
    # deployment, e.g. r"https://.*\.vercel\.app", without hardcoding one URL.
    cors_allow_origin_regex: str = ""

    # ---------- Auth (M7-T1) ----------
    # dev_auth=true bypasses login with a fixed local user. For real auth set
    # dev_auth=false and supply the GitHub OAuth app credentials + a jwt_secret.
    github_client_id: str = ""
    github_client_secret: str = ""
    oauth_redirect_uri: str = "http://localhost:8000/v1/auth/callback"
    jwt_secret: str = "dev-insecure-change-me-in-production"  # >=32 bytes; override in prod
    session_cookie_name: str = "session"
    csrf_cookie_name: str = "csrf"
    session_ttl_seconds: int = 7 * 24 * 3600
    oauth_state_ttl_seconds: int = 600
    cookie_secure: bool = False  # true in prod (HTTPS); false for local http
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"

    # ---------- Data ----------
    database_url: str = "postgresql+asyncpg://app:app@localhost:5432/app"
    db_pool_size: int = 5
    db_max_overflow: int = 10
    redis_url: str = "redis://localhost:6379/0"
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str = ""
    blob_backend: Literal["local", "azure"] = "local"
    blob_local_dir: str = "./.data/blobs"
    azure_storage_connection_string: str = ""  # only used when blob_backend="azure"
    blob_container: str = "resumes"  # Azure container / local subdir name

    # ---------- LLM providers and aliases ----------
    gemini_api_key: str = ""
    groq_api_key: str = ""
    # LiteLLM model strings; empty until keys/models are configured. Fallbacks
    # are comma-separated and split in the gateway.
    llm_fast_model: str = ""
    llm_fast_fallbacks: str = ""
    llm_strong_model: str = ""
    llm_strong_fallbacks: str = ""
    llm_judge_model: str = ""
    llm_followup_model: str = ""
    llm_generator_model: str = ""
    llm_timeout_fast_s: float = 4.0
    llm_timeout_strong_s: float = 20.0
    llm_timeout_judge_s: float = 30.0
    llm_max_retries: int = 2
    llm_retry_base_s: float = 0.5
    llm_retry_max_delay_s: float = 8.0

    # ---------- RAG / knowledge base ----------
    kb_version: int = 1
    rag_chunk_size: int = 512
    rag_chunk_overlap: int = 64
    embed_model: str = "BAAI/bge-small-en-v1.5"
    sparse_model: str = "Qdrant/bm25"
    embed_dim: int = 384
    qdrant_collection: str = "kb_chunks"
    retrieve_top_k: int = 30
    rerank_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    rerank_top_n: int = 6
    rerank_enabled: bool = True
    # Abstain when the top rerank score is below this (tuned on the golden set).
    abstain_threshold: float = 0.0

    # ---------- RAG fallback router (tiered coverage) ----------
    # When the KB can't answer, the study router degrades gracefully instead of
    # dead-ending: Tier 2 grounds on live web results (if enabled + key), then
    # Tier 3 answers from the model's own knowledge (clearly labelled), else a
    # final honest "not covered". See ADR 0013.
    parametric_fallback_enabled: bool = True  # Tier 3: model-knowledge answer on a miss
    web_search_enabled: bool = False  # Tier 2: ground on live web results
    web_search_provider: Literal["tavily"] = "tavily"
    tavily_api_key: str = ""
    web_search_timeout_s: float = 8.0
    web_search_top_k: int = 5

    # ---------- Observability ----------
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"
    otel_exporter_otlp_endpoint: str = ""
    # Online quality monitoring (M4-T9).
    review_sample_rate: float = 0.10  # fraction of scored sessions sent to human review
    quality_window_days: int = 7  # window for the dashboard quality panel

    # ---------- Voice (M5) ----------
    # Which STT/TTS stack the agent instantiates (ADR 0002): "managed" = Deepgram
    # + Azure (free tiers, best quality); "local" = open-source fallback.
    voice_profile: Literal["managed", "local"] = "managed"
    livekit_url: str = ""  # wss://<project>.livekit.cloud
    livekit_api_key: str = ""
    livekit_api_secret: str = ""
    livekit_token_ttl_minutes: int = 30  # room-join token lifetime
    deepgram_api_key: str = ""  # streaming STT (M5-T2)
    azure_speech_key: str = ""  # Neural TTS (M5-T2)
    azure_speech_region: str = ""
    azure_tts_voice: str = "en-IN-NeerjaNeural"
    # Turn-taking + barge-in (M5-T3). Endpointing: how long a pause must last
    # before the candidate's turn is considered done (fixed VAD mode for now;
    # the smart turn-detector is M5-T4). Interruption: the candidate must speak
    # at least this many words / this long before the agent stops, so a
    # backchannel ("uh", "yeah") doesn't count as a barge-in.
    voice_endpointing_min_delay: float = 1.5
    voice_endpointing_max_delay: float = 8.0
    voice_min_interruption_words: int = 2
    voice_min_interruption_duration: float = 0.5
    # Latency instrumentation (M5-T5). The worker pushes one sample per turn into
    # a capped Redis list that the dashboard reads; target is the p95 end-of-
    # speech-to-first-audio we aim for now (<1.2s after M7). voice_metrics_port
    # (0 = off) optionally exposes the worker's Prometheus histograms.
    voice_latency_sample_cap: int = 500
    voice_latency_target_seconds: float = 1.5
    voice_metrics_port: int = 0
    # Filler (M5-T6): if the engine takes longer than the threshold to produce
    # its first sentence, speak a short acknowledgement to cover the dead air.
    voice_filler_enabled: bool = True
    voice_filler_threshold_seconds: float = 0.7

    # ---------- Injection defence (M6-T2) ----------
    # The heuristic always runs (free, deterministic). The LLM classifier adds a
    # paraphrase-robust check but costs a call; disable it to extract without it.
    injection_check_enabled: bool = True
    injection_llm_enabled: bool = True

    # ---------- Job-post topic mapping (M6-T3) ----------
    # A skill maps to its nearest taxonomy topic only if cosine >= this threshold;
    # below it the skill is treated as off-taxonomy and dropped. Cap keeps the
    # required_topics list focused on what the role actually emphasises.
    jobpost_topic_match_threshold: float = 0.45
    jobpost_max_topics: int = 12

    # ---------- Readiness / gap analysis (M6-T4) ----------
    # A tested topic at or above this mastery is "strong"; tested-but-below is
    # "weak"; a topic with no skill state is "untested" (counts against readiness).
    readiness_strong_threshold: float = 0.7

    # ---------- Plan generator (M6-T5) ----------
    plan_default_weeks: int = 4
    plan_max_weeks: int = 12
    plan_max_rounds: int = 5  # at most this many distinct mock rounds in a plan

    # ---------- Budgets and quotas ----------
    budget_usd_per_user_day: float = 0.50
    budget_usd_global_day: float = 3.00
    budget_usd_per_eval_run: float = 1.00
    quota_voice_minutes_per_user_day: int = 30
    quota_tokens_per_user_day: int = 200_000  # enforced with user-aware accounting in M7-T3
    rate_limit_per_min: int = 30
    # Limits need Redis; off locally/in tests, on in prod. (M7-T2)
    rate_limit_enabled: bool = False
    quota_enabled: bool = False
    # Gateway hardening (M7-T3). Budgets need Redis -> off locally/in tests.
    budgets_enabled: bool = False
    llm_breaker_threshold: int = 5  # consecutive failures before a model's breaker opens
    llm_breaker_cooldown_s: float = 30.0  # how long it stays open before a half-open trial

    # ---------- Study semantic cache (M7-T4) ----------
    study_cache_enabled: bool = False  # needs Redis; off locally/in tests
    study_cache_similarity_threshold: float = 0.95
    study_cache_max_entries: int = 500  # per (kb_version, style) bucket
    study_cache_ttl_seconds: int = 7 * 24 * 3600

    # ---------- Dense-embedding offload: Cloudflare Workers AI (M7 deploy) ----------
    # When both cf_account_id and cf_api_token are set, DENSE embeddings (query +
    # ingest) are computed by Cloudflare Workers AI (free, same bge-small model)
    # instead of loading the ONNX model in-process -> fits a 512 MB host. Sparse
    # (BM25) stays local (lightweight). Empty -> local fastembed as before.
    cf_account_id: str = ""
    cf_api_token: str = ""
    cf_embed_model: str = "@cf/baai/bge-small-en-v1.5"
    cf_embed_timeout_s: float = 15.0

    # ---------- Background worker / arq (M7-T6) ----------
    # The worker polls Redis for jobs. On a managed Redis with a monthly command
    # budget (e.g. Upstash free), raise this in prod so idle polling doesn't burn
    # the quota; background jobs tolerate a few seconds of extra pickup latency.
    arq_poll_delay_seconds: float = 0.5

    @property
    def is_prod(self) -> bool:
        """True when running in the production environment."""
        return self.app_env == "prod"


@lru_cache
def get_settings() -> Settings:
    """Return the cached Settings instance (the environment is read once)."""
    return Settings()
