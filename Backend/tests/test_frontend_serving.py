"""The API process also serves the built single-page app (one deployable unit on Render)."""

import pytest
from fastapi.testclient import TestClient

from main import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text('<!doctype html><div id="root"></div>')
    (dist / "assets" / "app-abc123.js").write_text("console.log('hi')")
    (dist / "favicon.svg").write_text("<svg/>")
    monkeypatch.setenv("FRONTEND_DIST", str(dist))
    return TestClient(create_app())


def test_root_and_client_routes_serve_index_html(client):
    for path in ("/", "/app", "/app/chat_123", "/some/deep/link"):
        response = client.get(path)
        assert response.status_code == 200
        assert '<div id="root">' in response.text
        assert response.headers["cache-control"] == "no-cache"


def test_static_files_are_served_directly(client):
    assert client.get("/favicon.svg").text == "<svg/>"


def test_fingerprinted_assets_are_cached_forever(client):
    response = client.get("/assets/app-abc123.js")
    assert response.status_code == 200
    assert "immutable" in response.headers["cache-control"]


def test_unknown_api_paths_return_json_404_not_the_app(client):
    response = client.get("/api/does-not-exist")
    assert response.status_code == 404
    assert response.json() == {"detail": "Not found."}


def test_path_traversal_cannot_escape_the_build_directory(client):
    for path in ("/../../etc/passwd", "/%2e%2e/%2e%2e/etc/passwd", "/assets/..%2f..%2fsecret"):
        response = client.get(path)
        assert "root:" not in response.text


def test_security_headers_on_the_app_but_not_on_swagger(client):
    page = client.get("/")
    assert "default-src 'self'" in page.headers["content-security-policy"]
    assert page.headers["x-frame-options"] == "DENY"
    assert "content-security-policy" not in client.get("/api/docs").headers


def test_hsts_only_over_https(client):
    assert "strict-transport-security" not in client.get("/health/live").headers
    secure = TestClient(client.app, base_url="https://testserver")
    assert "max-age=" in secure.get("/health/live").headers["strict-transport-security"]


def test_without_a_build_the_api_still_works(tmp_path, monkeypatch):
    monkeypatch.setenv("FRONTEND_DIST", str(tmp_path / "missing"))
    client = TestClient(create_app())
    assert client.get("/health/live").status_code == 200
    assert client.get("/").status_code == 404
