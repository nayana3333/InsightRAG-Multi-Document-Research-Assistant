"""Environment-driven configuration.

Every tunable lives here so the rest of the code never reads ``os.environ``
directly. ``get_settings()`` builds a fresh frozen snapshot on each call: it is
cheap, and it keeps tests and one-off scripts free to change the environment.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent

# Real environment variables always win over values in a local .env file.
load_dotenv(BASE_DIR / ".env", override=False)


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    try:
        return int(raw) if raw else default
    except ValueError:
        raise RuntimeError(f"{name} must be an integer, got {raw!r}.") from None


def _float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    try:
        return float(raw) if raw else default
    except ValueError:
        raise RuntimeError(f"{name} must be a number, got {raw!r}.") from None


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


def _csv(name: str, default: str) -> list[str]:
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    # Storage
    data_dir: Path
    upload_dir: Path
    vector_dir: Path
    database_path: Path
    frontend_dist: Path | None

    # Authentication
    auth_secret: str
    auth_token_ttl_seconds: int

    # LLM gateway
    openrouter_api_key: str
    openrouter_model: str
    openrouter_base_url: str
    app_url: str
    llm_timeout_seconds: int
    max_history_messages: int
    query_rewrite_enabled: bool

    # Retrieval
    vector_backend: str
    qdrant_url: str
    qdrant_api_key: str
    embedding_backend: str
    embedding_model: str
    fastembed_cache_path: str | None
    reranker_enabled: bool
    reranker_model: str
    warmup_models: bool

    # Limits
    max_file_size_bytes: int
    max_pdf_pages: int
    max_workspace_documents: int
    rate_limit_enabled: bool

    # Caching
    config_cache_ttl_seconds: int
    pipeline_cache_ttl_seconds: int
    pipeline_cache_size: int

    # HTTP
    cors_origins: list[str]

    @classmethod
    def from_env(cls) -> Settings:
        data_dir = Path(os.environ.get("DATA_DIR") or BASE_DIR).resolve()
        dist = Path(os.environ.get("FRONTEND_DIST") or BASE_DIR / "static")
        return cls(
            data_dir=data_dir,
            upload_dir=data_dir / "uploads",
            vector_dir=data_dir / "vector_stores",
            database_path=Path(os.environ.get("DATABASE_PATH") or data_dir / "insightrag.db"),
            frontend_dist=dist if (dist / "index.html").is_file() else None,
            auth_secret=os.environ.get("AUTH_SECRET", ""),
            auth_token_ttl_seconds=_int("AUTH_TOKEN_TTL_HOURS", 24) * 3600,
            openrouter_api_key=os.environ.get("OPENROUTER_API_KEY", ""),
            openrouter_model=os.environ.get("OPENROUTER_MODEL", "openrouter/free"),
            openrouter_base_url=os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/"),
            app_url=os.environ.get("APP_URL", "http://127.0.0.1:5173"),
            llm_timeout_seconds=_int("LLM_TIMEOUT_SECONDS", 120),
            max_history_messages=_int("MAX_HISTORY_MESSAGES", 10),
            query_rewrite_enabled=_bool("QUERY_REWRITE_ENABLED", True),
            vector_backend=os.environ.get("VECTOR_BACKEND", "local").lower(),
            qdrant_url=os.environ.get("QDRANT_URL", "http://127.0.0.1:6333").rstrip("/"),
            qdrant_api_key=os.environ.get("QDRANT_API_KEY", ""),
            embedding_backend=os.environ.get("EMBEDDING_BACKEND", "semantic").lower(),
            embedding_model=os.environ.get("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5"),
            fastembed_cache_path=os.environ.get("FASTEMBED_CACHE_PATH") or None,
            reranker_enabled=_bool("RERANKER_ENABLED", True),
            reranker_model=os.environ.get("RERANKER_MODEL", "Xenova/ms-marco-MiniLM-L-6-v2"),
            warmup_models=_bool("WARMUP_MODELS", False),
            max_file_size_bytes=int(_float("MAX_FILE_SIZE_MB", 15) * 1024 * 1024),
            max_pdf_pages=_int("MAX_PDF_PAGES", 300),
            max_workspace_documents=_int("MAX_WORKSPACE_DOCUMENTS", 20),
            rate_limit_enabled=_bool("RATE_LIMIT_ENABLED", True),
            config_cache_ttl_seconds=_int("CONFIG_CACHE_TTL_SECONDS", 60),
            pipeline_cache_ttl_seconds=_int("PIPELINE_CACHE_TTL_SECONDS", 900),
            pipeline_cache_size=_int("PIPELINE_CACHE_SIZE", 25),
            cors_origins=_csv("CORS_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173"),
        )


def get_settings() -> Settings:
    return Settings.from_env()
