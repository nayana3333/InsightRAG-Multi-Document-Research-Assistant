"""Dense vector storage: a zero-infrastructure local index and a Qdrant adapter.

Both implement :class:`VectorStore`, so retrieval code never knows which one it
talks to. Stores are incremental: adding or removing one document touches only
that document's chunks instead of re-embedding the whole workspace.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import threading
import uuid
from abc import ABC, abstractmethod
from dataclasses import asdict
from pathlib import Path

import httpx
import numpy as np

from rag.chunking import Chunk
from rag.embeddings import Embeddings
from settings import get_settings

logger = logging.getLogger("insight_rag.vectors")

_QDRANT_NAMESPACE = uuid.UUID("6f1c8b0e-4a7d-4c43-9d0e-1b6f6a1d2c10")


def _unit(vector: list[float] | np.ndarray) -> np.ndarray:
    array = np.asarray(vector, dtype=np.float32)
    norm = float(np.linalg.norm(array))
    return array / norm if norm else array


def _chunk_from_dict(item: dict) -> Chunk:
    return Chunk(
        chunk_id=item["chunk_id"],
        document_id=item["document_id"],
        file_name=item["file_name"],
        page=int(item["page"]),
        text=item["text"],
    )


def _clamp(score: float) -> float:
    return round(max(0.0, min(1.0, float(score))), 4)


class VectorStore(ABC):
    """Storage contract for a single workspace's chunks."""

    @abstractmethod
    def document_ids(self) -> set[str]: ...

    @abstractmethod
    def add(self, chunks: list[Chunk], vectors: list[list[float]]) -> None: ...

    @abstractmethod
    def delete_document(self, document_id: str) -> None: ...

    @abstractmethod
    def search(self, query_vector: list[float], k: int) -> list[tuple[Chunk, float]]:
        """Top-k chunks by cosine similarity (0..1)."""

    @abstractmethod
    def similarities(self, query_vector: list[float], chunk_ids: list[str]) -> dict[str, float]:
        """Cosine similarity of the query against specific stored chunks."""

    @abstractmethod
    def all_chunks(self) -> list[Chunk]: ...

    @abstractmethod
    def drop(self) -> None: ...


class LocalVectorStore(VectorStore):
    """numpy matrix persisted next to a JSON file of chunk metadata."""

    def __init__(self, directory: Path, embeddings: Embeddings):
        self.directory = directory
        self.embeddings = embeddings
        self._write_lock = threading.Lock()
        self._state: tuple[list[Chunk], np.ndarray] = ([], np.zeros((0, embeddings.dimensions), np.float32))
        self._load()

    @property
    def _meta_path(self) -> Path:
        return self.directory / "chunks.json"

    @property
    def _matrix_path(self) -> Path:
        return self.directory / "vectors.npy"

    def _load(self) -> None:
        if not (self._meta_path.is_file() and self._matrix_path.is_file()):
            return
        try:
            meta = json.loads(self._meta_path.read_text(encoding="utf-8"))
            if meta.get("embeddingModel") != self.embeddings.model_id:
                logger.info("Discarding index built with another embedding model: %s", self.directory)
                shutil.rmtree(self.directory, ignore_errors=True)
                return
            chunks = [_chunk_from_dict(item) for item in meta["chunks"]]
            matrix = np.load(self._matrix_path)
            if len(chunks) != len(matrix):
                raise ValueError("chunk and vector counts differ")
            self._state = (chunks, matrix)
        except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
            logger.warning("Corrupt vector index %s (%s); it will be rebuilt.", self.directory, error)
            shutil.rmtree(self.directory, ignore_errors=True)

    def _persist(self, chunks: list[Chunk], matrix: np.ndarray) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        meta_tmp = self._meta_path.with_suffix(".json.tmp")
        matrix_tmp = self.directory / "vectors.tmp.npy"
        meta_tmp.write_text(
            json.dumps({"embeddingModel": self.embeddings.model_id, "chunks": [asdict(c) for c in chunks]}),
            encoding="utf-8",
        )
        np.save(matrix_tmp, matrix)
        os.replace(matrix_tmp, self._matrix_path)
        os.replace(meta_tmp, self._meta_path)

    def document_ids(self) -> set[str]:
        return {chunk.document_id for chunk in self._state[0]}

    def add(self, chunks: list[Chunk], vectors: list[list[float]]) -> None:
        if not chunks:
            return
        new_rows = np.vstack([_unit(vector) for vector in vectors]).astype(np.float32)
        with self._write_lock:
            current_chunks, current_matrix = self._state
            matrix = np.vstack([current_matrix, new_rows]) if len(current_chunks) else new_rows
            merged = [*current_chunks, *chunks]
            self._persist(merged, matrix)
            self._state = (merged, matrix)

    def delete_document(self, document_id: str) -> None:
        with self._write_lock:
            chunks, matrix = self._state
            keep = [index for index, chunk in enumerate(chunks) if chunk.document_id != document_id]
            if len(keep) == len(chunks):
                return
            remaining = [chunks[index] for index in keep]
            remaining_matrix = matrix[keep] if keep else np.zeros((0, matrix.shape[1]), np.float32)
            if remaining:
                self._persist(remaining, remaining_matrix)
            else:
                shutil.rmtree(self.directory, ignore_errors=True)
            self._state = (remaining, remaining_matrix)

    def search(self, query_vector: list[float], k: int) -> list[tuple[Chunk, float]]:
        chunks, matrix = self._state
        if not chunks:
            return []
        scores = matrix @ _unit(query_vector)
        top = np.argsort(-scores)[:k]
        return [(chunks[int(index)], _clamp(scores[index])) for index in top]

    def similarities(self, query_vector: list[float], chunk_ids: list[str]) -> dict[str, float]:
        chunks, matrix = self._state
        positions = {chunk.chunk_id: index for index, chunk in enumerate(chunks)}
        query = _unit(query_vector)
        return {
            chunk_id: _clamp(matrix[positions[chunk_id]] @ query) for chunk_id in chunk_ids if chunk_id in positions
        }

    def all_chunks(self) -> list[Chunk]:
        return list(self._state[0])

    def drop(self) -> None:
        with self._write_lock:
            shutil.rmtree(self.directory, ignore_errors=True)
            self._state = ([], np.zeros((0, self.embeddings.dimensions), np.float32))


class QdrantVectorStore(VectorStore):
    """Thin REST adapter. One collection per workspace."""

    BATCH = 64

    def __init__(self, collection: str, embeddings: Embeddings):
        settings = get_settings()
        self.collection = collection
        self.embeddings = embeddings
        headers = {"api-key": settings.qdrant_api_key} if settings.qdrant_api_key else {}
        self._http = httpx.Client(base_url=settings.qdrant_url, headers=headers, timeout=30)
        self._ensure_collection()

    def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        response = self._http.request(method, path, **kwargs)
        response.raise_for_status()
        return response

    def _ensure_collection(self) -> None:
        response = self._http.get(f"/collections/{self.collection}")
        if response.status_code == 200:
            config = response.json()["result"]["config"]
            same_size = config["params"]["vectors"]["size"] == self.embeddings.dimensions
            same_model = config.get("metadata", {}).get("embeddingModel") == self.embeddings.model_id
            if same_size and same_model:
                return
            logger.info("Recreating Qdrant collection %s for a new embedding model", self.collection)
            self._request("DELETE", f"/collections/{self.collection}")
        elif response.status_code != 404:
            response.raise_for_status()
        self._request(
            "PUT",
            f"/collections/{self.collection}",
            json={
                "vectors": {"size": self.embeddings.dimensions, "distance": "Cosine"},
                "metadata": {"embeddingModel": self.embeddings.model_id},
            },
        )
        self._request(
            "PUT",
            f"/collections/{self.collection}/index",
            json={"field_name": "document_id", "field_schema": "keyword"},
        )

    @staticmethod
    def _point_id(chunk_id: str) -> str:
        return str(uuid.uuid5(_QDRANT_NAMESPACE, chunk_id))

    def _scroll(self, with_payload: bool | list[str]):
        offset = None
        while True:
            body = {"limit": 256, "with_payload": with_payload, "with_vector": False}
            if offset is not None:
                body["offset"] = offset
            result = self._request("POST", f"/collections/{self.collection}/points/scroll", json=body).json()["result"]
            yield from result.get("points", [])
            offset = result.get("next_page_offset")
            if offset is None:
                return

    def document_ids(self) -> set[str]:
        return {point["payload"]["document_id"] for point in self._scroll(["document_id"])}

    def add(self, chunks: list[Chunk], vectors: list[list[float]]) -> None:
        points = [
            {"id": self._point_id(chunk.chunk_id), "vector": _unit(vector).tolist(), "payload": asdict(chunk)}
            for chunk, vector in zip(chunks, vectors)
        ]
        try:
            for start in range(0, len(points), self.BATCH):
                self._request(
                    "PUT",
                    f"/collections/{self.collection}/points?wait=true",
                    json={"points": points[start : start + self.BATCH]},
                )
        except Exception:
            # Never leave a half-indexed document behind.
            for document_id in {chunk.document_id for chunk in chunks}:
                self.delete_document(document_id)
            raise

    def delete_document(self, document_id: str) -> None:
        self._request(
            "POST",
            f"/collections/{self.collection}/points/delete?wait=true",
            json={"filter": {"must": [{"key": "document_id", "match": {"value": document_id}}]}},
        )

    def search(self, query_vector: list[float], k: int) -> list[tuple[Chunk, float]]:
        points = self._request(
            "POST",
            f"/collections/{self.collection}/points/query",
            json={"query": _unit(query_vector).tolist(), "limit": k, "with_payload": True},
        ).json()["result"]["points"]
        return [(_chunk_from_dict(point["payload"]), _clamp(point["score"])) for point in points]

    def similarities(self, query_vector: list[float], chunk_ids: list[str]) -> dict[str, float]:
        if not chunk_ids:
            return {}
        by_point = {self._point_id(chunk_id): chunk_id for chunk_id in chunk_ids}
        points = self._request(
            "POST",
            f"/collections/{self.collection}/points",
            json={"ids": list(by_point), "with_vector": True, "with_payload": False},
        ).json()["result"]
        query = _unit(query_vector)
        return {by_point[str(point["id"])]: _clamp(_unit(point["vector"]) @ query) for point in points}

    def all_chunks(self) -> list[Chunk]:
        return [_chunk_from_dict(point["payload"]) for point in self._scroll(True)]

    def drop(self) -> None:
        response = self._http.delete(f"/collections/{self.collection}")
        if response.status_code not in (200, 404):
            response.raise_for_status()


def open_store(workspace_id: str, embeddings: Embeddings) -> VectorStore:
    settings = get_settings()
    if settings.vector_backend == "qdrant":
        return QdrantVectorStore(workspace_id, embeddings)
    return LocalVectorStore(settings.vector_dir / workspace_id, embeddings)


def delete_vector_index(workspace_id: str) -> None:
    """Removes a workspace's index without needing an embedding model."""
    settings = get_settings()
    if settings.vector_backend == "qdrant":
        headers = {"api-key": settings.qdrant_api_key} if settings.qdrant_api_key else {}
        response = httpx.delete(f"{settings.qdrant_url}/collections/{workspace_id}", headers=headers, timeout=15)
        if response.status_code not in (200, 404):
            response.raise_for_status()
        return
    shutil.rmtree(settings.vector_dir / workspace_id, ignore_errors=True)


def vector_backend() -> str:
    return get_settings().vector_backend
