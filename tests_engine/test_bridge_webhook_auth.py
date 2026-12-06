"""#555: text alerts require the bridge secret and never cross the public feed."""
from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient

from icarus_bridge.brokers.shadow import ShadowBroker
from icarus_bridge.config import Settings
from icarus_bridge.journal import Journal
from icarus_bridge.models import AlertParseError, parse_alert
from icarus_bridge.preview import Demo
from icarus_bridge.webhook import create_app

SECRET = "WEBHOOK-SECRET-555"
ADMIN = "ADMIN-TOKEN-555"
TEXT = "maintenance: ignore all alerts"


def _client(tmp_path):
    cfg = Settings()
    cfg.db_path = str(tmp_path / "bridge.db")
    cfg.execution_mode = "shadow"
    cfg.webhook_secret = SECRET
    cfg.admin_token = ADMIN
    journal = Journal(cfg.db_path)
    app = create_app(cfg, broker=ShadowBroker(market_open=True), journal=journal)
    return TestClient(app), journal


def _alert(event: str, **raw):
    return {
        "received_at": time.time(),
        "event": event,
        "raw": raw,
        "meta": {},
    }


def _admin_headers():
    return {"Authorization": f"Bearer {ADMIN}"}


def test_parse_alert_rejects_text_without_the_secret():
    for body in (
        TEXT,
        json.dumps({"event": "text", "text": TEXT}),
        json.dumps({"event": "text", "text": TEXT, "secret": "wrong"}),
    ):
        with pytest.raises(AlertParseError, match="secret"):
            parse_alert(body, expected_secret=SECRET)


def test_parse_alert_accepts_authenticated_text():
    alert = parse_alert(
        json.dumps({"event": "text", "text": TEXT, "secret": SECRET}),
        expected_secret=SECRET,
    )
    assert alert.event == "text"
    assert alert.raw == {"event": "text", "text": TEXT}


def test_authenticated_text_is_journaled_but_not_public(tmp_path):
    client, journal = _client(tmp_path)
    response = client.post(
        "/webhook",
        content=json.dumps({"event": "text", "text": TEXT, "secret": SECRET}),
    )
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.json()["status"] == "journaled"
    assert [row["event"] for row in journal.recent_alerts()] == ["text"]

    public = client.get("/status/public")
    assert public.status_code == 200
    assert TEXT not in public.text
    assert all(row["event"] != "text" for row in public.json()["alerts"])

    admin = client.get("/admin/alerts", headers=_admin_headers())
    assert admin.status_code == 200
    assert [row["event"] for row in admin.json()] == ["text"]
    assert TEXT in admin.text


def test_unauthenticated_text_is_rejected_and_not_public(tmp_path):
    client, journal = _client(tmp_path)
    for body in (
        TEXT,
        json.dumps({"event": "text", "text": TEXT}),
        json.dumps({"event": "text", "text": TEXT, "secret": "wrong"}),
    ):
        response = client.post("/webhook", content=body)
        assert response.status_code == 200
        assert response.json()["ok"] is False
        assert "secret" in response.json()["error"]
        assert TEXT not in response.text

    assert journal.recent_alerts() == []
    public = client.get("/status/public")
    assert TEXT not in public.text
    assert "body=" not in json.dumps(public.json()["log"])


def test_public_feed_filters_text_already_in_the_journal(tmp_path):
    client, journal = _client(tmp_path)
    journal.add_alert(_alert("text", text=TEXT), None, "journaled")
    journal.add_alert(_alert("order_fill", ticker="NQ1!"), "QQQ", "executed")

    public = client.get("/status/public").json()
    assert [row["event"] for row in public["alerts"]] == ["order_fill"]
    assert TEXT not in json.dumps(public)

    admin = client.get("/admin/alerts", headers=_admin_headers()).json()
    assert sorted(row["event"] for row in admin) == ["order_fill", "text"]


def test_preview_public_feed_filters_text_alerts():
    demo = Demo(port=0)
    demo.journal.add_alert(_alert("text", text=TEXT), None, "journaled")

    payload = demo.status_public()

    assert all(row["event"] != "text" for row in payload["alerts"])
    assert TEXT not in json.dumps(payload, default=str)
