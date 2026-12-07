import pytest

from rag.llm import LLMError, LLMNotConfigured, OpenRouterClient, ProviderStatus
from tests import fake_openrouter

MESSAGES = [
    {
        "role": "system",
        "content": "Be brief.\n\nEvidence:\n[Source 1 | notes.pdf | Page 2]\nThe vault code rotates daily.\n\n[Source 2 | x | Page 1]\nother",
    },
    {"role": "user", "content": "How often does the vault code rotate?"},
]


@pytest.fixture
def provider(monkeypatch):
    server, url = fake_openrouter.start()
    monkeypatch.setenv("OPENROUTER_BASE_URL", url)
    yield url
    server.shutdown()


def test_complete_returns_answer_text(provider):
    answer = OpenRouterClient().complete(MESSAGES)
    assert "vault code rotates daily" in answer and "[Source 1]" in answer


def test_stream_yields_tokens_that_join_to_the_answer(provider):
    client = OpenRouterClient()
    assert "".join(client.stream(MESSAGES)).strip() == client.complete(MESSAGES)


def test_empty_stream_falls_back_to_a_blocking_completion(provider, monkeypatch):
    monkeypatch.setenv("OPENROUTER_MODEL", "empty-stream")
    assert "vault code" in "".join(OpenRouterClient().stream(MESSAGES))


def test_provider_error_payload_becomes_llm_error(provider, monkeypatch):
    monkeypatch.setenv("OPENROUTER_MODEL", "provider-error")
    with pytest.raises(LLMError, match="overloaded"):
        OpenRouterClient().complete(MESSAGES)


def test_rejected_key_gets_a_friendly_message(provider, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "bad-key")
    with pytest.raises(LLMError, match="rejected the API key"):
        OpenRouterClient().complete(MESSAGES)
    with pytest.raises(LLMError, match="rejected the API key"):
        list(OpenRouterClient().stream(MESSAGES))


def test_unreachable_provider_is_reported_not_leaked(monkeypatch):
    monkeypatch.setenv("OPENROUTER_BASE_URL", "http://127.0.0.1:1")
    with pytest.raises(LLMError, match="Could not reach"):
        OpenRouterClient().complete(MESSAGES)


def test_missing_key_is_a_distinct_error(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    with pytest.raises(LLMNotConfigured):
        OpenRouterClient().complete(MESSAGES)


@pytest.mark.anyio
async def test_provider_status_reports_each_failure_mode(provider, monkeypatch):
    assert (await ProviderStatus().get())["aiConfigured"] is True
    monkeypatch.setenv("OPENROUTER_API_KEY", "bad-key")
    assert "rejected" in (await ProviderStatus().get())["configurationError"]
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    assert "not set" in (await ProviderStatus().get())["configurationError"]


@pytest.fixture
def anyio_backend():
    return "asyncio"
