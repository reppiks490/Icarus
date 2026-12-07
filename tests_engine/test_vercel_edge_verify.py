from tools.vercel_edge_verify import verify, validate_origin, Response
import pytest


def sample(path):
    auth = {"execution_authorized": False, "production_decision_authorized": False}
    payloads = {
        "/healthz": (200, {"ok": True, "surface": "icarus-vercel-edge", **auth}),
        "/api/deployment": (200, {"surface": "icarus-vercel-edge", "environment": "production", "commit": "abcdef123456", **auth}),
        "/api/engine/status": (503, {"ok": False, "status": "access_not_configured", **auth}),
    }
    status, body = payloads[path]
    return Response(status, {"cache-control": "no-store"}, body)


def test_healthy_production_and_closed_relay():
    assert verify(sample, "abcdef1234567890", "production")["ok"]


@pytest.mark.parametrize("path, field, value", [
    ("/healthz", "execution_authorized", True),
    ("/healthz", "production_decision_authorized", None),
    ("/healthz", "ok", False),
    ("/api/deployment", "commit", "deadbeef1234"),
    ("/api/deployment", "environment", "preview"),
    ("/api/deployment", "surface", "other"),
    ("/api/engine/status", "status", "unexplained_failure"),
])
def test_unexpected_payload_fails_closed(path, field, value):
    def fetch(p):
        r = sample(p)
        return Response(r.status, r.headers, {**r.body, field: value}) if p == path else r
    assert not verify(fetch, "abcdef123456", "production")["ok"]


def test_public_engine_data_is_a_failure():
    def fetch(p):
        return Response(200, {"cache-control": "no-store"}, {"engine": {}}) if p == "/api/engine/status" else sample(p)
    assert not verify(fetch, "abcdef123456", "production")["ok"]


def test_cacheable_response_is_a_failure():
    def fetch(p):
        r = sample(p)
        return Response(r.status, {"cache-control": "public, max-age=300"}, r.body)
    assert not verify(fetch, "abcdef123456", "production")["ok"]


def test_unreachable_route_is_a_failure_without_leaking_exception():
    def fetch(p):
        raise OSError("secret example")
    report = verify(fetch, "abcdef123456", "production")
    assert not report["ok"] and "secret example" not in str(report)


@pytest.mark.parametrize("url", ["http://example.com", "https://user:pass@example.com", "https://example.com/path", "https://example.com?x=1", "https://example.com#x", "https://example.com:bad"])
def test_invalid_origin(url):
    with pytest.raises(ValueError):
        validate_origin(url)


def test_valid_origin():
    assert validate_origin("https://icarus.example.com/") == "https://icarus.example.com"


def test_bypass_requires_explicit_origin_binding(monkeypatch):
    from tools.vercel_edge_verify import make_fetch
    monkeypatch.setenv("VERCEL_AUTOMATION_BYPASS_SECRET", "not-a-real-secret")
    monkeypatch.delenv("VERCEL_EXPECTED_ORIGIN", raising=False)
    with pytest.raises(ValueError):
        make_fetch("https://icarus.example.com")
    monkeypatch.setenv("VERCEL_EXPECTED_ORIGIN", "https://different.example.com")
    with pytest.raises(ValueError):
        make_fetch("https://icarus.example.com")
    monkeypatch.setenv("VERCEL_EXPECTED_ORIGIN", "https://icarus.example.com/")
    assert callable(make_fetch("https://icarus.example.com"))
