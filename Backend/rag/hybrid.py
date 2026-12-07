"""Hybrid retrieval: dense + BM25, weighted Reciprocal Rank Fusion, optional rerank."""

from __future__ import annotations

import logging
import math
import threading
from dataclasses import dataclass, field

from rag.chunking import Chunk
from rag.embeddings import Embeddings, FastEmbedEmbeddings
from rag.lexical import BM25Index
from rag.vector_stores import VectorStore
from settings import get_settings

logger = logging.getLogger("insight_rag.retrieval")

RRF_K = 60
DENSE_WEIGHT = 1.0
LEXICAL_WEIGHT = 1.15  # exact identifiers and terminology deserve a small edge
RERANK_POOL = 12
MIN_CANDIDATES = 20


@dataclass
class Retrieved:
    chunk: Chunk
    relevance: float  # 0..1: cross-encoder probability when reranked, else dense cosine
    signals: dict[str, float] = field(default_factory=dict)


_reranker = None
_reranker_attempted = False
_reranker_lock = threading.Lock()


def _get_reranker():
    """Process-wide cross-encoder, loaded lazily and only once."""
    global _reranker, _reranker_attempted
    with _reranker_lock:
        if _reranker_attempted:
            return _reranker
        _reranker_attempted = True
        try:
            from fastembed.rerank.cross_encoder import TextCrossEncoder

            _reranker = TextCrossEncoder(model_name=get_settings().reranker_model)
        except Exception as error:  # download/ONNX failures vary widely
            logger.warning("Reranker unavailable; continuing with rank fusion only: %s", error)
        return _reranker


def warm_reranker(embeddings: Embeddings) -> None:
    """Loads the cross-encoder ahead of the first query, when it would be used at all."""
    if get_settings().reranker_enabled and isinstance(embeddings, FastEmbedEmbeddings):
        _get_reranker()


def reset_reranker() -> None:
    """Test helper."""
    global _reranker, _reranker_attempted
    with _reranker_lock:
        _reranker, _reranker_attempted = None, False


class HybridRetriever:
    def __init__(self, store: VectorStore, embeddings: Embeddings):
        self.store = store
        self.embeddings = embeddings
        self._lexical = BM25Index(store.all_chunks())

    def refresh(self) -> None:
        """Rebuild the lexical index after chunks were added or removed."""
        self._lexical = BM25Index(self.store.all_chunks())

    def _reranker(self):
        if not get_settings().reranker_enabled:
            return None
        if not isinstance(self.embeddings, FastEmbedEmbeddings):
            return None  # offline fallback mode: do not attempt another model download
        return _get_reranker()

    def search(self, query: str, k: int = 4) -> list[Retrieved]:
        if not self._lexical.chunks:
            return []
        pool = max(MIN_CANDIDATES, k * 5)
        query_vector = self.embeddings.embed_query(query)
        dense = self.store.search(query_vector, pool)
        lexical = self._lexical.search(query, pool)

        fused: dict[str, dict] = {}
        for source, results, weight in (("dense", dense, DENSE_WEIGHT), ("lexical", lexical, LEXICAL_WEIGHT)):
            for rank, (chunk, raw_score) in enumerate(results, start=1):
                entry = fused.setdefault(chunk.chunk_id, {"chunk": chunk, "fusion": 0.0, "signals": {}})
                entry["fusion"] += weight / (RRF_K + rank)
                entry["signals"][source] = round(float(raw_score), 4)
        candidates = sorted(fused.values(), key=lambda entry: entry["fusion"], reverse=True)[:RERANK_POOL]

        # Candidates found only by BM25 have no dense score yet; fetch it so that
        # `relevance` means the same thing for every result.
        missing = [e["chunk"].chunk_id for e in candidates if "dense" not in e["signals"]]
        if missing:
            for chunk_id, score in self.store.similarities(query_vector, missing).items():
                next(e for e in candidates if e["chunk"].chunk_id == chunk_id)["signals"]["dense"] = score

        reranker = self._reranker()
        if reranker and candidates:
            scores = list(reranker.rerank(query, [e["chunk"].text for e in candidates]))
            for entry, score in zip(candidates, scores):
                entry["rerank"] = 1 / (1 + math.exp(-float(score)))
                entry["signals"]["rerank"] = round(entry["rerank"], 4)
            candidates.sort(key=lambda entry: entry["rerank"], reverse=True)

        results = []
        for entry in candidates[:k]:
            relevance = entry.get("rerank", entry["signals"].get("dense", 0.0))
            results.append(
                Retrieved(
                    chunk=entry["chunk"],
                    relevance=round(max(0.0, min(1.0, relevance)), 4),
                    signals=entry["signals"],
                )
            )
        return results
