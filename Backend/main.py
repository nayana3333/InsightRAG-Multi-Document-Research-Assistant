"""InsightRAG API application.

Layout: operational endpoints (``/health*``, ``/metrics``) live at the root, the
product API under ``/api``, and - when a built frontend is present - the React
app is served from the same origin, so one container is a complete deployment.
"""

from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import database
import observability
from auth import require_secret
from routers import auth as auth_router
from routers import chats
from routers.system import VERSION, config_router, ops_router
from settings import get_settings

observability.configure_logging()
logger = logging.getLogger("insight_rag.api")

_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")
_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}

# The SPA only loads its own scripts and styles. Swagger UI (/api/docs) pulls assets from a CDN,
# so API documentation pages are exempt.
_CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    "connect-src 'self'; font-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)
_CSP_EXEMPT_PREFIXES = ("/api/docs", "/api/openapi.json")
_ONE_YEAR = 31_536_000


def _warm_up_models() -> None:
    """Loads embedding and rerank models in the background so the first user isn't waiting."""
    from rag.embeddings import get_embeddings
    from rag.hybrid import warm_reranker

    try:
        embeddings = get_embeddings()
        warm_reranker(embeddings)
        logger.info("Models warmed up: %s", embeddings.model_id)
    except Exception:
        logger.exception("Model warm-up failed")


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    require_secret()  # fail fast on a missing or weak AUTH_SECRET
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    settings.vector_dir.mkdir(parents=True, exist_ok=True)
    database.initialize_database()
    if settings.warmup_models:
        threading.Thread(target=_warm_up_models, daemon=True, name="model-warmup").start()
    logger.info("InsightRAG %s ready (data dir: %s)", VERSION, settings.data_dir)
    yield


def _apply_security_headers(request: Request, response) -> None:
    for header, value in _SECURITY_HEADERS.items():
        response.headers.setdefault(header, value)
    path = request.url.path
    if not path.startswith(_CSP_EXEMPT_PREFIXES):
        response.headers.setdefault("Content-Security-Policy", _CONTENT_SECURITY_POLICY)
    if request.url.scheme == "https":  # scheme comes from the proxy via --proxy-headers
        response.headers.setdefault("Strict-Transport-Security", f"max-age={_ONE_YEAR}; includeSubDomains")
    # Vite fingerprints everything under /assets, so it can be cached forever; index.html must stay fresh.
    if path.startswith("/assets/"):
        response.headers.setdefault("Cache-Control", f"public, max-age={_ONE_YEAR}, immutable")
    elif response.headers.get("content-type", "").startswith("text/html"):
        response.headers.setdefault("Cache-Control", "no-cache")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="InsightRAG API",
        version=VERSION,
        description="Multi-tenant document ingestion and evidence-grounded question answering.",
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID", "X-Process-Time-Ms", "Retry-After"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        supplied = request.headers.get("X-Request-ID", "")
        request_id = supplied if _REQUEST_ID.fullmatch(supplied) else uuid.uuid4().hex
        token = observability.request_id_var.set(request_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            route = request.scope.get("route")
            label = route.path if route is not None else "unmatched"
            observability.HTTP_REQUESTS.labels(
                method=request.method, route=label, status=str(response.status_code)
            ).inc()
            observability.HTTP_LATENCY.labels(method=request.method, route=label).observe(elapsed_ms / 1000)
            response.headers["X-Request-ID"] = request_id
            response.headers["X-Process-Time-Ms"] = str(elapsed_ms)
            _apply_security_headers(request, response)
            logger.info(
                "%s %s status=%s duration_ms=%s request_id=%s",
                request.method,
                request.url.path,
                response.status_code,
                elapsed_ms,
                request_id,
            )
            return response
        finally:
            observability.request_id_var.reset(token)

    app.include_router(ops_router)
    app.include_router(config_router, prefix="/api")
    app.include_router(auth_router.router, prefix="/api")
    app.include_router(chats.router, prefix="/api")
    app.include_router(chats.evaluations_router, prefix="/api")

    _serve_frontend(app, settings.frontend_dist)
    return app


def _serve_frontend(app: FastAPI, dist: Path | None) -> None:
    """Serves the built single-page app. Unknown non-API paths fall back to index.html."""
    if dist is None:
        return
    index = dist / "index.html"
    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        if path.startswith("api/") or path == "api":
            return JSONResponse({"detail": "Not found."}, status_code=404)
        candidate = (dist / path).resolve()
        if path and candidate.is_file() and dist.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(index)


app = create_app()
