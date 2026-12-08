"""Embedding backends and the process-wide singleton that serves them."""

from __future__ import annotations

import hashlib
import logging
import math
import re
import threading
from abc import ABC, abstractmethod

from settings import get_settings

logger = logging.getLogger("insight_rag.embeddings")


class Embeddings(ABC):
    """Minimal embedding interface shared by every backend."""

    model_id: str
    dimensions: int

    @abstractmethod
    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    @abstractmethod
    def embed_query(self, text: str) -> list[float]: ...


class HashEmbeddings(Embeddings):
    """Deterministic feature-hashing embeddings.

    Needs no model download, so it keeps development, CI and offline demos
    working. It captures lexical overlap only, not semantics.
    """

    def __init__(self, dimensions: int = 768):
        self.dimensions = dimensions
        self.model_id = f"local-hash-v2-{dimensions}"

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for token in re.findall(r"[a-z0-9]+", text.lower()):
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
            value = int.from_bytes(digest, "big")
            vector[value % self.dimensions] += 1.0 if value & 1 else -1.0
        norm = math.sqrt(sum(component * component for component in vector))
        return [component / norm for component in vector] if norm else vector

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


class FastEmbedEmbeddings(Embeddings):
    """ONNX sentence embeddings (BGE small by default), CPU friendly."""

    def __init__(self, model_name: str, cache_dir: str | None = None):
        from fastembed import TextEmbedding

        self.model_id = model_name
        self._model = TextEmbedding(model_name=model_name, cache_dir=cache_dir)
        self.dimensions = len(next(iter(self._model.query_embed("dimension probe"))))

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [vector.tolist() for vector in self._model.embed(texts, batch_size=32)]

    def embed_query(self, text: str) -> list[float]:
        return next(iter(self._model.query_embed(text))).tolist()


_cache: dict[tuple[str, str], Embeddings] = {}
_lock = threading.Lock()


def get_embeddings() -> Embeddings:
    """Returns the process-wide embedding backend for the current settings.

    Loading an ONNX model takes seconds and hundreds of MB, so it happens once
    per (backend, model) pair instead of once per request or workspace.
    """
    settings = get_settings()
    key = (settings.embedding_backend, settings.embedding_model)
    with _lock:
        cached = _cache.get(key)
        if cached is not None:
            return cached
        if settings.embedding_backend == "hash":
            embeddings: Embeddings = HashEmbeddings()
        else:
            try:
                embeddings = FastEmbedEmbeddings(settings.embedding_model, settings.fastembed_cache_path)
            except Exception as error:  # model download/ONNX runtime failures vary widely
                logger.warning(
                    "Semantic embeddings unavailable (%s); falling back to hash embeddings. "
                    "Retrieval quality will be lexical only.",
                    error,
                )
                embeddings = HashEmbeddings()
        _cache[key] = embeddings
        return embeddings


def reset_embeddings_cache() -> None:
    """Test helper: forget the loaded embedding backends."""
    with _lock:
        _cache.clear()


def embedding_status() -> dict:
    """What the running process is actually using, without triggering a model load."""
    settings = get_settings()
    with _lock:
        loaded = _cache.get((settings.embedding_backend, settings.embedding_model))
    return {
        "requested": settings.embedding_backend,
        "model": loaded.model_id if loaded else None,
        "degraded": isinstance(loaded, HashEmbeddings) and settings.embedding_backend != "hash",
    }
