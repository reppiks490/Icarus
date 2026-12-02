"""Live-ingress tests for ``icarus_bridge``.

The bridge accepts TradingView webhooks and admin commands from a tunnelled
public URL, yet had no HTTP-level tests. These pin the fail-closed boundaries:
loopback by default, no default secrets on an exposed bind, strict bearer
parsing, no trust in client-supplied forwarding headers, bounded bodies,
redacted parse-error logs, and duplicate suppression on the actual endpoints.
"""
from __future__ import annotations

import asyncio
from dataclasses import replace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from icarus_bridge.config import Settings
from icarus_bridge.executor import _ratio
from icarus_bridge.journal import Journal
from icarus_bridge.webhook import MAX_BODY_BYTES, _body, _is_loopback, create_app

from icarus_bridge.brokers.shadow import ShadowBroker


def _settings(**overrides) -> Settings:
    cfg = Settings(
        webhook_secret="s3cret",
        admin_token="adm1n",
        execution_mode="shadow",
        host="127.0.0.1",
        db_path=":memory:",
    )
    for key, value in overrides.items():
        setattr(cfg, key, value)
    return cfg


def _client(tmp_path, **overrides):
    cfg = _settings(**overrides)
    journal = Journal(str(tmp_path / "bridge.db"))
    broker = ShadowBroker(prices={"QQQ": 500.0}, market_open=True)
    app = create_app(cfg, broker, journal, start_sampler=False)
    return TestClient(app), journal


def _alert(**overrides) -> dict:
    payload = {
        "secret": "s3cret",
        "event": "order_fill",
        "ticker": "NQ1!",
        "action": "buy",
        "contracts": "1",
        "order_id": "Long",
        "comment": "",
        "order_price": "500",
        "position_size": "1",
        "market_position": "long",
        "prev_market_position": "flat",
        "time": "2026-09-12T14:30:00Z",
        "meta": "sys=RATE;tp1=15;tp2=30;sl=45;q1=2;q2=3;ref=500",
    }
    payload.update(overrides)
    return payload


def test_settings_default_to_loopback_and_reject_inverted_limits():
    cfg = Settings()
    assert cfg.host == "127.0.0.1"
    assert cfg.trust_proxy_headers is False
    cfg.validate()
    for bad in (
        {"port": 0},
        {"leverage_factor": 0},
        {"leverage_factor": float("nan")},
        {"max_position_shares": -1},
        {"max_position_shares": float("nan")},
        {"max_position_shares": 400.0},
        {"daily_loss_limit_usd": -5},
        {"dedup_window_sec": -1},
        {"default_tp1_pts": 0},
        {"default_tp2_pts": float("inf")},
        {"default_sl_pts": float("nan")},
        {"default_sl_pts": -1},
        {"execution_mode": "mystery"},
        {"sizing_mode": "mystery"},
    ):
        with pytest.raises(ValueError):
            replace(cfg, **bad).validate()


def test_non_loopback_bind_refuses_default_secrets(tmp_path):
    cfg = _settings(host="0.0.0.0", webhook_secret="change-me", admin_token="change-me-too")
    journal = Journal(str(tmp_path / "refuse.db"))
    with pytest.raises(ValueError, match="default"):
        create_app(cfg, ShadowBroker(), journal, start_sampler=False)
    # Explicit secrets make the same bind legitimate.
    cfg.webhook_secret = "real-webhook"
    cfg.admin_token = "real-admin"
    app = create_app(cfg, ShadowBroker(), journal, start_sampler=False)
    assert app.state.cfg.host == "0.0.0.0"


def test_loopback_detection_rejects_hostname_lookalikes():
    assert _is_loopback("127.0.0.1")
    assert _is_loopback("localhost")
    assert _is_loopback("::1") and _is_loopback("[::1]")
    assert not _is_loopback("127.0.0.1.example.com")
    assert not _is_loopback("10.0.0.1")


def test_admin_auth_accepts_only_a_strict_bearer_token(tmp_path):
    client, _journal = _client(tmp_path)
    assert client.get("/status").status_code == 401
    assert client.get("/status", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/status", headers={"Authorization": "Basic adm1n"}).status_code == 401
    assert client.get("/status", headers={"Authorization": "Beareradm1n"}).status_code == 401
    assert client.get("/status", headers={"Authorization": "Bearer adm1n"}).status_code == 200
    assert client.get("/status", headers={"Authorization": "bearer adm1n"}).status_code == 200


def test_allowlist_ignores_spoofed_forwarding_headers_by_default(tmp_path):
    spoof = {"X-Forwarded-For": "203.0.113.9"}
    client, _journal = _client(
        tmp_path, enforce_ip_allowlist=True, allowed_ips=["203.0.113.9"],
    )
    assert client.post("/webhook", json=_alert(secret="wrong"), headers=spoof).status_code == 403
    # Trusting the proxy header is an explicit opt-in for a real proxy.
    client, _journal = _client(
        tmp_path, enforce_ip_allowlist=True, allowed_ips=["203.0.113.9"],
        trust_proxy_headers=True,
    )
    response = client.post("/webhook", json=_alert(secret="wrong"), headers=spoof)
    assert response.status_code == 200 and response.json()["ok"] is False


def test_parse_error_log_redacts_the_webhook_secret(tmp_path):
    client, journal = _client(tmp_path)
    secret = "TOP-SECRET-XYZ"
    response = client.post("/webhook", json=_alert(secret=secret))
    assert response.status_code == 200 and response.json()["ok"] is False
    messages = " ".join(row["msg"] for row in journal.recent_log(50))
    assert secret not in messages
    assert "bad or missing secret" in messages


def test_oversized_bodies_are_rejected_before_parsing(tmp_path):
    client, _journal = _client(tmp_path)
    body = b"{" + b"x" * (MAX_BODY_BYTES + 1) + b"}"
    assert client.post("/webhook", content=body).status_code == 413


def test_chunked_bodies_are_bounded_without_content_length(tmp_path):
    client, _journal = _client(tmp_path)

    def chunks():
        for _ in range(MAX_BODY_BYTES // 4096 + 4):
            yield b"x" * 4096

    assert client.post("/webhook", content=chunks()).status_code == 413


def test_body_stream_stops_once_the_cap_is_crossed():
    class FakeRequest:
        headers = {}
        chunks_read = 0

        async def stream(self):
            for _ in range(100):
                self.chunks_read += 1
                yield b"x" * 1024

    request = FakeRequest()
    with pytest.raises(HTTPException) as error:
        asyncio.run(_body(request))
    assert error.value.status_code == 413
    assert request.chunks_read <= MAX_BODY_BYTES // 1024 + 1


def test_surrogate_secret_is_a_parse_error_not_a_server_error(tmp_path):
    client, _journal = _client(tmp_path)
    body = b'{"event":"order_fill","ticker":"NQ1!","secret":"\\ud800"}'
    response = client.post("/webhook", content=body)
    assert response.status_code == 200 and response.json()["ok"] is False


def test_shadow_alert_executes_once_then_deduplicates(tmp_path):
    client, journal = _client(tmp_path)
    first = client.post("/webhook", json=_alert())
    assert first.status_code == 200
    assert first.json()["status"] in {"executed", "partial"}
    second = client.post("/webhook", json=_alert())
    assert second.json()["status"] == "duplicate"
    assert len(journal.recent_orders(10)) >= 1


def test_admin_body_must_be_a_json_object(tmp_path):
    client, _journal = _client(tmp_path)
    auth = {"Authorization": "Bearer adm1n"}
    assert client.post("/admin/state", content=b"[]", headers=auth).status_code == 400
    assert client.post("/admin/state", content=b"not json", headers=auth).status_code == 400
    assert client.post("/admin/simulate", content=b'{"broken"', headers=auth).status_code == 400


def test_journal_rejects_unknown_order_fields_and_clamps_limits(tmp_path):
    journal = Journal(str(tmp_path / "journal.db"))
    with pytest.raises(ValueError, match="unknown order field"):
        journal.update_order(1, evil="x")
    journal.add_alert({"event": "test"}, None, "received")
    journal.add_alert({"event": "test"}, None, "received")
    assert len(journal.recent_alerts(-5)) == 1
    assert len(journal.recent_alerts(0)) == 1


def test_malformed_bracket_ratio_falls_back_to_the_strategy_default():
    assert _ratio(None, 2.0) == 2.0
    assert _ratio("nonsense", 2.0) == 2.0
    assert _ratio(0, 2.0) == 2.0
    assert _ratio(float("nan"), 2.0) == 2.0
    assert _ratio("3", 2.0) == 3.0
