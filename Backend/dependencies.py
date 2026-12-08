"""Shared FastAPI dependencies: authentication, rate limiting and the LLM gateway."""

from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

import database
import observability
from auth import AuthenticationError, verify_access_token
from rag.llm import OpenRouterClient, provider_status
from security import SlidingWindowRateLimiter
from settings import get_settings

bearer_scheme = HTTPBearer(auto_error=False)
rate_limiter = SlidingWindowRateLimiter()


def current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme)) -> dict:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Authentication required.")
    try:
        claims = verify_access_token(credentials.credentials)
    except AuthenticationError as error:
        raise HTTPException(status_code=401, detail=str(error)) from error
    user = database.get_user_by_id(claims["sub"])
    if not user:
        raise HTTPException(status_code=401, detail="Account no longer exists.")
    return user


def enforce_rate_limit(request: Request, bucket: str, identity: str, limit: int, window_seconds: int) -> None:
    if not get_settings().rate_limit_enabled:
        return
    client_host = request.client.host if request.client else "unknown"
    retry_after = rate_limiter.check(f"{bucket}:{identity}:{client_host}", limit, window_seconds)
    if retry_after:
        observability.RATE_LIMIT_REJECTIONS.labels(bucket=bucket).inc()
        raise HTTPException(
            status_code=429,
            detail="Too many requests. Please wait and retry.",
            headers={"Retry-After": str(retry_after)},
        )


def llm_gateway() -> OpenRouterClient:
    """The LLM client. A separate dependency so tests can swap in a fake."""
    return OpenRouterClient()


async def ensure_provider_ready() -> None:
    """Raises 503 with an actionable message when the provider isn't usable."""
    configuration = await provider_status.get()
    if not configuration["aiConfigured"]:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=configuration["configurationError"])


async def llm_client(gateway: OpenRouterClient = Depends(llm_gateway)) -> OpenRouterClient:
    """A ready-to-use LLM client for routes that always generate."""
    await ensure_provider_ready()
    return gateway
