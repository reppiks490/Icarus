from __future__ import annotations

import json
import threading
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

import app as edge


@pytest.fixture()
def client(monkeypatch):
    for name in (
        "ICARUS_ENGINE_URL",
        "ICARUS_ENGINE_TOKEN",
        "ICARUS_EDGE_TOKEN",
        "ICARUS_EDGE_ALLOW_HTTP",
        "ICARUS_ENGINE_TIMEOUT",
        "VERCEL_ENV",
        "VERCEL_REGION",
        "VERCEL_URL",
        "VERCEL_PROJECT_PRODUCTION_URL",
        "VERCEL_GIT_COMMIT_SHA",
    ):
        monkeypatch.delenv(name, raising=False)
    return TestClient(edge.app)


EDGE_TOKEN = "edge-" + "x" * 32


def edge_auth(token: str = EDGE_TOKEN) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


class Response:
    def __init__(self, body: bytes):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size):
        return self.body


def test_health_is_read_only_and_does_not_require_engine(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.json()["engine_configured"] is False
    assert response.json()["engine_status_access_configured"] is False
    assert response.json()["execution_authorized"] is False
    assert response.json()["production_decision_authorized"] is False
    assert response.headers["cache-control"] == "no-store"


def test_health_alias_and_landing_routes(client):
    assert client.get("/api/health").json()["surface"] == edge.SURFACE
    assert client.get("/health").json()["surface"] == edge.SURFACE
    assert client.get("/").status_code == 200
    assert "read-only" in client.get("/").text
    assert client.get("/robots.txt").text.startswith("User-agent: *")


def test_deployment_metadata_is_safe(client, monkeypatch):
    monkeypatch.setenv("VERCEL_ENV", "preview")
    monkeypatch.setenv("VERCEL_REGION", "iad1")
    monkeypatch.setenv("VERCEL_URL", "icarus-preview.vercel.app")
    monkeypatch.setenv("VERCEL_GIT_COMMIT_SHA", "a" * 40)
    payload = client.get("/api/deployment").json()
    assert payload["environment"] == "preview"
    assert payload["region"] == "iad1"
    assert payload["deployment_url"] == "https://icarus-preview.vercel.app"
    assert payload["commit"] == "a" * 12
    assert payload["execution_authorized"] is False
    assert payload["production_decision_authorized"] is False
    assert "token" not in json.dumps(payload).lower()


def test_engine_status_requires_edge_access_configuration(client):
    response = client.get("/api/engine/status")
    assert response.status_code == 503
    assert response.json()["status"] == "access_not_configured"


def test_engine_status_unauthorized_without_token(client, monkeypatch):
    monkeypatch.setenv("ICARUS_EDGE_TOKEN", EDGE_TOKEN)
    response = client.get("/api/engine/status")
    assert response.status_code == 401
    assert response.json()["status"] == "unauthorized"
    assert response.headers["www-authenticate"] == "Bearer"


def test_engine_status_rejects_wrong_edge_token(client, monkeypatch):
    monkeypatch.setenv("ICARUS_EDGE_TOKEN", EDGE_TOKEN)
    response = client.get("/api/engine/status", headers=edge_auth("w" * 36))
    assert response.status_code == 401


def test_engine_status_rejects_weak_edge_token(client, monkeypatch):
    monkeypatch.setenv("ICARUS_EDGE_TOKEN", "too-short")
    response = client.get("/api/engine/status", headers=edge_auth())
    assert response.status_code == 503
    assert response.json()["status"] == "access_misconfigured"


def test_engine_status_is_not_configured_without_engine_url(client, monkeypatch):
    monkeypatch.setenv("ICARUS_EDGE_TOKEN", EDGE_TOKEN)
    response = client.get("/api/engine/status", headers=edge_auth())
    assert response.status_code == 503
    assert response.json()["status"] == "not_configured"


@pytest.mark.parametrize(
    "engine_url",
    [
        "http://engine.example.com",
        "https://user:pass@engine.example.com",
        "https://engine.example.com/api",
        "https://engine.example.com/?x=1",
        "https://engine.example.com/#fragment",
    ],
)
def test_engine_status_rejects_non_origin_urls(client, monkeypatch, engine_url):
    monkeypatch.setenv("ICARUS_EDGE_TOKEN", EDGE_TOKEN)
    monkeypatch.setenv("ICARUS_ENGINE_URL", engine_url)
    response = client.get("/api/engine/status", headers=edge_auth())
    assert response.status_code == 503
    assert response.json()["status"] == "not_configured"


def test_engine_status_relay_returns_public_status(client, monkeypatch):
    monkeypatch.setenv("ICARUS_EDGE_TOKEN", EDGE_TOKEN)
    monkeypatch.setenv("ICARUS_ENGINE_URL", "https://engine.example.com")
    monkeypatch.setenv("ICARUS_ENGINE_TOKEN", "engine-secret")
    captured = {}

    def fake_open(request, timeout):
        captured["authorization"] = request.get_header("Authorization")
        captured["url"] = request.full_url
        return Response(json.dumps({"portfolio": {"paused": True}}).encode())

    monkeypatch.setattr(edge, "_open_engine", fake_open)
    response = client.get("/api/engine/status", headers=edge_auth())
    assert response.status_code == 200
    assert response.json()["engine"]["portfolio"]["paused"] is True
    assert response.json()["execution_authorized"] is False
    assert captured["authorization"] == "Bearer engine-secret"
    assert captured["url"] == "https://engine.example.com/status/public"


def test_engine_status_maps_auth_failure(client, monkeypatch):
    monkeypatch.setenv("ICARUS_EDGE_TOKEN", EDGE_TOKEN)
    monkeypatch.setenv("ICARUS_ENGINE_URL", "https://engine.example.com")

    def fake_open(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 401, "Unauthorized", {}, None)

    monkeypatch.setattr(edge, "_open_engine", fake_open)
    response = client.get("/api/engine/status", headers=edge_auth())
    assert response.status_code == 502
    assert response.json()["reason"] == "engine_auth_failed"
    assert response.json()["status"] == 401


def test_engine_status_maps_unreachable_engine(client, monkeypatch):
    monkeypatch.setenv("ICARUS_EDGE_TOKEN", EDGE_TOKEN)
    monkeypatch.setenv("ICARUS_ENGINE_URL", "https://engine.example.com")

    def fake_open(request, timeout):
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(edge, "_open_engine", fake_open)
    response = client.get("/api/engine/status", headers=edge_auth())
    assert response.status_code == 502
    assert response.json()["reason"] == "engine_unreachable"


def test_engine_status_rejects_invalid_and_oversized_payloads(client, monkeypatch):
    monkeypatch.setenv("ICARUS_EDGE_TOKEN", EDGE_TOKEN)
    monkeypatch.setenv("ICARUS_ENGINE_URL", "https://engine.example.com")
    monkeypatch.setattr(edge, "_open_engine", lambda *args, **kwargs: Response(b"not json"))
    assert client.get("/api/engine/status", headers=edge_auth()).json()["reason"] == "engine_invalid_json"
    monkeypatch.setattr(
        edge,
        "_open_engine",
        lambda *args, **kwargs: Response(b"x" * (edge.MAX_ENGINE_BYTES + 1)),
    )
    assert client.get("/api/engine/status", headers=edge_auth()).json()["reason"] == "engine_response_too_large"


def test_engine_redirect_does_not_replay_bearer_token(client, monkeypatch):
    seen: list[tuple[str, str | None]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, self.headers.get("Authorization")))
            if self.path == "/status/public":
                self.send_response(302)
                self.send_header("Location", "/leaked")
                self.end_headers()
                return
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"leaked": true}')

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        monkeypatch.setenv("ICARUS_EDGE_TOKEN", EDGE_TOKEN)
        monkeypatch.setenv("ICARUS_ENGINE_TOKEN", "engine-secret")
        monkeypatch.setenv("ICARUS_EDGE_ALLOW_HTTP", "1")
        monkeypatch.setenv("ICARUS_ENGINE_URL", f"http://127.0.0.1:{server.server_port}")
        response = client.get("/api/engine/status", headers=edge_auth())
        assert response.status_code == 502
        assert response.json()["reason"] == "engine_http_error"
        assert seen == [("/status/public", "Bearer engine-secret")]
    finally:
        server.shutdown()
        thread.join(timeout=5)

@pytest.mark.parametrize("url", ["http://engine.example.com", "http://127.0.0.1", "https://localhost", "https://127.0.0.1", "https://[::1]", "https://169.254.169.254", "https://engine.example.com:bad"])
def test_cloud_rejects_unsafe_origins_even_with_http_override(client, monkeypatch, url):
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.setenv("ICARUS_EDGE_TOKEN", EDGE_TOKEN)
    monkeypatch.setenv("ICARUS_EDGE_ALLOW_HTTP", "1")
    monkeypatch.setenv("ICARUS_ENGINE_URL", url)
    monkeypatch.setattr(edge, "_open_engine", lambda *a, **k: pytest.fail("unsafe origin contacted"))
    assert client.get("/api/engine/status", headers=edge_auth()).status_code == 503

def test_preview_stays_closed_even_with_production_credentials(client, monkeypatch):
    monkeypatch.setenv("VERCEL_ENV", "preview")
    monkeypatch.setenv("ICARUS_EDGE_TOKEN", EDGE_TOKEN)
    monkeypatch.setenv("ICARUS_ENGINE_TOKEN", "synthetic-secret")
    monkeypatch.setenv("ICARUS_ENGINE_URL", "https://engine.example.com")
    monkeypatch.setattr(edge, "_open_engine", lambda *a, **k: pytest.fail("preview contacted engine"))
    health = client.get("/healthz").json()
    assert health["engine_configured"] is False
    assert health["engine_status_access_configured"] is False
    assert client.get("/api/engine/status", headers=edge_auth()).status_code == 503

@pytest.mark.parametrize("body", [b'{"value":NaN}', b'{"value":Infinity}', b'{"value":1e999}', b'{"value":-Infinity}'])
def test_nonfinite_payload_is_controlled_502(client, monkeypatch, body):
    monkeypatch.setenv("ICARUS_EDGE_TOKEN", EDGE_TOKEN)
    monkeypatch.setenv("ICARUS_ENGINE_URL", "https://engine.example.com")
    monkeypatch.setattr(edge, "_open_engine", lambda *a, **k: Response(body))
    response = client.get("/api/engine/status", headers=edge_auth())
    assert response.status_code == 502
    assert response.json()["reason"] == "engine_invalid_json"

def test_relay_cannot_inherit_write_authority(client, monkeypatch):
    monkeypatch.setenv("ICARUS_EDGE_TOKEN", EDGE_TOKEN)
    monkeypatch.setenv("ICARUS_ENGINE_URL", "https://engine.example.com")
    monkeypatch.setattr(edge, "_open_engine", lambda *a, **k: Response(b'{"permissions":{"can_write":true},"execution_authorized":true,"production_decision_authorized":true}'))
    payload = client.get("/api/engine/status", headers=edge_auth()).json()["engine"]
    assert payload["permissions"]["can_write"] is False
    assert payload["execution_authorized"] is False
    assert payload["production_decision_authorized"] is False

def test_nonloopback_http_rejected_in_local_mode(client, monkeypatch):
    monkeypatch.setenv("ICARUS_EDGE_TOKEN", EDGE_TOKEN)
    monkeypatch.setenv("ICARUS_ENGINE_URL", "http://engine.example.com")
    monkeypatch.setenv("ICARUS_EDGE_ALLOW_HTTP", "1")
    monkeypatch.setattr(edge, "_open_engine", lambda *a, **k: pytest.fail("plaintext remote contacted"))
    assert client.get("/api/engine/status", headers=edge_auth()).status_code == 503

def test_loopback_http_requires_explicit_local_opt_in(client, monkeypatch):
    monkeypatch.setenv("ICARUS_EDGE_TOKEN", EDGE_TOKEN)
    monkeypatch.setenv("ICARUS_ENGINE_URL", "http://127.0.0.1:8791")
    monkeypatch.setattr(edge, "_open_engine", lambda *a, **k: pytest.fail("unapproved plaintext contacted"))
    assert client.get("/api/engine/status", headers=edge_auth()).status_code == 503
