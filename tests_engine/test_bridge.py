# Grok (xAI) — 2026-09-20. Whole file. Bridge mapping / planner / alert parser — no Alpaca, no network.
"""icarus_bridge money path, offline."""
from __future__ import annotations

import json
import pytest

from icarus_bridge.config import Settings
from icarus_bridge.executor import plan_mirror
from icarus_bridge.mapping import levels_from_alert, map_symbol, shares_per_contract, target_shares
from icarus_bridge.models import Alert, AlertParseError, parse_alert


def _cfg(**kw) -> Settings:
    s = Settings()
    for k, v in kw.items():
        setattr(s, k, v)
    return s


def test_map_symbol_nq1_is_qqq_not_a_cme_contract():
    m = _cfg().symbol_map
    assert map_symbol("NQ1!", m) == "QQQ"
    assert map_symbol("CME_MINI:NQ1!", m) == "QQQ"
    assert map_symbol("NQZ2026", m) == "QQQ"
    assert map_symbol("ES1!", m) == "SPY"
    assert map_symbol("NOPE", m) is None


def test_levels_are_percent_of_futures_ref_not_points_on_qqq():
    """45 NQ pts at 20_000 is 0.225% — that % is what QQQ gets, not 45 QQQ points."""
    a = Alert(event="order_fill", ticker="NQ1!", meta={"tp1": 15, "tp2": 30, "sl": 45, "ref": 20000.0})
    lev = levels_from_alert(a, _cfg())
    assert lev.source == "meta"
    assert abs(lev.sl_pct - 45 / 20000) < 1e-12
    assert abs(lev.tp1_pct - 15 / 20000) < 1e-12
    tqqq = levels_from_alert(a, _cfg(leverage_factor=3.0))
    assert abs(tqqq.sl_pct - 3 * 45 / 20000) < 1e-12


def test_notional_sizing_and_max_clamp():
    cfg = _cfg(sizing_mode="notional", notional_per_contract_usd=20000.0, max_position_shares=400)
    spc = shares_per_contract(cfg, 500.0)  # 20000/500 = 40 QQQ per NQ
    assert abs(spc - 40.0) < 1e-9
    assert target_shares(5, spc, cfg.max_position_shares) == 200
    assert target_shares(20, spc, cfg.max_position_shares) == 400  # clamp
    assert target_shares(-2, spc, cfg.max_position_shares) == -80


def test_plan_mirror_cannot_flip_equities_in_one_order():
    acts = plan_mirror(40, -40, protective_stop_price=99.0)
    kinds = [a.kind for a in acts]
    assert kinds[:2] == ["close", "market"]
    assert acts[0].purpose == "reverse" and acts[1].purpose == "reverse"
    assert any(a.kind == "stop" and a.side == "buy" for a in acts)


def test_plan_mirror_noop_when_already_in_sync():
    acts = plan_mirror(0, 0)
    assert len(acts) == 1 and acts[0].kind == "noop"


def test_parse_alert_rejects_unsubstituted_placeholders():
    with pytest.raises(AlertParseError, match="placeholders"):
        parse_alert('{"event":"order_fill","ticker":"{{ticker}}","secret":"x"}', expected_secret="x")


def test_parse_alert_short_signs_position_and_checks_secret():
    body = json.dumps({
        "secret": "s3cret", "event": "order_fill", "ticker": "NQ1!",
        "action": "sell", "contracts": "5", "order_id": "Short",
        "position_size": "5", "market_position": "short",
        "prev_market_position": "flat", "order_price": "24700",
        "meta": "sys=RATE;side=short;sl=45;ref=24700",
    })
    a = parse_alert(body, expected_secret="s3cret")
    assert a.position_size == -5 and a.is_entry
    with pytest.raises(AlertParseError, match="secret"):
        parse_alert(body, expected_secret="wrong")


def test_json_text_events_require_a_secret_but_bare_alert_text_stays_legacy():
    with pytest.raises(AlertParseError, match="secret"):
        parse_alert('{"event":"text","text":"dashboard injection"}', expected_secret="s3cret")
    alert = parse_alert(json.dumps({"event": "text", "text": "operator note", "secret": "s3cret"}),
                        expected_secret="s3cret")
    assert alert.event == "text" and alert.raw.get("secret") is None
    legacy = parse_alert("plain TradingView alert() note", expected_secret="s3cret")
    assert legacy.event == "text" and legacy.meta["text"] == "plain TradingView alert() note"


def test_settings_defaults_to_loopback_bind():
    assert Settings().host == "127.0.0.1"


def test_journal_update_order_rejects_unknown_column_names(tmp_path):
    from icarus_bridge.journal import Journal
    journal = Journal(str(tmp_path / "bridge.db"))
    try:
        row = journal.add_order(None, "QQQ", "buy", 1, "market", "test")
        journal.update_order(row, status="filled")
        assert journal.recent_orders(1)[0]["status"] == "filled"
        with pytest.raises(ValueError, match="unsupported order fields"):
            journal.update_order(row, **{"status=1; DROP TABLE orders; --": 1})
        assert journal.recent_orders(1)[0]["status"] == "filled"
    finally:
        journal.close()


@pytest.fixture
def bridge_client(tmp_path):
    from fastapi.testclient import TestClient
    from icarus_bridge.brokers.shadow import ShadowBroker
    from icarus_bridge.journal import Journal
    from icarus_bridge.webhook import create_app
    journal = Journal(str(tmp_path / "bridge.db"))
    cfg = Settings(webhook_secret="s3cret", admin_token="admin-token",
                   execution_mode="shadow", host="127.0.0.1")
    app = create_app(cfg, broker=ShadowBroker(), journal=journal)
    try:
        yield TestClient(app), journal
    finally:
        journal.close()


def test_webhook_parse_errors_never_log_the_secret(bridge_client):
    client, journal = bridge_client
    secret = "s3cret-sentinel"
    response = client.post("/webhook", content=(
        '{"event":"order_fill","secret":"' + secret + '","ticker":').encode("utf-8"),
        headers={"content-type": "application/json"})
    assert response.status_code == 200 and response.json()["ok"] is False
    assert all(secret not in row["msg"] for row in journal.recent_log(50))
    public = client.get("/status/public")
    assert public.status_code == 200 and secret not in public.text


def test_webhook_rejects_oversized_bodies(bridge_client):
    client, _ = bridge_client
    response = client.post("/webhook", content=b"x" * 1_000_001)
    assert response.status_code == 413


def test_webhook_allowlist_ignores_spoofed_forwarded_ip(bridge_client):
    client, journal = bridge_client
    client.app.state.cfg.enforce_ip_allowlist = True
    client.app.state.cfg.allowed_ips = ["52.89.214.238"]
    # The TestClient peer is not loopback, so it cannot authorise itself by
    # supplying TradingView's address in a proxy header.
    response = client.post("/webhook", content=b"{}",
                           headers={"x-forwarded-for": "52.89.214.238"})
    assert response.status_code == 403
    assert journal.recent_alerts(5) == []


def test_admin_auth_uses_strict_bearer_scheme_and_constant_time_check(bridge_client):
    client, _ = bridge_client
    assert client.get("/status", headers={"authorization": "Token admin-token"}).status_code == 401
    assert client.get("/status", headers={"authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/status", headers={"authorization": "bearer admin-token"}).status_code == 200
    assert client.get("/status", headers={"authorization": "Bearer admin-token"}).status_code == 200


def test_settings_load_uses_plant_env_across_restart(tmp_path, monkeypatch):
    plant = tmp_path / "plant"
    repo = tmp_path / "repo"
    plant.mkdir()
    repo.mkdir()
    (plant / ".env").write_text(
        "PORT=9191\nADMIN_TOKEN=plant-admin\nWEBHOOK_SECRET=plant-webhook\nEXECUTION_MODE=shadow\n",
        encoding="utf-8",
    )
    (repo / ".env").write_text(
        "PORT=9292\nADMIN_TOKEN=repo-admin\nWEBHOOK_SECRET=repo-webhook\nEXECUTION_MODE=mirror\n",
        encoding="utf-8",
    )

    for key in ("PORT", "ADMIN_TOKEN", "WEBHOOK_SECRET", "EXECUTION_MODE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("ICARUS_HOME", str(plant))
    monkeypatch.chdir(repo)

    cfg = Settings.load()
    assert cfg.port == 9191
    assert cfg.admin_token == "plant-admin"
    assert cfg.webhook_secret == "plant-webhook"
    assert cfg.execution_mode == "shadow"

    # Explicit environment remains the highest-priority operational override.
    monkeypatch.setenv("ADMIN_TOKEN", "process-admin")
    assert Settings.load().admin_token == "process-admin"


def test_serve_refuses_non_loopback_bind_with_default_secrets(monkeypatch):
    from types import SimpleNamespace
    from icarus_bridge import cli

    monkeypatch.setattr(cli.Settings, "load", classmethod(
        lambda cls: Settings(host="0.0.0.0", webhook_secret="change-me", admin_token="change-me-too")))
    args = SimpleNamespace(port=None, mode=None, tunnel="none")
    assert cli.cmd_serve(args) == 2


def test_bridge_dashboard_escapes_alert_controlled_fields():
    from pathlib import Path

    html = (Path(__file__).resolve().parents[1] / "icarus_bridge/dashboard.html").read_text(encoding="utf-8")
    assert '${a.system||a.event}' not in html
    assert '${esc(a.system||a.event)}' in html
    assert '${esc(a.action||a.event)}' in html
    assert '${esc(a.status)}' in html
    assert '${esc(o.kind)}' in html and '${esc(o.status)}' in html
    assert '<td>${o.kind}</td>' not in html
    assert '${esc(sym)}' in html and "${esc(st.system||'OTHER')}" in html
    assert "'stop: '+esc(st.stop_tag)" in html
    assert '${esc(r.action)}' in html and '${esc(r.order_id)}' in html
    assert 'esc(p.symbol)' in html and 'esc(p.qty)' in html and 'esc(k)' in html
    assert "esc(a.contracts??'')" in html and "esc(a.position_size??'')" in html
    assert 'esc(l.level)' in html
    for raw in ('${sym}', 'class="chip ${st.system||\'OTHER\'}"', "'stop: '+st.stop_tag", '${r.action}', '${r.order_id}', "p.symbol+' '"):
        assert raw not in html


def test_public_dict_recognizes_every_placeholder_secret():
    cfg = Settings(webhook_secret="replace-me", admin_token="replace-me-too")
    view = cfg.public_dict()
    assert view["webhook_secret"] == "DEFAULT — change it"
    assert view["admin_token"] == "DEFAULT — change it"
    assert cfg.uses_default_secrets() is True


def test_admin_simulate_rejects_oversized_bodies(bridge_client):
    client, _ = bridge_client
    response = client.post("/admin/simulate", content=b"x" * 1_000_001,
                           headers={"authorization": "Bearer admin-token"})
    assert response.status_code == 413


def test_bare_text_is_journaled_but_not_exposed_on_public_status(bridge_client):
    client, journal = bridge_client
    response = client.post("/webhook", content=b"operator note without a secret")
    assert response.status_code == 200 and response.json()["status"] == "journaled"
    public = client.get("/status/public").json()
    assert all(a.get("event") != "text" for a in public["alerts"])
    # A legacy/forged raw key cannot promote itself into the public feed.
    journal.add_alert({"event": "text", "raw": {"_authenticated": True},
                       "comment": "forged"}, None, "journaled")
    public = client.get("/status/public").json()
    assert all(a.get("comment") != "forged" for a in public["alerts"])
    admin = client.get("/status", headers={"authorization": "Bearer admin-token"}).json()
    assert any(a.get("event") == "text" for a in admin["recent_alerts"])

    # Authenticated JSON text is still a public alert; only the unverifiable
    # bare-text legacy path is filtered.
    authenticated = client.post("/webhook", json={
        "secret": "s3cret", "event": "text", "comment": "authenticated note",
    })
    assert authenticated.status_code == 200 and authenticated.json()["status"] == "journaled"
    public = client.get("/status/public").json()
    assert any(a.get("event") == "text" and a.get("comment") == "authenticated note"
               for a in public["alerts"])

    # A corrupt historical raw blob must not take down the public feed.
    corrupt_id = journal.add_alert({"event": "text", "raw": {}}, None, "journaled")
    journal._exec("UPDATE alerts SET raw='not-json' WHERE id=?", (corrupt_id,))
    assert client.get("/status/public").status_code == 200


def test_public_projection_pages_past_unauthenticated_text(bridge_client):
    _, journal = bridge_client
    order_id = journal.add_alert({"event": "order_fill", "raw": {}}, "QQQ", "executed")
    for i in range(120):
        journal.add_alert({"event": "text", "comment": f"legacy {i}", "raw": {}}, None, "journaled")
    public = journal.recent_public_alerts(5)
    assert any(a["id"] == order_id for a in public)
    assert journal.recent_public_alerts(0) == []
