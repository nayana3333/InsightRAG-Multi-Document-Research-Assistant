"""Operational endpoints (health, readiness, metrics) and provider configuration."""

from __future__ import annotations

import httpx
from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response

import database
import observability
from dependencies import enforce_rate_limit
from rag.embeddings import embedding_status
from rag.llm import provider_status
from rag.vector_stores import vector_backend
from settings import get_settings

VERSION = "4.0.0"

ops_router = APIRouter(tags=["ops"])
config_router = APIRouter(tags=["system"])


@ops_router.get("/health")
async def health():
    return {
        "status": "ok",
        "version": VERSION,
        "database": "sqlite",
        "vectorBackend": vector_backend(),
        "embeddings": embedding_status(),
    }


@ops_router.get("/health/live")
async def liveness():
    return {"status": "alive", "version": VERSION}


@ops_router.get("/health/ready")
async def readiness():
    checks = {"database": await run_in_threadpool(database.database_is_ready), "vectorStore": True}
    if vector_backend() == "qdrant":
        try:
            async with httpx.AsyncClient(timeout=3) as client:
                response = await client.get(f"{get_settings().qdrant_url}/readyz")
            checks["vectorStore"] = response.status_code == 200
        except httpx.RequestError:
            checks["vectorStore"] = False
    ready = all(checks.values())
    return JSONResponse(
        status_code=200 if ready else 503,
        content={"status": "ready" if ready else "not_ready", "checks": checks},
    )


@ops_router.get("/metrics", include_in_schema=False)
async def metrics():
    return Response(content=observability.generate_latest(), media_type=observability.CONTENT_TYPE_LATEST)


@config_router.get("/configuration")
async def configuration(request: Request, refresh: bool = False):
    """Is the LLM provider usable? The UI reads this to explain a missing key."""
    enforce_rate_limit(request, "configuration", "public", 30, 300)
    return await provider_status.get(force=refresh)
