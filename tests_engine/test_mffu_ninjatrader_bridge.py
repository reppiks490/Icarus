import pytest

from icarus_engine.mffu_ninjatrader_bridge import MffuBridge


def config():
    return {
        "connection_id": "mffu_eval_50k",
        "program": "Rapid EOD",
        "stage": "Evaluation",
        "size_usd": 50000,
        "variant": "Default: no Daily Loss Limit",
        "account_name": "Sim101",
        "owner_attested": True,
    }


def snapshot(**overrides):
    row = {
        "schema_version": "icarus.mffu-ninjatrader/1",
        "platform": "NinjaTrader",
        "connection_name": "My NinjaTrader",
        "connected": True,
        "account_name": "Sim101",
        "account_type": "Simulation",
        "currency": "USD",
        "cash": 50000.0,
        "net_liquidation": 50000.0,
        "unrealized_pnl": 0.0,
        "buying_power": 50000.0,
        "initial_margin": 0.0,
        "maintenance_margin": 0.0,
        "intraday_margin": 0.0,
        "excess_initial_margin": 50000.0,
        "excess_maintenance_margin": 50000.0,
        "excess_intraday_margin": 50000.0,
        "positions": [],
        "open_orders": [],
    }
    row.update(overrides)
    return row


def paired(clock):
    bridge = MffuBridge(clock=clock)
    result = bridge.pair(config())
    token = bridge.exchange(result["pairing_code"])["bridge_token"]
    return bridge, token


def test_pairing_is_single_use_and_owner_gated():
    bridge = MffuBridge(clock=lambda: 1000)
    with pytest.raises(ValueError):
        bridge.pair(dict(config(), owner_attested=False))
    code = bridge.pair(config())["pairing_code"]
    bridge.exchange(code)
    with pytest.raises(ValueError):
        bridge.exchange(code)


def test_new_pair_supersedes_old_bridge_token():
    bridge = MffuBridge(clock=lambda: 1000.0)
    old_code=bridge.pair(config())["pairing_code"]
    old_token=bridge.exchange(old_code)["bridge_token"]
    new_code=bridge.pair(config())["pairing_code"]
    new_token=bridge.exchange(new_code)["bridge_token"]
    with pytest.raises(PermissionError):
        bridge.ingest(old_token,snapshot())
    assert bridge.ingest(new_token,snapshot())["connection_status"]=="CONNECTED_SIMULATED"


def test_only_fresh_ninjatrader_simulation_is_reported_and_never_armed():
    now = [1000.0]
    bridge, token = paired(lambda: now[0])
    result = bridge.ingest(token, snapshot())
    assert result["connection_status"] == "CONNECTED_SIMULATED"
    assert result["account_identity_verified_by_firm"] is False
    assert result["execution_authorized"] is False
    assert result["armed"] is False
    assert result["order_route"] == "NOT_IMPLEMENTED"
    assert result["account_margin_readback_available"] is True
    assert result["account"]["buying_power"] == 50000.0
    assert result["per_contract_margin_verified"] is False
    assert result["asset_eligibility_filter_active"] is False
    preview = result["public_rule_preview"]
    assert preview["status"] == "UNVERIFIED_DISPLAY_ONLY"
    assert preview["limits"]["max_minis"] == 3
    assert preview["limits"]["max_micros"] == 30
    assert preview["execution_authorized"] is False
    assert bridge.commands(token) == {"commands": [], "execution_authorized": False}
    now[0] += 6
    stale = bridge.status()
    assert stale["connection_status"] == "DISCONNECTED_OR_STALE"
    assert stale["armed"] is False


@pytest.mark.parametrize("changes", [
    {"account_type": "Live"},
    {"account_name": "WrongAccount"},
    {"connection_name": "Other Connection"},
    {"platform": "Tradovate"},
])
def test_unqualified_platform_or_account_is_rejected(changes):
    bridge, token = paired(lambda: 1000.0)
    with pytest.raises(ValueError):
        bridge.ingest(token, snapshot(**changes))


def test_disconnected_snapshot_clears_account_and_stays_blocked():
    bridge, token = paired(lambda: 1000.0)
    result = bridge.ingest(token, snapshot(connected=False))
    assert result["connection_status"] == "DISCONNECTED_OR_STALE"
    assert result["account"] is None
    assert result["execution_authorized"] is False


def test_expired_pair_code_is_rejected():
    now = [1000.0]
    bridge = MffuBridge(clock=lambda: now[0])
    code = bridge.pair(config())["pairing_code"]
    now[0] += 301
    with pytest.raises(ValueError):
        bridge.exchange(code)
