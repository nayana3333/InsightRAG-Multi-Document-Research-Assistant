"""OpenRouter chat-completions client (sync) and provider readiness check (async)."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Iterator

import httpx

from settings import Settings, get_settings

logger = logging.getLogger("insight_rag.llm")


class LLMNotConfigured(RuntimeError):
    """No API key is available."""


class LLMError(RuntimeError):
    """The provider rejected or failed the request. The message is safe to show users."""


def _friendly_status(status_code: int, detail: str | None) -> str:
    if status_code == 401:
        return "The AI provider rejected the API key."
    if status_code == 402:
        return "The AI provider account has insufficient credits."
    if status_code == 429:
        return "The AI provider is rate limiting requests. Please retry shortly."
    suffix = f": {detail}" if detail else "."
    return f"The AI provider returned HTTP {status_code}{suffix}"


def _content_text(content) -> str:
    """Normalises the string-or-blocks content shape used by OpenAI-compatible providers."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                text = block.get("text") or block.get("content")
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts)
    return ""


def _provider_error(payload: dict) -> str | None:
    error = payload.get("error")
    if isinstance(error, dict):
        return str(error.get("message") or "The AI provider returned an error.")
    return str(error) if error else None


class OpenRouterClient:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()

    @property
    def configured(self) -> bool:
        return bool(self.settings.openrouter_api_key)

    @property
    def model(self) -> str:
        return self.settings.openrouter_model

    def _headers(self) -> dict[str, str]:
        if not self.configured:
            raise LLMNotConfigured("OPENROUTER_API_KEY is not configured.")
        return {
            "Authorization": f"Bearer {self.settings.openrouter_api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": self.settings.app_url,
            "X-Title": "InsightRAG",
        }

    def _payload(self, messages: list[dict], *, stream: bool, max_tokens: int) -> dict:
        return {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
            "max_tokens": max_tokens,
            "reasoning": {"effort": "low", "exclude": True},
            "stream": stream,
        }

    @property
    def _url(self) -> str:
        return f"{self.settings.openrouter_base_url}/chat/completions"

    def complete(self, messages: list[dict], *, max_tokens: int = 1400) -> str:
        """One non-streaming completion."""
        try:
            response = httpx.post(
                self._url,
                headers=self._headers(),
                json=self._payload(messages, stream=False, max_tokens=max_tokens),
                timeout=self.settings.llm_timeout_seconds,
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as error:
            raise LLMError(_friendly_status(error.response.status_code, None)) from error
        except httpx.RequestError as error:
            raise LLMError("Could not reach the AI provider.") from error
        payload = response.json()
        if message := _provider_error(payload):
            raise LLMError(message)
        choices = payload.get("choices") or []
        text = _content_text(choices[0].get("message", {}).get("content") if choices else None).strip()
        if not text:
            raise LLMError("The AI provider returned no answer text.")
        return text

    def stream(self, messages: list[dict], *, max_tokens: int = 1400) -> Iterator[str]:
        """Yields answer tokens. Falls back to one blocking call if the stream is empty
        (some providers emit only reasoning events)."""
        emitted = False
        try:
            with httpx.stream(
                "POST",
                self._url,
                headers=self._headers(),
                json=self._payload(messages, stream=True, max_tokens=max_tokens),
                timeout=self.settings.llm_timeout_seconds,
            ) as response:
                if response.status_code >= 400:
                    response.read()
                    raise LLMError(_friendly_status(response.status_code, None))
                for line in response.iter_lines():
                    if not line.startswith("data: "):
                        continue
                    data = line[6:]
                    if data == "[DONE]":
                        break
                    try:
                        payload = json.loads(data)
                    except json.JSONDecodeError:
                        logger.warning("Ignoring malformed provider stream event")
                        continue
                    if message := _provider_error(payload):
                        raise LLMError(message)
                    choices = payload.get("choices") or []
                    token = _content_text(choices[0].get("delta", {}).get("content") if choices else None)
                    if token:
                        emitted = True
                        yield token
        except httpx.RequestError as error:
            raise LLMError("Could not reach the AI provider.") from error
        if not emitted:
            logger.warning("Provider streamed no text; retrying without SSE")
            yield self.complete(messages, max_tokens=max_tokens)


class ProviderStatus:
    """Cached readiness probe so every request doesn't call the provider."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._value: dict | None = None
        self._expires = 0.0

    def reset(self) -> None:
        self._value, self._expires = None, 0.0

    async def get(self, force: bool = False) -> dict:
        settings = get_settings()
        if not force and self._value and time.monotonic() < self._expires:
            return self._value
        async with self._lock:
            if not force and self._value and time.monotonic() < self._expires:
                return self._value
            self._value = await self._probe(settings)
            self._expires = time.monotonic() + settings.config_cache_ttl_seconds
            return self._value

    @staticmethod
    async def _probe(settings: Settings) -> dict:
        base = {"provider": "OpenRouter", "model": settings.openrouter_model}
        if not settings.openrouter_api_key:
            return {
                **base,
                "aiConfigured": False,
                "configurationError": "OPENROUTER_API_KEY is not set on the server.",
            }
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                response = await client.get(
                    f"{settings.openrouter_base_url}/key",
                    headers={"Authorization": f"Bearer {settings.openrouter_api_key}"},
                )
        except httpx.RequestError:
            return {**base, "aiConfigured": False, "configurationError": "Could not connect to OpenRouter."}
        if response.status_code == 200:
            return {**base, "aiConfigured": True, "configurationError": None}
        message = {
            401: "OpenRouter rejected the API key.",
            403: "The API key does not have permission to use OpenRouter.",
        }.get(response.status_code, f"OpenRouter key check failed with HTTP {response.status_code}.")
        return {**base, "aiConfigured": False, "configurationError": message}


provider_status = ProviderStatus()
