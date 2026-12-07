from __future__ import annotations

import pytest

SECRET = "test-secret-that-is-longer-than-thirty-two-characters"


@pytest.fixture(autouse=True)
def isolated_environment(tmp_path, monkeypatch):
    """Every test gets its own data directory, offline embeddings and a clean process state."""
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AUTH_SECRET", SECRET)
    monkeypatch.setenv("EMBEDDING_BACKEND", "hash")
    monkeypatch.setenv("RERANKER_ENABLED", "false")
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "false")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("LOG_LEVEL", "WARNING")
    for name in ("DATABASE_PATH", "FRONTEND_DIST", "VECTOR_BACKEND", "OPENROUTER_BASE_URL"):
        monkeypatch.delenv(name, raising=False)

    import database
    from dependencies import rate_limiter
    from rag import embeddings, hybrid
    from rag.llm import provider_status
    from services.workspaces import workspaces

    embeddings.reset_embeddings_cache()
    hybrid.reset_reranker()
    workspaces.clear()
    provider_status.reset()
    rate_limiter._events.clear()
    database.initialize_database()
    yield
