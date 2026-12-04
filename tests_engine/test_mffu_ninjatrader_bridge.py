import sqlite3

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
        "connection_mode": "Simulation",
        "connected": True,
        "account_name": "Sim101",
        "account_type": "Simulation",
        "currency": "USD",
        "cash": 50000.0,
        "net_liquidation": 50000.0,
        "unrealized_pnl": 0.0,
        "realized_pnl": 250.0,
        "gross_realized_pnl": 255.0,
        "buying_power": 50000.0,
        "initial_margin": 0.0,
        "maintenance_margin": 0.0,
        "intraday_margin": 0.0,
        "excess_initial_margin": 50000.0,
        "excess_maintenance_margin": 50000.0,
        "excess_intraday_margin": 50000.0,
        "positions": [],
        "open_orders": [],
        "execution_count": 0,
    }
    row.update(overrides)
    return row


def paired(clock, order_gateway_path=None):
    bridge = MffuBridge(clock=clock, order_gateway_path=order_gateway_path)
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


def test_account_usage_counts_fresh_positions_and_working_orders_without_qualifying_them():
    bridge, token = paired(lambda: 1000.0)
    result = bridge.ingest(token, snapshot(
        positions=[{
            "instrument": "MNQ 03-27", "quantity": 2,
            "average_price": 20000.0, "market_position": "Long",
        }],
        open_orders=[{
            "instrument": "MNQ 03-27", "name": "entry", "state": "Working", "quantity": 1,
        }],
    ))
    usage = result["account_usage_verification"]
    assert usage["status"] == "PARTIAL_READBACK_ONLY"
    assert usage["open_position_count"] == 1
    assert usage["working_order_count"] == 1
    assert usage["current_session_execution_count"] == 0
    assert usage["execution_history_scope"] == "CURRENT_NINJATRADER_SESSION_ONLY"
    assert usage["simulation_connection_mode_verified"] is True
    assert usage["full_account_usage_verified"] is False
    assert usage["execution_authorized"] is False


def test_current_session_execution_count_is_validated_without_coercion():
    bridge, token = paired(lambda: 1000.0)
    for value in (-1, 100001, True, 1.5):
        with pytest.raises(ValueError):
            bridge.ingest(token, snapshot(execution_count=value))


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
    usage = result["account_usage_verification"]
    assert usage["status"] == "PARTIAL_READBACK_ONLY"
    assert usage["open_position_count"] == 0
    assert usage["working_order_count"] == 0
    assert usage["current_session_execution_count"] == 0
    assert usage["execution_history_scope"] == "CURRENT_NINJATRADER_SESSION_ONLY"
    assert "buying_power" in usage["reported_metrics"]
    assert "realized_pnl" in usage["reported_metrics"]
    assert "daily_realized_pnl_and_mffu_session_reset_alignment" in usage["missing_for_full_verification"]
    assert "complete_execution_history_and_reconciliation_to_icarus_strategy_ledger" in usage["missing_for_full_verification"]
    assert usage["full_account_usage_verified"] is False
    assert result["per_contract_margin_verified"] is False
    assert result["asset_eligibility_filter_active"] is False
    preview = result["public_rule_preview"]
    assert preview["status"] == "UNVERIFIED_DISPLAY_ONLY"
    assert preview["limits"]["max_minis"] == 3
    assert preview["limits"]["max_micros"] == 30
    assert preview["execution_authorized"] is False
    assert bridge.commands(token) == {
        "commands": [], "execution_authorized": False, "orders_blocked": True,
        "durable_gateway_configured": False, "durable_gateway_available": False,
        "command_queue_enabled": False,
        "durable_command_count": 0, "delivery_enabled": False,
        "reason": "QUALIFICATION_POLICY_RECONCILIATION_AND_ORDER_TRANSPORT_UNIMPLEMENTED",
    }
    now[0] += 6
    stale = bridge.status()
    assert stale["connection_status"] == "DISCONNECTED_OR_STALE"
    assert stale["armed"] is False
    assert stale["account_usage_verification"]["status"] == "UNAVAILABLE"
    assert stale["account_usage_verification"]["full_account_usage_verified"] is False


def test_durable_order_gateway_is_configured_but_stays_disarmed(tmp_path):
    bridge = MffuBridge(clock=lambda: 100.0,
                        order_gateway_path=tmp_path / "gateway.sqlite3")
    result = bridge.pair(config())
    token = bridge.exchange(result["pairing_code"])["bridge_token"]
    command_response = bridge.commands(token)
    assert command_response["durable_gateway_configured"] is True
    assert command_response["durable_gateway_available"] is True
    assert command_response["command_queue_enabled"] is False
    assert command_response["durable_command_count"] == 0
    assert command_response["commands"] == []
    assert command_response["delivery_enabled"] is False
    assert command_response["execution_authorized"] is False
    assert (tmp_path / "gateway.sqlite3").exists()


def test_optional_gateway_storage_failure_keeps_readback_bridge_available(tmp_path):
    invalid_path = tmp_path / "is-a-directory"
    invalid_path.mkdir()
    bridge = MffuBridge(clock=lambda: 100.0, order_gateway_path=invalid_path)
    result = bridge.pair(config())
    token = bridge.exchange(result["pairing_code"])["bridge_token"]
    response = bridge.commands(token)
    assert response["commands"] == []
    assert response["durable_gateway_configured"] is False
    assert response["execution_authorized"] is False


def test_runtime_gateway_storage_failure_keeps_commands_and_status_fail_closed(tmp_path):
    bridge = MffuBridge(clock=lambda: 100.0,
                        order_gateway_path=tmp_path / "gateway.sqlite3")
    result = bridge.pair(config())
    token = bridge.exchange(result["pairing_code"])["bridge_token"]

    def unavailable():
        raise sqlite3.OperationalError("private storage detail")

    bridge._order_gateway.snapshot = unavailable
    command_response = bridge.commands(token)
    status = bridge.status()
    assert command_response["commands"] == []
    assert command_response["durable_gateway_available"] is False
    assert command_response["durable_command_count"] is None
    assert command_response["execution_authorized"] is False
    assert command_response["delivery_enabled"] is False
    assert command_response["reason"] == "ORDER_GATEWAY_UNAVAILABLE"
    assert "private storage detail" not in str(command_response)
    assert status["durable_order_gateway_available"] is False
    assert status["execution_authorized"] is False


@pytest.mark.parametrize("changes", [
    {"account_type": "Live"},
    {"connection_mode": "Live"},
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



def strategy_intent(intent_id="MNQ:run-1:1", **overrides):
    row = {
        "schema_version": "icarus.strategy-order-intent/1",
        "intent_id": intent_id,
        "sequence": 1,
        "source": "PulseStrategy",
        "asset": "MNQ",
        "bar_index": 12,
        "bar_ts": 1700000000,
        "method": "entry",
        "args": {"id": "Long", "direction": 1, "qty": 1, "limit": None},
        "execution_authorized": False,
    }
    row.update(overrides)
    return row


def test_strategy_proposals_are_visible_but_never_become_commands(tmp_path):
    bridge, token = paired(lambda: 1000.0, tmp_path / "gateway.sqlite3")
    bridge.mark_strategy_intent_observer_attached(True)
    bridge.ingest(token, snapshot())

    accepted = bridge.observe_intent(strategy_intent())
    status = bridge.status()

    assert accepted == {
        "accepted": True,
        "intent_id": "MNQ:run-1:1",
        "status": "OBSERVED_ONLY_BLOCKED",
        "duplicate": False,
        "execution_authorized": False,
        "orders_blocked": True,
    }
    assert status["strategy_intent_observer"] == "ATTACHED"
    assert status["strategy_intent_count"] == 1
    last_intent = status["last_strategy_intent"]
    assert {key: last_intent[key] for key in (
        "intent_id", "source", "asset", "method", "received_at", "status"
    )} == {
        "intent_id": "MNQ:run-1:1",
        "source": "PulseStrategy",
        "asset": "MNQ",
        "method": "entry",
        "received_at": 1000.0,
        "status": "OBSERVED_ONLY_BLOCKED",
    }
    assert last_intent["preflight_status"] == "BLOCKED"
    assert "NINJATRADER_ORDER_AND_FILL_RECONCILIATION_NOT_IMPLEMENTED" in last_intent["preflight_blockers"]
    assert "ACCOUNT_RISK_FIELD_MISSING:daily_realized_pnl" in last_intent["preflight_blockers"]
    assert "ACCOUNT_RISK_FIELD_MISSING:high_water_equity" in last_intent["preflight_blockers"]
    assert "ACCOUNT_RISK_FIELD_MISSING:available_margin" in last_intent["preflight_blockers"]
    assert last_intent["projected_exposure"]["mini_equivalent"] == 0.1
    assert "args" not in last_intent
    assert status["order_route"] == "NOT_IMPLEMENTED"
    assert bridge.commands(token)["commands"] == []
    assert bridge.commands(token)["execution_authorized"] is False


def test_strategy_proposal_ids_are_durable_idempotent_and_bounded_to_fresh_account_session(tmp_path):
    path = tmp_path / "gateway.sqlite3"
    bridge, token = paired(lambda: 1000.0, path)
    bridge.ingest(token, snapshot())
    row = strategy_intent()

    assert bridge.observe_intent(row)["accepted"] is True
    duplicate = bridge.observe_intent(row)
    assert duplicate["duplicate"] is True
    changed = dict(row, args={"id": "Long", "direction": 1, "qty": 2, "limit": None})
    conflict = bridge.observe_intent(changed)
    assert conflict["accepted"] is False
    assert conflict["reason"] == "STRATEGY_INTENT_ID_CONFLICT"
    assert bridge.status()["strategy_intent_count"] == 1

    restarted, restarted_token = paired(lambda: 1000.0, path)
    restarted.ingest(restarted_token, snapshot())
    assert restarted.observe_intent(row)["duplicate"] is True
    assert restarted.status()["strategy_intent_count"] == 1

    bridge.ingest(token, snapshot(connected=False))
    assert bridge.status()["strategy_intent_count"] == 0


def test_strategy_proposals_reject_invalid_schemas_without_pausing_the_runtime():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())
    row = strategy_intent()
    row["execution_authorized"] = True

    result = bridge.observe_intent(row)

    assert result["accepted"] is False
    assert result["execution_authorized"] is False
    assert bridge.status()["strategy_intent_count"] == 0


def test_proposals_are_rejected_without_fresh_mffu_simulation():
    bridge, _token = paired(lambda: 1000.0)
    result = bridge.observe_intent(strategy_intent())
    assert result["accepted"] is False
    assert result["reason"] == "FRESH_MFFU_SIMULATION_SESSION_REQUIRED"



def test_proposal_preflight_blocks_unlisted_roots_without_exposing_strategy_arguments(tmp_path):
    bridge, token = paired(lambda: 1000.0, tmp_path / "gateway.sqlite3")
    bridge.ingest(token, snapshot())
    row = strategy_intent(asset="ZB")

    assert bridge.observe_intent(row)["accepted"] is True
    latest = bridge.status()["last_strategy_intent"]
    assert latest["preflight_status"] == "BLOCKED"
    assert "MFFU_INSTRUMENT_NOT_ON_CURRENT_FIRM_LIST" in latest["preflight_blockers"]
    assert "args" not in latest
    assert bridge.status()["execution_authorized"] is False


def test_strategy_proposal_rejected_safely_without_durable_store():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())
    result = bridge.observe_intent(strategy_intent())
    assert result == {"accepted": False, "reason": "DURABLE_INTENT_STORE_UNAVAILABLE",
                      "execution_authorized": False}


def test_strategy_proposal_storage_failure_does_not_return_accepted(tmp_path):
    bridge, token = paired(lambda: 1000.0, tmp_path / "gateway.sqlite3")
    bridge.ingest(token, snapshot())

    def unavailable(**_kwargs):
        raise sqlite3.OperationalError("private storage detail")

    assert bridge._order_gateway is not None
    bridge._order_gateway.record_strategy_intent = unavailable
    result = bridge.observe_intent(strategy_intent())
    assert result == {"accepted": False, "reason": "DURABLE_INTENT_STORE_UNAVAILABLE",
                      "execution_authorized": False}
    assert "private storage detail" not in str(result)
    assert bridge.status()["strategy_intent_count"] == 0


def test_strategy_proposal_status_and_storage_drop_unknown_secret_arguments(tmp_path):
    bridge, token = paired(lambda: 1000.0, tmp_path / "gateway.sqlite3")
    bridge.ingest(token, snapshot())
    row = strategy_intent(args={"id": "Long", "direction": 1, "qty": 1, "limit": None,
                                "comment": "PRIVATE COMMENT", "api_key": "SECRET"})
    assert bridge.observe_intent(row)["accepted"] is True
    assert "PRIVATE COMMENT" not in str(bridge.status())
    assert "SECRET" not in str(bridge.status())
    with sqlite3.connect(tmp_path / "gateway.sqlite3") as db:
        stored = db.execute("SELECT payload_json FROM strategy_intents").fetchone()[0]
    assert "PRIVATE COMMENT" not in stored and "SECRET" not in stored


def test_invalid_strategy_argument_returns_bounded_rejection_without_raising(tmp_path):
    bridge, token = paired(lambda: 1000.0, tmp_path / "gateway.sqlite3")
    bridge.ingest(token, snapshot())
    invalid = strategy_intent(args={"id": "Long", "direction": 1, "qty": 0, "limit": None})
    result = bridge.observe_intent(invalid)
    assert result == {"accepted": False, "reason": "INVALID_INTENT_ARGUMENTS",
                      "execution_authorized": False}
    assert bridge.status()["strategy_intent_count"] == 0



def account_event(kind="ORDER_UPDATE", **overrides):
    row = {
        "schema_version": "icarus.mffu-ninjatrader-event/1",
        "event_id": "order-event-1",
        "kind": kind,
        "account_name": "Sim101",
        "instrument": "MNQ 03-27",
        "order_id": "order-1",
        "execution_id": None,
        "observed_at_utc": "1970-01-01T00:16:40Z",
        "order_state": "Working",
        "action": "Buy",
        "order_type": "Market",
        "quantity": 1,
        "filled": 0,
        "execution_quantity": None,
        "execution_operation": None,
        "price": None,
        "average_fill_price": 0.0,
        "limit_price": None,
        "stop_price": None,
    }
    if kind == "EXECUTION_UPDATE":
        row.update({
            "execution_id": "execution-1",
            "order_state": "Filled",
            "filled": 1,
            "execution_quantity": 1,
            "execution_operation": "Add",
            "price": 20000.0,
            "average_fill_price": 20000.0,
        })
    row.update(overrides)
    return row


def test_order_and_execution_events_are_readback_only_and_deduplicated():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())

    accepted = bridge.ingest_event(token, account_event())
    duplicate = bridge.ingest_event(token, account_event())
    execution = bridge.ingest_event(token, account_event("EXECUTION_UPDATE", event_id="execution-event-1"))
    status = bridge.status()

    assert accepted == {"accepted": True, "status": "READBACK_ONLY", "execution_authorized": False}
    assert duplicate["duplicate"] is True
    assert execution["accepted"] is True
    assert status["account_lifecycle_event_count"] == 2
    assert status["account_lifecycle_events_are_readback_only"] is True
    assert status["last_account_lifecycle_event"]["kind"] == "EXECUTION_UPDATE"
    assert status["last_account_lifecycle_event"]["execution_id"] == "execution-1"
    assert status["last_account_lifecycle_event"]["execution_quantity"] == 1
    assert status["last_account_lifecycle_event"]["execution_operation"] == "Add"
    assert status["execution_authorized"] is False
    assert bridge.commands(token)["commands"] == []


def test_account_lifecycle_events_reject_wrong_account_and_stale_session():
    now = [1000.0]
    bridge, token = paired(lambda: now[0])
    bridge.ingest(token, snapshot())
    with pytest.raises(ValueError):
        bridge.ingest_event(token, account_event(account_name="OtherAccount"))
    now[0] += 6
    with pytest.raises(PermissionError):
        bridge.ingest_event(token, account_event())


@pytest.mark.parametrize("invalid", [
    {"execution_id": None},
    {"price": None},
    {"execution_quantity": None},
    {"execution_quantity": 0},
    {"execution_operation": "Unknown"},
])
def test_execution_event_requires_execution_id_price_and_positive_quantity(invalid):
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())
    with pytest.raises(ValueError):
        bridge.ingest_event(token, account_event("EXECUTION_UPDATE", **invalid))
    assert bridge.status()["account"] is None
    with pytest.raises(PermissionError):
        bridge.ingest_event(token, account_event("EXECUTION_UPDATE"))
    bridge.ingest(token, snapshot())
    assert bridge.ingest_event(token, account_event("EXECUTION_UPDATE"))["accepted"]


def test_stale_lifecycle_events_are_cleared_by_status_and_before_recovery_heartbeat():
    now = [1000.0]
    bridge, token = paired(lambda: now[0])
    bridge.ingest(token, snapshot())
    bridge.ingest_event(token, account_event())

    now[0] += 6
    stale_status = bridge.status()
    assert stale_status["account_lifecycle_event_count"] == 0
    assert stale_status["last_account_lifecycle_event"] is None

    bridge.ingest(token, snapshot())
    assert bridge.status()["account_lifecycle_event_count"] == 0


def test_stale_events_clear_even_if_heartbeat_recovers_before_status_is_read():
    now = [1000.0]
    bridge, token = paired(lambda: now[0])
    bridge.ingest(token, snapshot())
    bridge.ingest_event(token, account_event())

    now[0] += 6
    bridge.ingest(token, snapshot())
    assert bridge.status()["account_lifecycle_event_count"] == 0
    assert bridge.status()["last_account_lifecycle_event"] is None


def test_execution_removal_is_recorded_as_an_operation_not_as_a_new_fill():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())
    event = account_event(
        "EXECUTION_UPDATE",
        event_id="execution-removal-1",
        execution_quantity=0,
        execution_operation="Remove",
        quantity=None,
        filled=None,
        price=None,
        average_fill_price=None,
    )

    assert bridge.ingest_event(token, event)["accepted"] is True
    latest = bridge.status()["last_account_lifecycle_event"]
    assert latest["execution_operation"] == "Remove"
    assert latest["execution_quantity"] == 0
    assert latest["price"] is None
