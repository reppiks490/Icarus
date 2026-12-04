import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor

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
    assert result["order_route"] == "SIMULATION_EXECUTOR_PRESENT_POLICY_BLOCKED"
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
    commands = bridge.commands(token)
    assert commands["commands"] == []
    assert commands["execution_authorized"] is False
    assert commands["orders_blocked"] is True
    assert "ORDER_ROUTE_NOT_QUALIFIED" in commands["blockers"]
    now[0] += 6
    stale = bridge.status()
    assert stale["connection_status"] == "DISCONNECTED_OR_STALE"
    assert stale["armed"] is False
    assert stale["account_usage_verification"]["status"] == "UNAVAILABLE"
    assert stale["account_usage_verification"]["full_account_usage_verified"] is False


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
    assert status["order_route"] == "SIMULATION_EXECUTOR_PRESENT_POLICY_BLOCKED"
    assert bridge.commands(token)["commands"] == []
    assert bridge.commands(token)["execution_authorized"] is False


def test_fresh_simulation_and_observed_events_never_authorize_or_emit_commands():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())
    bridge.ingest_event(token, account_event("EXECUTION_UPDATE", event_id="exec-command-gate"))

    response = bridge.commands(token)

    assert response["commands"] == []
    assert response["execution_authorized"] is False
    assert response["orders_blocked"] is True
    assert "BROKER_EXECUTIONS_NOT_RECONCILED_TO_ICARUS_STRATEGY_LEDGER" in response["blockers"]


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


def test_durable_order_gateway_is_configured_but_stays_disarmed(tmp_path):
    bridge = MffuBridge(clock=lambda: 1000.0,
                        order_gateway_path=tmp_path / "gateway.sqlite3")
    result = bridge.pair(config())
    token = bridge.exchange(result["pairing_code"])["bridge_token"]
    command_response = bridge.commands(token)
    assert command_response["durable_gateway_configured"] is True
    assert command_response["durable_gateway_available"] is True
    assert command_response["command_queue_enabled"] is False
    assert command_response["durable_command_count"] == 0
    assert command_response["commands"] == []
    assert command_response["execution_authorized"] is False
    assert command_response["delivery_enabled"] is False


def test_durable_order_gateway_storage_failures_remain_fail_closed(tmp_path):
    bridge = MffuBridge(clock=lambda: 1000.0,
                        order_gateway_path=tmp_path / "gateway.sqlite3")
    result = bridge.pair(config())
    token = bridge.exchange(result["pairing_code"])["bridge_token"]

    def unavailable():
        raise sqlite3.OperationalError("private storage detail")

    assert bridge._order_gateway is not None
    bridge._order_gateway.snapshot = unavailable
    status = bridge.status()
    commands = bridge.commands(token)
    assert status["durable_order_gateway_available"] is False
    assert commands["commands"] == []
    assert commands["execution_authorized"] is False
    assert commands["delivery_enabled"] is False
    assert "private storage detail" not in str(status)
    assert "private storage detail" not in str(commands)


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


def test_durable_intent_write_does_not_hold_bridge_lock(tmp_path):
    bridge, token = paired(lambda: 1000.0, tmp_path / "gateway.sqlite3")
    bridge.ingest(token, snapshot())
    assert bridge._order_gateway is not None
    original = bridge._order_gateway.record_strategy_intent
    entered, release = threading.Event(), threading.Event()

    def delayed(**kwargs):
        entered.set()
        assert release.wait(2)
        return original(**kwargs)

    bridge._order_gateway.record_strategy_intent = delayed
    with ThreadPoolExecutor(max_workers=2) as pool:
        write = pool.submit(bridge.observe_intent, strategy_intent())
        assert entered.wait(1)
        status = pool.submit(bridge.status)
        try:
            assert status.result(timeout=0.25)["durable_order_gateway_configured"] is True
        finally:
            release.set()
        assert write.result(timeout=2)["accepted"] is True


def test_persisted_intent_is_rejected_if_account_session_changes_during_write(tmp_path):
    path = tmp_path / "gateway.sqlite3"
    bridge, token = paired(lambda: 1000.0, path)
    bridge.ingest(token, snapshot())
    assert bridge._order_gateway is not None
    original = bridge._order_gateway.record_strategy_intent
    entered, release = threading.Event(), threading.Event()

    def delayed(**kwargs):
        entered.set()
        assert release.wait(2)
        return original(**kwargs)

    bridge._order_gateway.record_strategy_intent = delayed
    with ThreadPoolExecutor(max_workers=1) as pool:
        write = pool.submit(bridge.observe_intent, strategy_intent())
        assert entered.wait(1)
        new_code = bridge.pair(config())["pairing_code"]
        bridge.exchange(new_code)
        release.set()
        result = write.result(timeout=2)
    assert result == {"accepted": False, "reason": "MFFU_SESSION_CHANGED_DURING_INTENT_PERSISTENCE",
                      "execution_authorized": False}
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM strategy_intents").fetchone()[0] == 1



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

    assert accepted == {"accepted": True, "status": "READBACK_WINDOW_ONLY", "execution_authorized": False}
    assert duplicate["duplicate"] is True
    assert execution["accepted"] is True
    assert status["account_lifecycle_event_count"] == 2
    assert status["account_lifecycle_events_are_readback_only"] is True
    assert status["last_account_lifecycle_event"]["kind"] == "EXECUTION_UPDATE"
    assert status["last_account_lifecycle_event"]["execution_id"] == "execution-1"
    assert status["last_account_lifecycle_event"]["execution_quantity"] == 1
    assert status["last_account_lifecycle_event"]["execution_operation"] == "Add"
    assert status["execution_authorized"] is False
    command_response = bridge.commands(token)
    assert command_response["commands"] == []
    assert command_response["execution_authorized"] is False
    assert command_response["orders_blocked"] is True
    assert command_response["supported_operations"] == ["submit", "cancel", "change", "flatten"]
    assert "MFFU_ACCOUNT_RULES_NOT_VERIFIED" in command_response["blockers"]
    assert "NEWS_CALENDAR_AND_REQUIRED_FLATTEN_WINDOW_NOT_VERIFIED" in command_response["blockers"]
    assert "CURRENT_MARGIN_AND_CAPACITY_NOT_VERIFIED" in command_response["blockers"]
    assert "BROKER_EXECUTIONS_NOT_RECONCILED_TO_ICARUS_STRATEGY_LEDGER" in command_response["blockers"]


def test_execution_projection_applies_add_update_remove_idempotently_without_strategy_reconciliation():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())

    added = account_event("EXECUTION_UPDATE", event_id="exec-add")
    updated = account_event(
        "EXECUTION_UPDATE", event_id="exec-update", execution_operation="Update",
        execution_quantity=2, quantity=2, filled=2, price=20001.0, average_fill_price=20001.0,
    )
    removed = account_event(
        "EXECUTION_UPDATE", event_id="exec-remove", execution_operation="Remove",
        execution_quantity=0, quantity=None, filled=None, price=None, average_fill_price=None,
    )

    assert bridge.ingest_event(token, added)["accepted"] is True
    assert bridge.ingest_event(token, {**added, "event_id": "exec-add-retry"})["accepted"] is True
    assert len(bridge.status()["account_lifecycle_projection"]["executions"]) == 1
    assert bridge.ingest_event(token, updated)["accepted"] is True
    projection = bridge.status()["account_lifecycle_projection"]
    assert len(projection["executions"]) == 1
    assert projection["executions"][0]["execution_quantity"] == 2
    assert projection["executions"][0]["price"] == 20001.0
    assert bridge.ingest_event(token, removed)["accepted"] is True
    projection = bridge.status()["account_lifecycle_projection"]
    assert projection["executions"] == []
    assert projection["history_complete"] is False
    assert projection["reconciled_to_icarus_strategy_ledger"] is False
    assert "NO_AUTHORITATIVE_LIFECYCLE_BASELINE" in projection["blockers"]
    assert bridge.status()["execution_authorized"] is False


def test_unknown_execution_update_or_remove_fails_closed_without_creating_a_projection_row():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())

    update = account_event("EXECUTION_UPDATE", execution_operation="Update", event_id="unknown-update")
    remove = account_event(
        "EXECUTION_UPDATE", execution_operation="Remove", execution_quantity=0,
        quantity=None, filled=None, price=None, average_fill_price=None, event_id="unknown-remove",
    )
    assert bridge.ingest_event(token, update)["accepted"] is True
    assert bridge.ingest_event(token, remove)["accepted"] is True
    projection = bridge.status()["account_lifecycle_projection"]
    assert projection["executions"] == []
    assert "EXECUTION_UPDATE_WITHOUT_BASELINE" in projection["issues"]
    assert projection["status"] == "INCOMPLETE"
    assert projection["execution_authorized"] is False


def test_conflicting_duplicate_execution_id_and_order_id_fail_closed():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())

    added = account_event("EXECUTION_UPDATE", event_id="exec-add")
    bridge.ingest_event(token, added)
    conflict = {**added, "event_id": "exec-conflict", "price": 20003.0}
    bridge.ingest_event(token, conflict)
    bridge.ingest_event(token, account_event(event_id="order-first"))
    order_conflict = account_event(event_id="order-conflict", instrument="MNQ 06-27")
    bridge.ingest_event(token, order_conflict)

    projection = bridge.status()["account_lifecycle_projection"]
    assert "EXECUTION_ADD_CONFLICT" in projection["issues"]
    assert "ORDER_ID_CONFLICT" in projection["issues"]
    assert projection["status"] == "INCOMPLETE"
    assert projection["reconciled_to_icarus_strategy_ledger"] is False


def test_reused_event_id_with_changed_payload_is_reported_as_ambiguous():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())
    original = account_event(event_id="same-event-id")
    bridge.ingest_event(token, original)
    duplicate = bridge.ingest_event(token, {**original, "order_state": "Cancelled"})

    assert duplicate["duplicate"] is True
    projection = bridge.status()["account_lifecycle_projection"]
    assert "DUPLICATE_EVENT_ID_CONFLICT" in projection["issues"]
    assert projection["status"] == "INCOMPLETE"


def test_order_projection_updates_state_and_reports_missing_stable_identity():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())
    bridge.ingest_event(token, account_event(event_id="working"))
    bridge.ingest_event(token, account_event(event_id="filled", order_state="Filled", filled=1))
    projection = bridge.status()["account_lifecycle_projection"]
    assert len(projection["orders"]) == 1
    assert projection["orders"][0]["order_state"] == "Filled"

    bridge.ingest_event(token, account_event(event_id="missing-id", order_id=None))
    projection = bridge.status()["account_lifecycle_projection"]
    assert len(projection["orders"]) == 1
    assert "ORDER_ID_MISSING" in projection["issues"]
    assert projection["status"] == "INCOMPLETE"


def test_event_time_regression_blocks_projection_of_late_out_of_order_update():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())
    bridge.ingest_event(token, account_event(
        event_id="later", observed_at_utc="1970-01-01T00:16:41Z",
    ))
    bridge.ingest_event(token, account_event(
        event_id="earlier", order_id="older-order", observed_at_utc="1970-01-01T00:16:40Z",
    ))

    projection = bridge.status()["account_lifecycle_projection"]
    assert len(projection["orders"]) == 1
    assert projection["orders"][0]["order_id"] == "order-1"
    assert "EVENT_TIME_REGRESSION" in projection["issues"]
    assert projection["status"] == "INCOMPLETE"


def test_event_window_overflow_and_stale_reset_are_reported_as_incomplete():
    now = [1000.0]
    bridge, token = paired(lambda: now[0])
    bridge.ingest(token, snapshot())
    for index in range(257):
        bridge.ingest_event(token, account_event(
            event_id=f"order-event-{index}", order_id=f"order-{index}",
        ))

    projection = bridge.status()["account_lifecycle_projection"]
    assert projection["observed_event_count"] == 256
    assert "EVENT_WINDOW_OVERFLOW" in projection["issues"]
    assert projection["status"] == "INCOMPLETE"

    now[0] += 6
    stale = bridge.status()["account_lifecycle_projection"]
    assert stale["orders"] == []
    assert stale["executions"] == []
    assert "STALE_SNAPSHOT_RESET" in stale["issues"]
    assert stale["status"] == "INCOMPLETE"

    bridge.ingest(token, snapshot())
    recovered = bridge.status()["account_lifecycle_projection"]
    assert recovered["orders"] == []
    assert "SNAPSHOT_GAP_RESET" in recovered["issues"]
    assert recovered["status"] == "INCOMPLETE"


def test_account_lifecycle_events_reject_wrong_account_and_stale_session():
    now = [1000.0]
    bridge, token = paired(lambda: now[0])
    bridge.ingest(token, snapshot())
    with pytest.raises(ValueError):
        bridge.ingest_event(token, account_event(account_name="OtherAccount"))
    now[0] += 6
    with pytest.raises(PermissionError):
        bridge.ingest_event(token, account_event())


def test_snapshot_account_change_invalidates_pair_and_clears_lifecycle_projection():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())
    bridge.ingest_event(token, account_event("EXECUTION_UPDATE", event_id="execution-before-change"))

    with pytest.raises(ValueError, match="does not match the account selected"):
        bridge.ingest(token, snapshot(account_name="DifferentSimulation"))

    status = bridge.status()
    projection = status["account_lifecycle_projection"]
    assert status["connection_status"] == "DISCONNECTED_OR_STALE"
    assert status["account_lifecycle_event_count"] == 0
    assert projection["orders"] == []
    assert projection["executions"] == []
    assert "ACCOUNT_SELECTION_CHANGED" in projection["issues"]
    with pytest.raises(PermissionError):
        bridge.commands(token)


def test_non_simulation_mode_immediately_invalidates_snapshot_and_bridge_session():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())
    bridge.ingest_event(token, account_event("EXECUTION_UPDATE", event_id="execution-before-mode-change"))
    bridge._commands.append({"command_id": "pending-simulation-command"})

    with pytest.raises(ValueError, match="Simulation platform session"):
        bridge.ingest(token, snapshot(account_type="Live"))

    status = bridge.status()
    projection = status["account_lifecycle_projection"]
    assert status["connection_status"] == "DISCONNECTED_OR_STALE"
    assert status["account_lifecycle_event_count"] == 0
    assert len(bridge._commands) == 0
    assert projection["orders"] == []
    assert projection["executions"] == []
    assert "NON_SIMULATION_MODE" in projection["issues"]
    assert status["execution_authorized"] is False
    with pytest.raises(PermissionError):
        bridge.commands(token)


def test_execution_event_requires_execution_id_price_and_positive_quantity():
    bridge, token = paired(lambda: 1000.0)
    bridge.ingest(token, snapshot())
    with pytest.raises(ValueError):
        bridge.ingest_event(token, account_event("EXECUTION_UPDATE", execution_id=None))
    with pytest.raises(ValueError):
        bridge.ingest_event(token, account_event("EXECUTION_UPDATE", price=None))
    with pytest.raises(ValueError):
        bridge.ingest_event(token, account_event("EXECUTION_UPDATE", execution_quantity=None))
    with pytest.raises(ValueError):
        bridge.ingest_event(token, account_event("EXECUTION_UPDATE", execution_quantity=0))
    with pytest.raises(ValueError):
        bridge.ingest_event(token, account_event("EXECUTION_UPDATE", execution_operation="Unknown"))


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
