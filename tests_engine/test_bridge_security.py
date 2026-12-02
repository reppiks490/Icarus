"""Security regressions for the optional TradingView/Alpaca bridge."""
from __future__ import annotations

import json

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient

from icarus_bridge.config import Settings
from icarus_bridge.brokers.alpaca_broker import AlpacaBroker
from icarus_bridge.brokers.shadow import ShadowBroker
from icarus_bridge.executor import ExecutionEngine
from icarus_bridge.journal import Journal
from icarus_bridge.webhook import MAX_REQUEST_BYTES, build_broker, create_app


@pytest.fixture
def bridge(tmp_path):
    cfg = Settings(
        execution_mode="shadow",
        webhook_secret="webhook-secret",
        admin_token="admin-secret",
    )
    journal = Journal(str(tmp_path / "bridge.db"))
    app = create_app(cfg, journal=journal)
    with TestClient(app) as client:
        yield client, journal, cfg
    journal.close()


def test_malformed_webhook_never_persists_the_secret(bridge):
    client, journal, _ = bridge
    body = json.dumps({
        "secret": "webhook-secret",
        "event": "order_fill",
        "ticker": "{{ticker}}",
    }).encode()
    response = client.post("/webhook", content=body)
    assert response.status_code == 200
    logs = json.dumps(journal.recent_log(50))
    assert "webhook-secret" not in logs
    public = client.get("/status/public")
    assert public.status_code == 200
    assert "webhook-secret" not in json.dumps(public.json()["log"])


def test_public_status_never_exposes_rotated_or_historical_secrets(bridge):
    client, journal, _ = bridge
    journal.log("WARN", "old parse failure body=rotated-secret historical webhook-secret")
    payload = client.get("/status/public").json()
    assert len(payload["log"]) == 1 and "admin token" in payload["log"][0]["msg"]
    assert "rotated-secret" not in json.dumps(payload)
    assert "webhook-secret" not in json.dumps(payload)


def test_public_status_never_exposes_raw_engine_or_broker_errors(bridge, monkeypatch):
    client, journal, _ = bridge
    engine = client.app.state.engine
    engine.last_error = "Authorization: Bearer rotated-secret"
    journal.add_alert({"event": "order_fill", "ticker": "NQ1!", "action": "buy"},
                      "QQQ", "error", note="broker failed with rotated-secret")
    journal.add_order(None, "QQQ", "buy", 1, "market", "entry", status="error",
                      note="broker failed with rotated-secret")

    def fail_account():
        raise RuntimeError("broker failed with token rotated-secret")

    monkeypatch.setattr(engine.broker, "account", fail_account)
    payload = client.get("/status/public").json()
    encoded = json.dumps(payload)
    assert "rotated-secret" not in encoded
    assert "admin token" in payload["last_error"]
    assert "admin token" in payload["broker_error"]


def test_direct_broker_and_engine_construction_refuse_live_authority(tmp_path):
    with pytest.raises(ValueError, match="live Alpaca"):
        AlpacaBroker("key", "secret", paper=False)
    cfg = Settings(execution_mode="mirror", alpaca_paper=False)
    journal = Journal(str(tmp_path / "engine.db"))
    try:
        with pytest.raises(ValueError, match="ALPACA_PAPER"):
            ExecutionEngine(cfg, ShadowBroker(), journal)
    finally:
        journal.close()


def test_admin_can_inspect_and_release_a_held_fill_claim(bridge):
    client, journal, _ = bridge
    key = "fill|NQ1!|2026-12-02T10:00:00Z|Long|buy|1|1"
    assert journal.claim_fill(key) is True
    headers = {"Authorization": "Bearer admin-secret"}
    listed = client.get("/admin/fill-claims", headers=headers)
    assert listed.status_code == 200
    claims = listed.json()
    assert len(claims) == 1 and len(claims[0]["dedup_key"]) == 64
    released = client.post(
        "/admin/fill-claims/release", headers=headers,
        json={"key": claims[0]["dedup_key"], "digest": True},
    )
    assert released.status_code == 200
    assert journal.held_fill_claims() == []


def test_forwarded_ip_is_ignored_without_a_trusted_proxy(bridge):
    client, _, cfg = bridge
    cfg.enforce_ip_allowlist = True
    cfg.allowed_ips = ["10.0.0.1"]
    body = {"secret": "webhook-secret", "event": "text", "text": "hello"}
    forged = client.post("/webhook", json=body, headers={"x-forwarded-for": "10.0.0.1"})
    assert forged.status_code == 403

    cfg.trusted_proxy_ips = ["testclient"]
    trusted = client.post("/webhook", json=body, headers={"x-forwarded-for": "10.0.0.1"})
    assert trusted.status_code == 200


def test_webhook_body_is_bounded(bridge):
    client, _, _ = bridge
    response = client.post("/webhook", content=b"x" * (MAX_REQUEST_BYTES + 1))
    assert response.status_code == 413


def test_chunked_webhook_body_is_bounded(bridge):
    client, _, _ = bridge

    def oversized_chunks():
        for _ in range(17):
            yield b"x" * 4096

    response = client.post("/webhook", content=oversized_chunks())
    assert response.status_code == 413


def test_live_alpaca_cannot_be_constructed():
    cfg = Settings(
        execution_mode="mirror",
        alpaca_paper=False,
        webhook_secret="webhook-secret",
        admin_token="admin-secret",
    )
    with pytest.raises(ValueError, match="ALPACA_PAPER"):
        build_broker(cfg)
    with pytest.raises(ValueError, match="ALPACA_PAPER"):
        create_app(cfg)
