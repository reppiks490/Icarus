# Security regression: a webhook parse error must not journal the shared secret.
"""Malformed TradingView payloads are journaled for diagnosis, and those payloads
also carry the shared `secret`. The journal is persisted and served on /admin/log,
so the secret must be redacted before it is written or returned.
"""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from icarus_bridge.brokers.shadow import ShadowBroker
from icarus_bridge.config import Settings
from icarus_bridge.journal import Journal
from icarus_bridge.webhook import create_app

SECRET = "S3CRET-XYZ-42"


def _client(tmp_path, secret: str = SECRET):
    cfg = Settings()
    cfg.db_path = str(tmp_path / "bridge.db")
    cfg.execution_mode = "shadow"
    cfg.webhook_secret = secret
    cfg.admin_token = "admin-token"
    journal = Journal(cfg.db_path)
    app = create_app(cfg, broker=ShadowBroker(market_open=True), journal=journal)
    return TestClient(app), journal


def _order_fill_body(secret: str = SECRET) -> str:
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
        "meta": "sys=RATE;side=long;sl=45;ref=20000",
    }, ensure_ascii=False)


def _journal_text(journal: Journal) -> str:
    return "\n".join(str(row.get("msg", "")) for row in journal.recent_log(200))


def test_malformed_json_does_not_journal_the_secret(tmp_path):
    client, journal = _client(tmp_path)
    body = '{"secret":"%s","event":"order_fill","ticker":"NQ1!",' % SECRET
    response = client.post("/webhook", content=body)
    assert response.status_code == 200
    assert response.json()["ok"] is False
    assert SECRET not in _journal_text(journal)


def test_placeholder_error_does_not_journal_the_secret(tmp_path):
    client, journal = _client(tmp_path)
    body = json.dumps({"secret": SECRET, "event": "order_fill", "ticker": "{{ticker}}"})
    response = client.post("/webhook", content=body)
    assert response.status_code == 200
    assert SECRET not in _journal_text(journal)


def test_non_ascii_secret_still_authenticates(tmp_path):
    secret = "s\u00ebcret-\u043a\u043b\u044e\u0447"
    client, _ = _client(tmp_path, secret=secret)
    response = client.post("/webhook", content=_order_fill_body(secret))
    assert response.status_code == 200, response.text
    assert response.json()["symbol"] == "QQQ"


def test_admin_token_scheme_is_case_insensitive_and_strict(tmp_path):
    client, _ = _client(tmp_path)
    ok = client.get("/status", headers={"Authorization": "bearer admin-token"})
    assert ok.status_code == 200
    wrong_scheme = client.get("/status", headers={"Authorization": "Token admin-token"})
    assert wrong_scheme.status_code == 401
    wrong_token = client.get("/status", headers={"Authorization": "Bearer nope"})
    assert wrong_token.status_code == 401
