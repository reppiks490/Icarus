"""Regression tests for the bridge's public/admin boundary and unsafe defaults."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from icarus_bridge.brokers.alpaca_broker import AlpacaBroker
from icarus_bridge.brokers.shadow import ShadowBroker
from icarus_bridge.config import Settings
from icarus_bridge.journal import Journal
from icarus_bridge.webhook import MAX_BODY_BYTES, build_broker, create_app


def _app(tmp_path, **overrides):
    params = dict(db_path=str(tmp_path / "bridge.db"), host="127.0.0.1",
                  webhook_secret="s3cret", admin_token="admin", execution_mode="shadow")
    params.update(overrides)
    cfg = Settings(**params)
    journal = Journal(cfg.db_path)
    app = create_app(cfg, broker=ShadowBroker(market_open=True), journal=journal)
    return app, journal, cfg


def test_public_feed_never_exposes_raw_alerts_or_secret_values(tmp_path):
    app, journal, _ = _app(tmp_path)
    journal.add_alert(
        {"event": "text", "comment": "payload s3cret",
         "raw": {"secret": "s3cret", "nested": {"token": "abc"}},
         "meta": {"secret": "s3cret", "note": "error contained s3cret", "sys": "RATE"}},
        None,
        "journaled",
    )
    journal.add_order(None, "NQ", "buy", 1, "market", "entry", note="error contained s3cret")
    journal.log("WARN", "parse failed secret=s3cret token=abc plain s3cret")
    with TestClient(app) as client:
        body = client.get("/status/public").text
        payload = client.get("/status/public").json()
    assert "s3cret" not in body and "abc" not in body
    assert "raw" not in payload["alerts"][0]
    assert payload["alerts"][0]["meta"]["secret"] == "[redacted]"
    assert payload["alerts"][0]["meta"]["note"] == "error contained [redacted]"
    assert payload["alerts"][0]["comment"] == "payload [redacted]"
    assert payload["alerts"][0]["meta"]["sys"] == "RATE"
    assert payload["orders"][0]["note"] == "error contained [redacted]"
    assert all("s3cret" not in str(row.get("msg", "")) and "abc" not in str(row.get("msg", ""))
               for row in payload["log"])


def test_invalid_webhook_body_is_not_journaled_verbatim(tmp_path):
    app, journal, _ = _app(tmp_path)
    with TestClient(app) as client:
        response = client.post(
            "/webhook",
            json={"event": "order_fill", "ticker": "NQ1!", "secret": "wrong-value"},
        )
    assert response.status_code == 200
    logs = json.dumps(journal.recent_log(100))
    assert "wrong-value" not in logs
    assert "body_len" in logs


def test_forwarded_header_is_ignored_from_an_untrusted_peer(tmp_path):
    app, _, _ = _app(
        tmp_path,
        enforce_ip_allowlist=True,
        allowed_ips=["52.89.214.238"],
        trusted_proxies=["127.0.0.1"],
    )
    with TestClient(app) as client:
        response = client.post(
            "/webhook",
            json={"event": "text", "text": "hello"},
            headers={"X-Forwarded-For": "52.89.214.238"},
        )
    assert response.status_code == 403


def test_forwarded_header_is_used_only_from_a_trusted_proxy(tmp_path):
    app, _, _ = _app(
        tmp_path,
        enforce_ip_allowlist=True,
        allowed_ips=["52.89.214.238"],
        trusted_proxies=["testclient"],
    )
    with TestClient(app) as client:
        response = client.post(
            "/webhook",
            json={"event": "text", "text": "hello"},
            headers={"X-Forwarded-For": "52.89.214.238"},
        )
    assert response.status_code == 200


def test_allowlist_rejection_happens_before_reading_a_large_body(tmp_path):
    app, _, _ = _app(
        tmp_path,
        enforce_ip_allowlist=True,
        allowed_ips=["52.89.214.238"],
        trusted_proxies=["127.0.0.1"],
    )
    with TestClient(app) as client:
        response = client.post(
            "/webhook",
            content=b"x" * (MAX_BODY_BYTES + 10),
            headers={"X-Forwarded-For": "52.89.214.238"},
        )
    assert response.status_code == 403


def test_oversized_webhook_body_is_rejected(tmp_path):
    app, _, _ = _app(tmp_path)
    with TestClient(app) as client:
        response = client.post("/webhook", content=b"x" * (MAX_BODY_BYTES + 1))
    assert response.status_code == 413


def test_admin_requires_a_strict_bearer_token(tmp_path):
    app, _, _ = _app(tmp_path)
    with TestClient(app) as client:
        assert client.get("/admin/config", headers={"Authorization": "admin"}).status_code == 401
        assert client.get("/admin/config", headers={"Authorization": "Bearer admin"}).status_code == 200


def test_non_ascii_secrets_are_compared_without_a_500(tmp_path):
    app, _, _ = _app(tmp_path, webhook_secret="sécret")
    with TestClient(app) as client:
        assert client.get("/admin/config", headers={"Authorization": "Bearer admin"}).status_code == 200
        assert client.get("/admin/config", headers={"Authorization": "Bearer nope"}).status_code == 401
        response = client.post("/webhook", json={"event": "order_fill", "ticker": "NQ1!",
                                                  "secret": "sécret", "action": "buy", "contracts": 1,
                                                  "position_size": 1, "market_position": "long"})
    assert response.status_code == 200


def test_public_redactor_handles_non_string_secret_values(tmp_path):
    app, journal, _ = _app(tmp_path, webhook_secret="12345")
    journal.add_alert({"event": "text", "meta": {"n": 12345}}, None, "journaled")
    with TestClient(app) as client:
        payload = client.get("/status/public").json()
    assert payload["alerts"][0]["meta"]["n"] == "[redacted]"


def test_demo_public_feed_uses_the_same_sanitizer():
    from icarus_bridge.preview import Demo
    demo = Demo(port=0)
    demo.journal.add_alert({"event": "text", "raw": {"private_payload": "super-sensitive"},
                            "meta": {"note": "demo-webhook-secret"}}, None, "journaled")
    payload = demo.status_public()
    assert payload["alerts"][0]["meta"]["note"] == "[redacted]"
    assert "raw" not in payload["alerts"][0]
    assert payload["public_url"] == "https://demo-1234.ngrok-free.app"


def test_remote_startup_rejects_unsafe_defaults():
    assert Settings().is_loopback_bind() is True
    assert Settings().validate_serve() == ""
    unsafe = Settings(host="0.0.0.0")
    assert "ALLOWLIST" in unsafe.validate_serve()
    guarded = Settings(
        host="0.0.0.0",
        enforce_ip_allowlist=True,
        webhook_secret="real-webhook",
        admin_token="real-admin",
    )
    assert guarded.validate_serve() == ""
    assert "tunnel" in Settings().validate_public_exposure()
    assert Settings(webhook_secret="real-webhook", admin_token="real-admin").validate_public_exposure() == ""


def test_live_alpaca_requires_an_explicit_unlock():
    cfg = Settings(execution_mode="mirror", alpaca_paper=False, allow_live_orders=False)
    with pytest.raises(RuntimeError, match="live Alpaca is disabled"):
        build_broker(cfg)


def test_broker_position_fails_closed_on_transport_error():
    broker = AlpacaBroker.__new__(AlpacaBroker)

    class Broken:
        def get_open_position(self, symbol):
            raise ConnectionError("broker unavailable")

    broker.tc = Broken()
    with pytest.raises(ConnectionError):
        broker.position("QQQ")


def test_broker_position_maps_only_a_real_not_found_to_flat():
    broker = AlpacaBroker.__new__(AlpacaBroker)

    class NotFound(Exception):
        status_code = 404

    class Missing:
        def get_open_position(self, symbol):
            raise NotFound("position does not exist")

    broker.tc = Missing()
    assert broker.position("QQQ") == 0.0


def test_broker_position_does_not_trust_an_error_message_for_flat():
    broker = AlpacaBroker.__new__(AlpacaBroker)

    class ServerError(Exception):
        status_code = 500

    class Broken:
        def get_open_position(self, symbol):
            raise ServerError("position does not exist")

    broker.tc = Broken()
    with pytest.raises(ServerError):
        broker.position("QQQ")
