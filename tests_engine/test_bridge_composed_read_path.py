# Composition regression: #538 (allowlist), #540 (journal redaction), #542 (public egress).
"""All three fixes must hold at the same time, not just individually.

The parse-error path and the alert-meta path are checked against both sinks:
the SQLite journal and the tokenless /status/public payload. A secret must not
reach either one, while the dashboard-facing shape (orders, alerts, account,
log) stays intact and a spoofed forwarding header is still rejected.
"""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from icarus_bridge.brokers.shadow import ShadowBroker
from icarus_bridge.config import Settings
from icarus_bridge.journal import Journal
from icarus_bridge.webhook import create_app

SECRET = "COMPOSED-SECRET-5"
ADMIN = "COMPOSED-ADMIN-6"
ALLOWED = "52.89.214.238"


def _client(tmp_path, **kw):
    cfg = Settings()
    cfg.db_path = str(tmp_path / "bridge.db")
    cfg.execution_mode = "shadow"
    cfg.webhook_secret = SECRET
    cfg.admin_token = ADMIN
    for key, value in kw.items():
        setattr(cfg, key, value)
    journal = Journal(cfg.db_path)
    app = create_app(cfg, broker=ShadowBroker(market_open=True), journal=journal)
    return TestClient(app), journal


def _order_fill_body(*, meta: str = "sys=RATE;side=long;sl=45;ref=20000") -> str:
    return json.dumps({
        "secret": SECRET,
        "event": "order_fill",
        "ticker": "NQ1!",
        "action": "buy",
        "contracts": 1,
        "order_id": "Long",
        "position_size": 1,
        "market_position": "long",
        "prev_market_position": "flat",
        "order_price": 20000.0,
        "meta": meta,
    })


def test_malformed_body_secret_is_absent_from_journal_and_public(tmp_path):
    client, journal = _client(tmp_path)
    malformed = '{"secret":"%s","event":"order_fill","ticker":"NQ1!","' % SECRET
    assert client.post("/webhook", content=malformed).status_code == 200

    assert SECRET not in str(journal.recent_log(50))

    public = client.get("/status/public").text
    assert SECRET not in public
    assert "body=" not in public
    assert "ticker" not in public


def test_meta_smuggled_secret_is_absent_from_journal_and_public(tmp_path):
    client, journal = _client(tmp_path)
    body = _order_fill_body(meta="sys=RATE;secret=%s;ref=20000" % SECRET)
    assert client.post("/webhook", content=body).status_code == 200

    assert SECRET not in str(journal.recent_alerts(10))
    assert SECRET not in str(journal.recent_log(50))

    public = client.get("/status/public").text
    assert SECRET not in public
    assert ADMIN not in public
    assert "[REDACTED]" in public


def test_dashboard_payload_shape_survives_composition(tmp_path):
    client, _ = _client(tmp_path)
    client.post("/webhook", content=_order_fill_body())

    body = client.get("/status/public").json()
    assert body["mode"] == "shadow"
    assert body["orders"] and body["alerts"] and body["log"]
    assert body["account"]["equity"] > 0
    assert {"ts", "level", "msg"} <= set(body["log"][0])
    assert {"symbol", "side", "qty", "status"} <= set(body["orders"][0])


def test_spoofed_forwarding_header_is_still_rejected(tmp_path):
    client, _ = _client(tmp_path, enforce_ip_allowlist=True, allowed_ips=[ALLOWED])
    response = client.post(
        "/webhook",
        content=_order_fill_body(),
        headers={"X-Forwarded-For": ALLOWED},
    )
    assert response.status_code == 403, response.text

def test_rejected_long_payload_is_not_persisted(tmp_path):
    client, journal = _client(tmp_path)
    marker = "UNTERMINATED-PRIVATE-EXCERPT"
    malformed = '{"secret":"' + marker + "x" * 700
    response = client.post("/webhook", content=malformed)
    assert response.status_code == 200 and not response.json()["ok"]
    assert marker not in str(journal.recent_log(50))


def test_prefixed_metadata_and_comment_secrets_are_not_disclosed(tmp_path):
    client, journal = _client(tmp_path)
    rotated = "ROTATED-SECRET-EXAMPLE"
    payload = json.loads(_order_fill_body(meta="sys=RATE;webhook_secret=%s;ref=20000" % rotated))
    payload["comment"] = SECRET + " " + rotated
    response = client.post("/webhook", json=payload)
    assert response.status_code == 200 and response.json()["ok"]
    rows = journal.recent_alerts(10)
    assert rows
    assert SECRET not in str(rows) and rotated not in str(rows)
    public = client.get("/status/public").json()
    assert public["alerts"]
    assert all("raw" not in row and "meta" not in row for row in public["alerts"])
    assert SECRET not in json.dumps(public) and rotated not in json.dumps(public)


def test_text_alerts_require_authentication_before_journaling(tmp_path):
    client, journal = _client(tmp_path)
    marker = "UNAUTHORIZED-TEXT-MARKER"
    for payload in (marker, json.dumps({"event": "text", "text": marker, "secret": "wrong"})):
        response = client.post("/webhook", content=payload)
        assert response.status_code == 200 and not response.json()["ok"]
    assert not journal.recent_alerts(10)
    assert marker not in str(journal.recent_log(50))
    response = client.post("/webhook", json={"event": "text", "text": "authorized note", "secret": SECRET})
    assert response.status_code == 200 and response.json()["ok"]
    assert journal.recent_alerts(10)
