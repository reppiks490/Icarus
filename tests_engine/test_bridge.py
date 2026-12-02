# Grok (xAI) — 2026-09-20. Whole file. Bridge mapping / planner / alert parser — no Alpaca, no network.
"""icarus_bridge money path, offline."""
from __future__ import annotations

import json
import pytest

from icarus_bridge.config import Settings
from icarus_bridge.brokers.shadow import ShadowBroker
from icarus_bridge.executor import ExecutionEngine, plan_mirror
from icarus_bridge.journal import Journal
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


def test_bridge_defaults_are_loopback_and_fail_closed(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for key in ("HOST", "WEBHOOK_SECRET", "ADMIN_TOKEN", "ALLOW_REMOTE_BIND", "ICARUS_HOME"):
        monkeypatch.delenv(key, raising=False)
    cfg = Settings.load()
    assert cfg.host == "127.0.0.1"
    assert cfg.webhook_secret == "" and cfg.admin_token == ""
    with pytest.raises(ValueError, match="WEBHOOK_SECRET"):
        cfg.validate_startup()


def test_bridge_refuses_live_alpaca_before_importing_the_sdk():
    cfg = Settings(execution_mode="mirror", alpaca_paper=False,
                   webhook_secret="real-webhook", admin_token="real-admin")
    with pytest.raises(ValueError, match="ALPACA_PAPER"):
        cfg.validate_execution_authority()
    with pytest.raises(ValueError, match="ALPACA_PAPER"):
        cfg.validate_startup()
    # Shadow mode is explicitly allowed to inspect a live-key configuration
    # because it never constructs an Alpaca client or submits an order.
    shadow = Settings(execution_mode="shadow", alpaca_paper=False,
                      webhook_secret="real-webhook", admin_token="real-admin")
    shadow.validate_startup()


def test_bridge_requires_explicit_remote_bind_opt_in():
    cfg = Settings(host="0.0.0.0", webhook_secret="real-webhook", admin_token="real-admin")
    with pytest.raises(ValueError, match="non-loopback"):
        cfg.validate_startup()
    cfg.allow_remote_bind = True
    cfg.validate_startup()


def test_fill_idempotency_survives_a_bridge_restart(tmp_path):
    # Disable the short window so only the durable claim can produce the duplicate.
    cfg = _cfg(execution_mode="shadow", webhook_secret="webhook", admin_token="admin", dedup_window_sec=-1)
    path = str(tmp_path / "bridge.db")
    alert = Alert(
        event="order_fill", ticker="NQ1!", action="buy", contracts=1,
        # Longer than the old 256-character storage truncation.
        order_id="Long-" + "x" * 300, position_size=1, market_position="long",
        prev_market_position="flat", time="2026-12-02T10:00:00Z",
        meta={"ref": 20000.0, "tp1": 15, "tp2": 30, "sl": 45},
    )
    journal = Journal(path)
    try:
        first = ExecutionEngine(cfg, ShadowBroker(prices={"QQQ": 500.0}), journal).handle_alert(alert)
        assert first.status == "executed"
    finally:
        journal.close()

    replay_journal = Journal(path)
    try:
        replay = ExecutionEngine(cfg, ShadowBroker(prices={"QQQ": 500.0}), replay_journal).handle_alert(alert)
        assert replay.status == "duplicate"
        assert "restart" in replay.note
        simulated = ExecutionEngine(cfg, ShadowBroker(prices={"QQQ": 500.0}), replay_journal).handle_alert(
            alert, simulated=True
        )
        assert simulated.status == "executed"
    finally:
        replay_journal.close()


def test_fill_claim_release_is_atomic_and_executed_claims_stay_locked(tmp_path):
    journal = Journal(str(tmp_path / "claims.db"))
    key = "fill|NQ1!|2026-12-02T10:00:00Z|Long|buy|1.0|1.0"
    try:
        assert journal.claim_fill(key) is True
        journal.add_alert({"event": "order_fill", "ticker": "NQ1!", "action": "buy",
                           "raw": {"_dedup_key": key}}, "QQQ", "processing")
        assert journal.release_fill_claim(key) is True
        assert journal.held_fill_claims() == []
        assert journal.claim_fill(key) is True

        journal.add_alert({"event": "order_fill", "ticker": "NQ1!", "action": "buy",
                           "raw": {"_dedup_key": key + "-executed"}}, "QQQ", "executed")
        assert journal.release_fill_claim(key + "-executed") is False
    finally:
        journal.close()


def test_released_claim_allows_engine_retry_and_success_retires_claim(tmp_path):
    cfg = _cfg(execution_mode="shadow", webhook_secret="webhook", admin_token="admin", dedup_window_sec=-1)
    journal = Journal(str(tmp_path / "retry.db"))
    alert = Alert(
        event="order_fill", ticker="NQ1!", action="buy", contracts=1,
        order_id="Long", position_size=1, market_position="long",
        prev_market_position="flat", time="2026-12-02T10:00:00Z",
        meta={"ref": 20000.0, "tp1": 15, "tp2": 30, "sl": 45},
    )
    try:
        assert journal.claim_fill(alert.dedup_key()) is True
        journal.add_alert({"event": "order_fill", "ticker": "NQ1!", "action": "buy",
                           "raw": {"_dedup_key": alert.dedup_key()}}, "QQQ", "processing")
        assert journal.release_fill_claim(alert.dedup_key()) is True
        result = ExecutionEngine(cfg, ShadowBroker(prices={"QQQ": 500.0}), journal).handle_alert(alert)
        assert result.status == "executed"
        assert journal.held_fill_claims() == []
        replay = ExecutionEngine(cfg, ShadowBroker(prices={"QQQ": 500.0}), journal).handle_alert(alert)
        assert replay.status == "duplicate"
    finally:
        journal.close()


def test_fill_claims_cli_accepts_the_digest_it_prints(tmp_path, capsys):
    from icarus_bridge.cli import main as bridge_main

    path = str(tmp_path / "cli.db")
    key = "fill|NQ1!|2026-12-02T10:00:00Z|Long|buy|1|1"
    journal = Journal(path)
    try:
        assert journal.claim_fill(key) is True
    finally:
        journal.close()
    assert bridge_main(["fill-claims", "--db", path]) == 0
    claims = json.loads(capsys.readouterr().out)
    assert len(claims) == 1 and len(claims[0]["dedup_key"]) == 64
    assert bridge_main(["release-fill", claims[0]["dedup_key"], "--digest", "--db", path]) == 0
    check = Journal(path)
    try:
        assert check.held_fill_claims() == []
    finally:
        check.close()


def test_journal_backfills_legacy_executed_fill_signatures(tmp_path):
    import sqlite3

    path = tmp_path / "legacy.db"
    key = "fill|NQ1!|2026-12-02T10:00:00Z|Long|buy|1|1"
    connection = sqlite3.connect(path)
    connection.execute(
        """CREATE TABLE alerts (
           id INTEGER PRIMARY KEY AUTOINCREMENT, received_at REAL NOT NULL,
           event TEXT, ticker TEXT, symbol TEXT, system TEXT, action TEXT, contracts REAL,
           order_id TEXT, comment TEXT, order_price REAL, position_size REAL, market_position TEXT,
           tv_time TEXT, meta TEXT, raw TEXT, status TEXT, note TEXT
        )"""
    )
    connection.execute(
        "INSERT INTO alerts(received_at,event,ticker,symbol,action,contracts,order_id,position_size,raw,status) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        (1.0, "order_fill", "NQ1!", "QQQ", "buy", 1, "Long", 1,
         json.dumps({"_dedup_key": key}), "executed"),
    )
    connection.commit()
    connection.close()

    journal = Journal(str(path))
    try:
        assert journal.attempted_dedup_key(key) is True
        assert journal.claim_fill(key) is False
        replay = ExecutionEngine(
            _cfg(execution_mode="shadow", webhook_secret="webhook", admin_token="admin", dedup_window_sec=-1),
            ShadowBroker(prices={"QQQ": 500.0}), journal,
        ).handle_alert(Alert(
            event="order_fill", ticker="NQ1!", action="buy", contracts=1,
            order_id="Long", position_size=1, market_position="long",
            prev_market_position="flat", time="2026-12-02T10:00:00Z",
            meta={"ref": 20000.0, "tp1": 15, "tp2": 30, "sl": 45},
        ))
        assert replay.status == "duplicate"
    finally:
        journal.close()


def test_fill_claim_is_unique_across_two_connections(tmp_path):
    path = str(tmp_path / "shared.db")
    first, second = Journal(path), Journal(path)
    key = "fill|NQ1!|2026-12-02T10:00:00Z|Long|buy|1.0|1.0"
    try:
        assert first.claim_fill(key) is True
        assert second.claim_fill(key) is False
    finally:
        first.close()
        second.close()
