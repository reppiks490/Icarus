# Read-path regression: /status/public is tokenless and must never serve credentials
# or raw request-body excerpts from the journal.
"""The bridge dashboard feed is intentionally available without a token, and the
dashboard renders its ``log`` rows. Journal content therefore crosses an
unauthenticated boundary: a parse error can carry the webhook secret, and alert
metadata can carry it too. This file pins the egress contract:

* no configured webhook secret / admin token / Alpaca key appears anywhere in
  the public payload, even if a journal row contains it;
* public log rows do not include the ``| body=...`` excerpt of a rejected request;
* the dashboard fields the UI consumes are still present;
* /admin/log still requires the admin token.
"""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from icarus_bridge.brokers.shadow import ShadowBroker
from icarus_bridge.config import Settings
from icarus_bridge.journal import Journal
from icarus_bridge.webhook import create_app

SECRET = "READ-SECRET-9"
ADMIN = "READ-ADMIN-7"


def _client(tmp_path):
    cfg = Settings()
    cfg.db_path = str(tmp_path / "bridge.db")
    cfg.execution_mode = "shadow"
    cfg.webhook_secret = SECRET
    cfg.admin_token = ADMIN
    journal = Journal(cfg.db_path)
    app = create_app(cfg, broker=ShadowBroker(market_open=True), journal=journal)
    return TestClient(app), journal


def _order_fill_body(*, secret: str = SECRET, meta: str = "sys=RATE;side=long;sl=45;ref=20000") -> str:
    return json.dumps({
        "secret": secret,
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


def test_public_status_does_not_expose_the_secret_from_a_parse_error(tmp_path):
    client, _ = _client(tmp_path)
    malformed = '{"secret":"%s","event":"order_fill","ticker":"NQ1!","' % SECRET
    assert client.post("/webhook", content=malformed).status_code == 200

    response = client.get("/status/public")
    assert response.status_code == 200
    assert SECRET not in response.text


def test_public_status_does_not_serve_raw_webhook_body_excerpts(tmp_path):
    client, _ = _client(tmp_path)
    malformed = '{"secret":"%s","event":"order_fill","ticker":"NQ1!","' % SECRET
    client.post("/webhook", content=malformed)

    log_rows = client.get("/status/public").json()["log"]
    messages = "\n".join(str(row.get("msg", "")) for row in log_rows)
    assert "body=" not in messages
    assert "ticker" not in messages


def test_public_status_does_not_expose_a_secret_smuggled_in_alert_meta(tmp_path):
    client, _ = _client(tmp_path)
    body = _order_fill_body(meta="sys=RATE;secret=%s;ref=20000" % SECRET)
    assert client.post("/webhook", content=body).status_code == 200

    response = client.get("/status/public")
    assert response.status_code == 200
    assert SECRET not in response.text
    assert "[REDACTED]" in response.text


def test_public_status_never_contains_the_admin_token(tmp_path):
    client, _ = _client(tmp_path)
    client.post("/webhook", content=_order_fill_body())

    response = client.get("/status/public")
    assert response.status_code == 200
    assert ADMIN not in response.text


def test_public_status_keeps_the_dashboard_payload(tmp_path):
    client, _ = _client(tmp_path)
    client.post("/webhook", content=_order_fill_body())

    body = client.get("/status/public").json()
    assert body["mode"] == "shadow"
    assert body["orders"], "dashboard order table would go blank"
    assert body["alerts"], "dashboard alert table would go blank"
    assert body["log"], "dashboard log panel would go blank"
    assert body["account"]["equity"] > 0
    assert {"ts", "level", "msg"} <= set(body["log"][0])


def test_admin_log_still_requires_the_token(tmp_path):
    client, _ = _client(tmp_path)
    client.post("/webhook", content=_order_fill_body())

    assert client.get("/admin/log").status_code == 401
    authorised = client.get("/admin/log", headers={"Authorization": "Bearer %s" % ADMIN})
    assert authorised.status_code == 200
