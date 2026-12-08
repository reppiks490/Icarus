# Security regression: the bridge webhook allowlist must not trust spoofable forwarding headers.
"""A remote client can set X-Forwarded-For / CF-Connecting-IP itself.

`ENFORCE_IP_ALLOWLIST=1` is only meaningful if the source address is derived from
the TCP peer unless the immediate peer is an explicitly configured trusted proxy.
"""
from __future__ import annotations

import json
from argparse import Namespace
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from icarus_bridge.brokers.shadow import ShadowBroker
from icarus_bridge.config import Settings
from icarus_bridge.journal import Journal
from icarus_bridge.webhook import create_app

ALLOWED = "52.89.214.238"


def _client(tmp_path, **kw):
    cfg = Settings()
    cfg.db_path = str(tmp_path / "bridge.db")
    cfg.execution_mode = "shadow"
    cfg.webhook_secret = "s3cret"
    cfg.admin_token = "admin-token"
    for key, value in kw.items():
        setattr(cfg, key, value)
    journal = Journal(cfg.db_path)
    app = create_app(cfg, broker=ShadowBroker(market_open=True), journal=journal)
    return TestClient(app), journal


def _order_fill_body() -> str:
    return json.dumps({
        "secret": "s3cret",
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
    })


def test_spoofed_forwarded_for_cannot_bypass_the_allowlist(tmp_path):
    client, _ = _client(tmp_path, enforce_ip_allowlist=True, allowed_ips=[ALLOWED])
    response = client.post(
        "/webhook",
        content=_order_fill_body(),
        headers={"X-Forwarded-For": ALLOWED},
    )
    assert response.status_code == 403, response.text


def test_spoofed_cloudflare_header_cannot_bypass_the_allowlist(tmp_path):
    client, _ = _client(tmp_path, enforce_ip_allowlist=True, allowed_ips=[ALLOWED])
    response = client.post(
        "/webhook",
        content=_order_fill_body(),
        headers={"CF-Connecting-IP": ALLOWED},
    )
    assert response.status_code == 403, response.text


def test_forwarded_header_is_honoured_only_for_a_configured_trusted_proxy(tmp_path):
    client, _ = _client(
        tmp_path,
        enforce_ip_allowlist=True,
        allowed_ips=[ALLOWED],
        trusted_proxy_ips=["testclient"],
    )
    response = client.post(
        "/webhook",
        content=_order_fill_body(),
        headers={"X-Forwarded-For": ALLOWED},
    )
    assert response.status_code == 200, response.text
    assert response.json()["symbol"] == "QQQ"


def test_allowlist_still_rejects_a_direct_disallowed_peer(tmp_path):
    client, _ = _client(tmp_path, enforce_ip_allowlist=True, allowed_ips=[ALLOWED])
    response = client.post("/webhook", content=_order_fill_body())
    assert response.status_code == 403, response.text


def test_serve_preserves_transport_peer_for_bridge_policy():
    from icarus_bridge import cli

    cfg = Settings(execution_mode="shadow")
    app = SimpleNamespace(state=SimpleNamespace(broker=None))
    with patch.object(Settings, "load", return_value=cfg), \
         patch("icarus_bridge.webhook.create_app", return_value=app), \
         patch("uvicorn.run") as run:
        assert cli.cmd_serve(Namespace(port=None, mode=None, tunnel="none")) == 0
    run.assert_called_once()
    assert run.call_args.kwargs["proxy_headers"] is False
