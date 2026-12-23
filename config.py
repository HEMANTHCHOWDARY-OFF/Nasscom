"""Centralized application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _clean_env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


def _float_env(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw.strip())
    except ValueError:
        return default


@dataclass(frozen=True)
class Config:
    base_dir: Path
    flask_env: str
    secret_key: str
    host: str
    port: int
    max_upload_mb: int
    max_content_length: int

    storage_backend_setting: str
    supabase_url: str
    supabase_anon_key: str
    supabase_service_role_key: str
    supabase_storage_bucket: str

    local_data_dir: Path
    local_db_path: Path
    local_upload_dir: Path

    llm_provider_setting: str
    llm_timeout_seconds: int
    llm_temperature: float

    groq_api_key: str
    groq_model: str
    groq_base_url: str

    gemini_api_key: str
    gemini_model: str
    gemini_base_url: str

    embedding_provider_setting: str
    embedding_dim: int
    gemini_embedding_model: str
    local_embedding_model: str

    chunk_size_words: int
    chunk_overlap_words: int
    rag_top_k: int
    rag_min_similarity: float

    @property
    def supabase_configured(self) -> bool:
        return bool(self.supabase_url and self.supabase_anon_key)

    @property
    def active_storage_backend(self) -> str:
        setting = self.storage_backend_setting.lower()
        if setting == "supabase":
            return "supabase" if self.supabase_configured else "local"
        if setting == "local":
            return "local"
        return "supabase" if self.supabase_configured else "local"

    @property
    def active_llm_provider(self) -> str:
        setting = self.llm_provider_setting.lower()
        if setting == "groq" and self.groq_api_key:
            return "groq"
        if setting == "gemini" and self.gemini_api_key:
            return "gemini"
        if setting == "auto":
            if self.groq_api_key:
                return "groq"
            if self.gemini_api_key:
                return "gemini"
        return "extractive"

    @property
    def active_embedding_provider(self) -> str:
        setting = self.embedding_provider_setting.lower()
        if setting == "gemini" and self.gemini_api_key:
            return "gemini"
        if setting in {"local", "sentence_transformers", "sentence-transformers"}:
            return "local"
        if setting == "hashing":
            return "hashing"
        if self.gemini_api_key:
            return "gemini"
        return "hashing"

    @property
    def active_llm_model(self) -> str:
        provider = self.active_llm_provider
        if provider == "groq":
            return self.groq_model
        if provider == "gemini":
            return self.gemini_model
        return "extractive-fallback"

    @property
    def is_production(self) -> bool:
        return self.flask_env.lower() == "production"


def load_config(overrides: dict | None = None) -> Config:
    on_vercel = bool(os.getenv("VERCEL"))
    default_data_dir = "/tmp/cadence_data" if on_vercel else "data"
    data_dir = Path(_clean_env("LOCAL_DATA_DIR", default_data_dir))
    if not data_dir.is_absolute():
        data_dir = (Path("/tmp") / data_dir) if on_vercel else (BASE_DIR / data_dir)

    db_path = Path(_clean_env("LOCAL_DB_PATH", str(data_dir / "cadence.db")))
    if not db_path.is_absolute():
        db_path = (Path("/tmp") / db_path) if on_vercel else (BASE_DIR / db_path)

    upload_dir = Path(_clean_env("LOCAL_UPLOAD_DIR", str(data_dir / "uploads")))
    if not upload_dir.is_absolute():
        upload_dir = (Path("/tmp") / upload_dir) if on_vercel else (BASE_DIR / upload_dir)

    max_upload_mb = max(1, _int_env("MAX_UPLOAD_MB", 15))
    flask_env = _clean_env("FLASK_ENV", "development")
    secret_key = _clean_env("SECRET_KEY", "")
    if not secret_key:
        secret_key = "dev-cadence-change-me-in-production"

    cfg = Config(
        base_dir=BASE_DIR,
        flask_env=flask_env,
        secret_key=secret_key,
        host=_clean_env("HOST", "127.0.0.1"),
        port=_int_env("PORT", 5000),
        max_upload_mb=max_upload_mb,
        max_content_length=(max_upload_mb + 2) * 1024 * 1024,
        storage_backend_setting=_clean_env("STORAGE_BACKEND", "auto"),
        supabase_url=(_clean_env("SUPABASE_URL") or _clean_env("NEXT_PUBLIC_SUPABASE_URL")).rstrip("/"),
        supabase_anon_key=(
            _clean_env("SUPABASE_ANON_KEY")
            or _clean_env("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY")
            or _clean_env("NEXT_PUBLIC_SUPABASE_ANON_KEY")
        ),
        supabase_service_role_key=_clean_env("SUPABASE_SERVICE_ROLE_KEY"),
        supabase_storage_bucket=_clean_env("SUPABASE_STORAGE_BUCKET", "study-materials"),
        local_data_dir=data_dir,
        local_db_path=db_path,
        local_upload_dir=upload_dir,
        llm_provider_setting=_clean_env("LLM_PROVIDER", "auto"),
        llm_timeout_seconds=max(10, _int_env("LLM_TIMEOUT_SECONDS", 45)),
        llm_temperature=min(1.0, max(0.0, _float_env("LLM_TEMPERATURE", 0.3))),
        groq_api_key=_clean_env("GROQ_API_KEY"),
        groq_model=_clean_env("GROQ_MODEL", "llama-3.3-70b-versatile"),
        groq_base_url=_clean_env("GROQ_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/"),
        gemini_api_key=_clean_env("GEMINI_API_KEY"),
        gemini_model=_clean_env("GEMINI_MODEL", "gemini-2.5-flash"),
        gemini_base_url=_clean_env(
            "GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta"
        ).rstrip("/"),
        embedding_provider_setting=_clean_env("EMBEDDING_PROVIDER", "auto"),
        embedding_dim=max(64, _int_env("EMBEDDING_DIM", 768)),
        gemini_embedding_model=_clean_env("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001"),
        local_embedding_model=_clean_env("LOCAL_EMBEDDING_MODEL", "all-MiniLM-L6-v2"),
        chunk_size_words=max(80, _int_env("CHUNK_SIZE_WORDS", 220)),
        chunk_overlap_words=max(15, _int_env("CHUNK_OVERLAP_WORDS", 45)),
        rag_top_k=max(1, _int_env("RAG_TOP_K", 6)),
        rag_min_similarity=_float_env("RAG_MIN_SIMILARITY", 0.05),
    )

    if overrides:
        cfg_dict = cfg.__dict__.copy()
        cfg_dict.update(overrides)
        cfg = Config(**cfg_dict)

    return cfg
