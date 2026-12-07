"""Workspace lifecycle: documents, indexes and the pipeline cache.

Every mutation of a workspace runs under that workspace's lock, and the vector
index is always changed *before* the database row, so a failure leaves at worst
an index that :meth:`RAGPipeline.sync` repairs on the next cache miss.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from pathlib import Path

from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool
from pypdf.errors import PyPdfError

import database
import observability
from cache import TTLCache
from rag.chunking import NoExtractableTextError
from rag.pipeline import RAGPipeline
from rag.vector_stores import delete_vector_index
from services.pdf import ValidatedPdf
from settings import get_settings

logger = logging.getLogger("insight_rag.workspaces")


class WorkspaceService:
    def __init__(self) -> None:
        self._locks: dict[str, asyncio.Lock] = {}
        self._pipelines: TTLCache[RAGPipeline] = TTLCache()

    # ------------------------------------------------------------------ internals

    def _lock(self, chat_id: str) -> asyncio.Lock:
        return self._locks.setdefault(chat_id, asyncio.Lock())

    def _forget(self, chat_id: str) -> None:
        self._pipelines.invalidate(chat_id)
        self._locks.pop(chat_id, None)

    def clear(self) -> None:
        """Test helper."""
        self._pipelines.clear()
        self._locks.clear()

    @staticmethod
    def _path(stored_name: str) -> Path:
        return get_settings().upload_dir / stored_name

    def _index_documents(self, documents: list[dict]) -> list[dict]:
        return [
            {"id": d["id"], "fileName": d["fileName"], "filePath": str(self._path(d["storedName"]))} for d in documents
        ]

    def _cache(self, chat_id: str, pipeline: RAGPipeline) -> None:
        settings = get_settings()
        self._pipelines.put(chat_id, pipeline, settings.pipeline_cache_ttl_seconds, settings.pipeline_cache_size)

    async def _open_pipeline(self, owner_id: str, chat_id: str) -> RAGPipeline:
        """Returns the cached pipeline or builds one and syncs it to the database. Caller holds the lock."""
        cached = self._pipelines.get(chat_id)
        if cached is not None:
            observability.PIPELINE_CACHE_RESULT.labels(result="hit").inc()
            return cached
        observability.PIPELINE_CACHE_RESULT.labels(result="miss").inc()

        def build() -> RAGPipeline:
            pipeline = RAGPipeline.open(chat_id)
            pipeline.sync(self._index_documents(database.list_documents(owner_id, chat_id)))
            return pipeline

        pipeline = await run_in_threadpool(build)
        self._cache(chat_id, pipeline)
        return pipeline

    # ----------------------------------------------------------------- public API

    async def pipeline_for(self, owner_id: str, chat_id: str) -> RAGPipeline:
        async with self._lock(chat_id):
            return await self._open_pipeline(owner_id, chat_id)

    async def create(self, owner_id: str, upload: ValidatedPdf) -> dict:
        chat_id = f"chat_{uuid.uuid4().hex}"
        document_id = f"doc_{uuid.uuid4().hex}"
        stored_name = f"{document_id}.pdf"
        path = self._path(stored_name)
        path.parent.mkdir(parents=True, exist_ok=True)
        pipeline: RAGPipeline | None = None
        try:
            path.write_bytes(upload.contents)
            pipeline = await run_in_threadpool(RAGPipeline.open, chat_id)
            await run_in_threadpool(pipeline.add_document, document_id, path, upload.file_name)
            database.create_workspace(owner_id, chat_id, upload.file_name)
            database.create_document(
                owner_id,
                chat_id,
                document_id,
                upload.file_name,
                stored_name,
                upload.sha256,
                len(upload.contents),
                upload.page_count,
            )
        except Exception as error:
            logger.exception("Workspace creation failed chat_id=%s", chat_id)
            path.unlink(missing_ok=True)
            database.delete_conversation(owner_id, chat_id)
            await run_in_threadpool(delete_vector_index, chat_id)
            raise self._indexing_error(error) from error
        self._cache(chat_id, pipeline)
        return self._summary(chat_id, document_id, upload)

    async def add_document(self, owner_id: str, chat_id: str, upload: ValidatedPdf) -> dict:
        settings = get_settings()
        async with self._lock(chat_id):
            documents = database.list_documents(owner_id, chat_id)
            if len(documents) >= settings.max_workspace_documents:
                raise HTTPException(
                    status_code=409,
                    detail=f"A workspace can contain at most {settings.max_workspace_documents} documents.",
                )
            if database.document_hash_exists(owner_id, chat_id, upload.sha256):
                raise HTTPException(status_code=409, detail="This PDF is already in the workspace.")

            document_id = f"doc_{uuid.uuid4().hex}"
            stored_name = f"{document_id}.pdf"
            path = self._path(stored_name)
            path.parent.mkdir(parents=True, exist_ok=True)
            pipeline = await self._open_pipeline(owner_id, chat_id)
            try:
                path.write_bytes(upload.contents)
                await run_in_threadpool(pipeline.add_document, document_id, path, upload.file_name)
                database.create_document(
                    owner_id,
                    chat_id,
                    document_id,
                    upload.file_name,
                    stored_name,
                    upload.sha256,
                    len(upload.contents),
                    upload.page_count,
                )
            except Exception as error:
                logger.exception("Adding document failed chat_id=%s", chat_id)
                path.unlink(missing_ok=True)
                await run_in_threadpool(pipeline.remove_document, document_id)
                raise self._indexing_error(error) from error
        return self._summary(chat_id, document_id, upload)

    async def remove_document(self, owner_id: str, chat_id: str, document_id: str) -> None:
        async with self._lock(chat_id):
            documents = database.list_documents(owner_id, chat_id)
            target = next((d for d in documents if d["id"] == document_id), None)
            if target is None:
                raise HTTPException(status_code=404, detail="Document not found.")
            if len(documents) == 1:
                raise HTTPException(
                    status_code=409,
                    detail="A workspace must keep at least one document. Delete the workspace instead.",
                )
            pipeline = await self._open_pipeline(owner_id, chat_id)
            await run_in_threadpool(pipeline.remove_document, document_id)
            database.delete_document(owner_id, chat_id, document_id)
            self._path(target["storedName"]).unlink(missing_ok=True)

    async def delete(self, owner_id: str, chat_id: str) -> None:
        async with self._lock(chat_id):
            if not database.get_conversation(owner_id, chat_id):
                raise HTTPException(status_code=404, detail="Workspace not found.")
            documents = database.list_documents(owner_id, chat_id)
            await run_in_threadpool(delete_vector_index, chat_id)
            database.delete_conversation(owner_id, chat_id)
            for document in documents:
                self._path(document["storedName"]).unlink(missing_ok=True)
        self._forget(chat_id)

    # -------------------------------------------------------------------- helpers

    @staticmethod
    def _indexing_error(error: Exception) -> HTTPException:
        if isinstance(error, NoExtractableTextError):
            return HTTPException(status_code=422, detail=str(error))
        if isinstance(error, PyPdfError):
            return HTTPException(status_code=422, detail="The PDF could not be read.")
        return HTTPException(status_code=500, detail="Document indexing failed. Please try again.")

    @staticmethod
    def _summary(chat_id: str, document_id: str, upload: ValidatedPdf) -> dict:
        return {
            "message": "Document indexed.",
            "chatId": chat_id,
            "documentId": document_id,
            "fileName": upload.file_name,
            "byteSize": len(upload.contents),
            "pageCount": upload.page_count,
            "status": "ready",
        }


workspaces = WorkspaceService()
