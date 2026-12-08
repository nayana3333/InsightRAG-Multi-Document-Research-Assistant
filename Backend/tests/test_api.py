"""HTTP-level tests: the real app, real SQLite, real indexing - only the LLM is faked."""

import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import dependencies
import main
from rag.llm import provider_status
from settings import get_settings
from tests.helpers import TRAVEL_PAGES, FakeLLM, make_pdf

PASSWORD = "StrongPassword1!"


@pytest.fixture
def llm():
    return FakeLLM("Employees accrue 18 days per year. [Source 1]")


@pytest.fixture
def client(llm):
    app = main.create_app()
    app.dependency_overrides[dependencies.llm_gateway] = lambda: llm
    # Pretend the provider key check already succeeded; no network in unit tests.
    provider_status._value = {
        "aiConfigured": True,
        "configurationError": None,
        "provider": "OpenRouter",
        "model": "fake/model",
    }
    provider_status._expires = time.monotonic() + 3600
    with TestClient(app) as test_client:
        yield test_client


def register(client, email="ada@example.com", name="Ada"):
    response = client.post("/api/auth/register", json={"email": email, "password": PASSWORD, "name": name})
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['accessToken']}"}


def upload(client, headers, pages=None, name="handbook.pdf", chat_id=None):
    url = f"/api/chats/{chat_id}/documents" if chat_id else "/api/chats"
    return client.post(url, headers=headers, files={"file": (name, make_pdf(pages), "application/pdf")})


@pytest.fixture
def workspace(client):
    headers = register(client)
    created = upload(client, headers)
    assert created.status_code == 201, created.text
    return headers, created.json()["chatId"]


# ------------------------------------------------------------------------- auth


def test_register_login_and_session_validation(client):
    register(client)
    login = client.post("/api/auth/login", json={"email": "ADA@example.com", "password": PASSWORD})
    assert login.status_code == 200
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {login.json()['accessToken']}"})
    assert me.json()["user"]["name"] == "Ada"
    assert "password" not in json.dumps(me.json())


def test_bad_credentials_and_duplicate_accounts(client):
    register(client)
    assert (
        client.post("/api/auth/login", json={"email": "ada@example.com", "password": "wrong-password"}).status_code
        == 401
    )
    assert client.post("/api/auth/login", json={"email": "nobody@example.com", "password": PASSWORD}).status_code == 401
    duplicate = client.post(
        "/api/auth/register", json={"email": "ada@example.com", "password": PASSWORD, "name": "Ada"}
    )
    assert duplicate.status_code == 409


def test_validation_errors_are_422(client):
    assert (
        client.post(
            "/api/auth/register", json={"email": "not-an-email", "password": PASSWORD, "name": "Ada"}
        ).status_code
        == 422
    )
    assert (
        client.post("/api/auth/register", json={"email": "a@b.co", "password": "short", "name": "Ada"}).status_code
        == 422
    )


@pytest.mark.parametrize("path", ["/api/chats", "/api/evaluations", "/api/auth/me"])
def test_protected_routes_require_a_token(client, path):
    assert client.get(path).status_code == 401
    assert client.get(path, headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_login_is_rate_limited(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    register(client)
    statuses = [
        client.post("/api/auth/login", json={"email": "ada@example.com", "password": "wrong-password"}).status_code
        for _ in range(12)
    ]
    assert statuses.count(401) == 10 and statuses[-1] == 429
    blocked = client.post("/api/auth/login", json={"email": "ada@example.com", "password": "wrong-password"})
    assert int(blocked.headers["Retry-After"]) > 0


# -------------------------------------------------------------------- workspaces


def test_upload_creates_an_indexed_workspace_without_leaking_server_paths(client):
    headers = register(client)
    created = upload(client, headers)
    body = created.json()
    assert created.status_code == 201 and body["pageCount"] == 3 and body["status"] == "ready"

    documents = client.get(f"/api/chats/{body['chatId']}/documents", headers=headers).json()["documents"]
    assert len(documents) == 1 and documents[0]["fileName"] == "handbook.pdf"
    assert not {"filePath", "storedName", "contentHash"} & set(documents[0])

    workspaces = client.get("/api/chats", headers=headers).json()["conversations"]
    assert workspaces[0]["id"] == body["chatId"] and workspaces[0]["documentCount"] == 1


@pytest.mark.parametrize(
    ("filename", "payload", "status"),
    [
        ("notes.txt", b"hello", 415),
        ("fake.pdf", b"this is not a pdf", 415),
        ("empty.pdf", b"", 400),
        ("broken.pdf", b"%PDF-1.4 truncated nonsense", 422),
    ],
)
def test_invalid_uploads_are_rejected(client, filename, payload, status):
    headers = register(client)
    response = client.post("/api/chats", headers=headers, files={"file": (filename, payload, "application/pdf")})
    assert response.status_code == status
    assert client.get("/api/chats", headers=headers).json()["conversations"] == []


def test_over_long_pdfs_are_rejected(client, monkeypatch):
    headers = register(client)
    monkeypatch.setenv("MAX_PDF_PAGES", "2")
    response = upload(client, headers)  # the fixture PDF has 3 pages
    assert response.status_code == 413 and "2-page" in response.json()["detail"]


def test_oversized_files_are_rejected(client, monkeypatch):
    headers = register(client)
    monkeypatch.setenv("MAX_FILE_SIZE_MB", "0.0005")  # ~500 bytes
    response = upload(client, headers)
    assert response.status_code == 413 and "upload limit" in response.json()["detail"]


def test_pdf_without_text_is_a_clear_422_and_leaves_nothing_behind(client):
    headers = register(client)
    response = upload(client, headers, pages=[[""]], name="scan.pdf")
    assert response.status_code == 422 and "extractable text" in response.json()["detail"]
    assert client.get("/api/chats", headers=headers).json()["conversations"] == []
    assert list(get_settings().upload_dir.glob("*.pdf")) == []


# ---------------------------------------------------------------- multi-document


def test_documents_can_be_added_deduplicated_and_removed(workspace, client):
    headers, chat_id = workspace
    added = upload(client, headers, pages=TRAVEL_PAGES, name="travel.pdf", chat_id=chat_id)
    assert added.status_code == 201
    assert upload(client, headers, pages=TRAVEL_PAGES, name="travel-copy.pdf", chat_id=chat_id).status_code == 409

    documents = client.get(f"/api/chats/{chat_id}/documents", headers=headers).json()["documents"]
    assert [d["fileName"] for d in documents] == ["handbook.pdf", "travel.pdf"]

    removed = client.delete(f"/api/chats/{chat_id}/documents/{added.json()['documentId']}", headers=headers)
    assert removed.status_code == 204
    assert len(client.get(f"/api/chats/{chat_id}/documents", headers=headers).json()["documents"]) == 1


def test_the_last_document_cannot_be_removed(workspace, client):
    headers, chat_id = workspace
    only = client.get(f"/api/chats/{chat_id}/documents", headers=headers).json()["documents"][0]
    assert client.delete(f"/api/chats/{chat_id}/documents/{only['id']}", headers=headers).status_code == 409


def test_workspace_document_limit(workspace, client, monkeypatch):
    headers, chat_id = workspace
    monkeypatch.setenv("MAX_WORKSPACE_DOCUMENTS", "1")
    assert upload(client, headers, pages=TRAVEL_PAGES, chat_id=chat_id).status_code == 409


def test_deleting_a_workspace_removes_files_and_index(workspace, client):
    headers, chat_id = workspace
    settings = get_settings()
    assert list(settings.upload_dir.glob("*.pdf")) and (settings.vector_dir / chat_id).exists()
    assert client.delete(f"/api/chats/{chat_id}", headers=headers).status_code == 204
    assert not list(settings.upload_dir.glob("*.pdf")) and not (settings.vector_dir / chat_id).exists()
    assert client.get(f"/api/chats/{chat_id}/messages", headers=headers).status_code == 404


def test_index_is_rebuilt_from_the_database_after_the_vector_store_is_lost(workspace, client):
    """Self-healing: a wiped vector volume must not break an existing workspace."""
    import shutil

    from services.workspaces import workspaces

    headers, chat_id = workspace
    shutil.rmtree(get_settings().vector_dir / chat_id)
    workspaces.clear()  # simulates a process restart
    answer = client.post(f"/api/chats/{chat_id}/messages", headers=headers, json={"question": "paid time off days"})
    assert answer.status_code == 200 and answer.json()["sources"][0]["page"] == 2


# ----------------------------------------------------------------------- chatting


def test_answer_is_grounded_and_persisted(workspace, client):
    headers, chat_id = workspace
    response = client.post(
        f"/api/chats/{chat_id}/messages",
        headers=headers,
        json={"question": "How many days of paid time off?"},
    )
    body = response.json()
    assert response.status_code == 200 and "[Source 1]" in body["answer"] and body["model"] == "fake/model"
    assert body["sources"][0]["page"] == 2 and body["sources"][0]["fileName"] == "handbook.pdf"

    history = client.get(f"/api/chats/{chat_id}/messages", headers=headers).json()["messages"]
    assert [m["type"] for m in history] == ["human", "ai"] and history[1]["sources"]


def test_follow_up_questions_receive_the_conversation(workspace, client, llm):
    headers, chat_id = workspace
    client.post(
        f"/api/chats/{chat_id}/messages",
        headers=headers,
        json={"question": "How many days of paid time off?"},
    )
    llm.calls.clear()
    client.post(f"/api/chats/{chat_id}/messages", headers=headers, json={"question": "And sick leave?"})
    prompt = llm.calls[-1]
    assert [m["role"] for m in prompt[1:]] == ["user", "assistant", "user"]


def test_streaming_emits_sources_tokens_done_and_persists(workspace, client):
    headers, chat_id = workspace
    with client.stream(
        "POST", f"/api/chats/{chat_id}/messages/stream", headers=headers, json={"question": "paid time off?"}
    ) as response:
        assert response.headers["content-type"].startswith("text/event-stream")
        events = [json.loads(line[6:]) for line in response.iter_lines() if line.startswith("data: ")]
    kinds = [event["type"] for event in events]
    assert kinds[0] == "sources" and kinds[-1] == "done" and "token" in kinds
    streamed = "".join(e["token"] for e in events if e["type"] == "token").strip()
    stored = client.get(f"/api/chats/{chat_id}/messages", headers=headers).json()["messages"]
    assert stored[-1]["text"] == streamed and stored[-1]["sources"] == events[0]["sources"]


def test_provider_failure_mid_stream_is_reported_and_nothing_is_stored(workspace, client, llm):
    from rag.llm import LLMError

    def failing(messages, *, max_tokens=1400):
        yield "partial "
        raise LLMError("The AI provider is rate limiting requests. Please retry shortly.")

    llm.stream = failing
    headers, chat_id = workspace
    with client.stream(
        "POST", f"/api/chats/{chat_id}/messages/stream", headers=headers, json={"question": "paid time off?"}
    ) as response:
        events = [json.loads(line[6:]) for line in response.iter_lines() if line.startswith("data: ")]
    assert events[-1]["type"] == "error" and "rate limiting" in events[-1]["message"]
    assert client.get(f"/api/chats/{chat_id}/messages", headers=headers).json()["messages"] == []


def test_non_stream_provider_failure_is_a_502(workspace, client, llm):
    from rag.llm import LLMError

    def failing(messages, *, max_tokens=1400):
        raise LLMError("The AI provider rejected the API key.")

    llm.complete = failing
    headers, chat_id = workspace
    response = client.post(f"/api/chats/{chat_id}/messages", headers=headers, json={"question": "paid time off?"})
    assert response.status_code == 502 and "rejected" in response.json()["detail"]


def test_chat_returns_503_with_guidance_when_no_api_key(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    with TestClient(main.create_app()) as client:
        headers = register(client)
        chat_id = upload(client, headers).json()["chatId"]  # indexing needs no LLM
        response = client.post(f"/api/chats/{chat_id}/messages", headers=headers, json={"question": "hello"})
        assert response.status_code == 503 and "OPENROUTER_API_KEY" in response.json()["detail"]
        assert client.get("/api/configuration").json()["aiConfigured"] is False


# --------------------------------------------------------------------- isolation


def test_other_users_get_404_for_every_workspace_route(workspace, client):
    _, chat_id = workspace
    mallory = register(client, "mallory@example.com", "Mallory")
    document_id = "doc_whatever"
    requests = [
        ("get", f"/api/chats/{chat_id}/documents", None),
        ("get", f"/api/chats/{chat_id}/messages", None),
        ("post", f"/api/chats/{chat_id}/messages", {"json": {"question": "hi"}}),
        ("post", f"/api/chats/{chat_id}/messages/stream", {"json": {"question": "hi"}}),
        (
            "post",
            f"/api/chats/{chat_id}/evaluations",
            {"json": {"cases": [{"question": "q", "relevantPages": [1]}]}},
        ),
        ("delete", f"/api/chats/{chat_id}", None),
        ("delete", f"/api/chats/{chat_id}/documents/{document_id}", None),
    ]
    for method, url, kwargs in requests:
        response = getattr(client, method)(url, headers=mallory, **(kwargs or {}))
        assert response.status_code == 404, f"{method.upper()} {url} -> {response.status_code}"
    assert (
        client.post(
            f"/api/chats/{chat_id}/documents",
            headers=mallory,
            files={"file": ("x.pdf", make_pdf(), "application/pdf")},
        ).status_code
        == 404
    )
    assert client.get("/api/chats", headers=mallory).json()["conversations"] == []


# -------------------------------------------------------------------- evaluation


def test_retrieval_evaluation_is_computed_and_saved(workspace, client):
    headers, chat_id = workspace
    payload = {"cases": [{"question": "How many days of paid time off?", "relevantPages": [2]}], "k": 3}
    response = client.post(f"/api/chats/{chat_id}/evaluations", headers=headers, json=payload)
    body = response.json()
    assert response.status_code == 201 and body["retrievalHitRate"] == 1.0 and body["generation"] is None
    assert client.get("/api/evaluations", headers=headers).json()["evaluations"][0]["id"] == body["id"]


def test_generation_evaluation_uses_the_llm_judge(workspace, client, llm):
    llm.complete = lambda messages, *, max_tokens=1400: (
        '{"faithfulness": 0.9, "answerRelevancy": 0.8, "reasoning": "ok"}'
        if "strict evaluator" in messages[0]["content"]
        else "Answer [Source 1]"
    )
    headers, chat_id = workspace
    payload = {"cases": [{"question": "paid time off", "relevantPages": [2]}], "includeGeneration": True}
    body = client.post(f"/api/chats/{chat_id}/evaluations", headers=headers, json=payload).json()
    assert body["generation"]["averageFaithfulness"] == 0.9


def test_evaluation_rejects_page_zero(workspace, client):
    headers, chat_id = workspace
    payload = {"cases": [{"question": "q", "relevantPages": [0]}]}
    assert client.post(f"/api/chats/{chat_id}/evaluations", headers=headers, json=payload).status_code == 422


# ----------------------------------------------------------------- ops and hosting


def test_health_endpoints_and_metrics(client):
    assert client.get("/health/live").json()["status"] == "alive"
    assert client.get("/health/ready").json()["checks"]["database"] is True
    health = client.get("/health").json()
    assert health["vectorBackend"] == "local" and "embeddings" in health
    metrics = client.get("/metrics")
    assert metrics.status_code == 200 and "insightrag_http_requests_total" in metrics.text


def test_security_and_request_id_headers(client):
    response = client.get("/health", headers={"X-Request-ID": "trace-123"})
    assert response.headers["X-Request-ID"] == "trace-123"
    assert response.headers["X-Content-Type-Options"] == "nosniff" and response.headers["X-Frame-Options"] == "DENY"
    assert client.get("/health", headers={"X-Request-ID": "bad id!"}).headers["X-Request-ID"] != "bad id!"


def test_built_frontend_is_served_with_spa_fallback(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>InsightRAG</title>")
    (dist / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("top secret")
    monkeypatch.setenv("FRONTEND_DIST", str(dist))
    with TestClient(main.create_app()) as client:
        assert "InsightRAG" in client.get("/").text
        assert "InsightRAG" in client.get("/app").text  # client-side route
        assert client.get("/assets/app.js").text == "console.log(1)"
        assert client.get("/api/does-not-exist").status_code == 404
        assert "top secret" not in client.get("/../secret.txt").text
        assert "top secret" not in client.get("/%2e%2e/secret.txt").text


def test_upload_dir_is_only_written_inside_the_data_dir(workspace):
    settings = get_settings()
    stored = list(Path(settings.upload_dir).glob("*.pdf"))
    assert stored and all(settings.data_dir in path.parents for path in stored)


def test_unauthenticated_docs_do_not_expose_secrets(client):
    spec = client.get("/api/openapi.json").text
    assert "test-key" not in spec and "test-secret" not in spec
    assert dependencies is not None
