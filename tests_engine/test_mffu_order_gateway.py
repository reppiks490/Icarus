import time
import sqlite3
import json
from concurrent.futures import ThreadPoolExecutor

import pytest

import icarus_engine.mffu_order_gateway as gateway_module
from icarus_engine.mffu_order_gateway import (
    GatewayDisabled,
    IdentityConflict,
    InvalidTransition,
    MffuOrderGateway,
)


def qualification(account="Sim101"):
    return f"test-signed-receipt:{account}"


def verify_test_receipt(account, token):
    if token != qualification(account):
        return None
    now = time.time()
    return {
        "verified": True,
        "receipt_id": "qualified-sim-1",
        "source_revision": "a" * 40,
        "account_name": account,
        "account_mode": "Simulation",
        "issued_at": now - 1,
        "expires_at": now + 60,
        "rules_qualified": True,
        "risk_inputs_qualified": True,
        "products_qualified": True,
        "eligible_instruments": ["MNQ 03-27"],
        "max_contracts_by_instrument": {"MNQ 03-27": 2},
        "debug_secret": "must-not-be-stored",
        "news_controls_qualified": True,
        "flatten_controls_qualified": True,
        "sdk_qualified": True,
        "owner_simulation_e2e": True,
    }


def verify_test_policy(account, kind, payload, verified):
    return {"approved": account == verified["account_name"], "policy_revision": "test-policy-v1"}


def resolve_test_order(account, order_id):
    if account != "Sim101" or order_id != "nt-1":
        return None
    return {"account_name": account, "broker_order_id": order_id, "state": "WORKING",
            "instrument": "MNQ 03-27", "filled_quantity": 0, "remaining_quantity": 1}


def new_gateway(path, *, queue_enabled=False):
    return MffuOrderGateway(path, queue_enabled=queue_enabled,
                            qualification_verifier=verify_test_receipt,
                            command_policy_verifier=verify_test_policy,
                            order_resolver=resolve_test_order)


def submit(gateway, *, account="Sim101", command_id="cmd-1", idem="idem-1", kind="SUBMIT", quantity=1):
    return gateway.enqueue(
        command_id=command_id,
        idempotency_key=idem,
        account_name=account,
        account_mode="Simulation",
        kind=kind,
        payload={"account_name": account, "instrument": "MNQ 03-27", "side": "BUY",
                 "quantity": quantity, "order_type": "MARKET"},
        qualification=qualification(account),
        now=100.0,
    )


def test_default_queue_is_disabled_and_never_reports_transport(tmp_path):
    store = MffuOrderGateway(tmp_path / "ledger.sqlite")
    with pytest.raises(GatewayDisabled, match="queue is disabled"):
        submit(store)
    snapshot = store.snapshot()
    assert snapshot["commands"] == []
    assert snapshot["command_queue_enabled"] is False
    assert snapshot["delivery_enabled"] is False
    assert snapshot["transport_implemented"] is False
    assert snapshot["execution_authorized"] is False


@pytest.mark.parametrize("mode,receipt", [("Live", qualification()), ("Simulation", None),
                                           ("Simulation", "forged-receipt")])
def test_requires_exact_simulation_and_complete_current_qualification(tmp_path, mode, receipt):
    store = new_gateway(tmp_path / "ledger.sqlite", queue_enabled=True)
    with pytest.raises(GatewayDisabled):
        store.enqueue(command_id="c", idempotency_key="i", account_name="Sim101",
                      account_mode=mode, kind="SUBMIT",
                      payload={"account_name": "Sim101", "instrument": "MNQ", "side": "BUY",
                               "quantity": 1, "order_type": "MARKET"}, qualification=receipt)


def test_enqueue_is_idempotent_and_conflicting_identity_fails_closed(tmp_path):
    store = new_gateway(tmp_path / "ledger.sqlite", queue_enabled=True)
    first = submit(store)
    again = submit(store)
    assert first == again
    assert "debug_secret" not in first["qualification"]
    with pytest.raises(IdentityConflict):
        store.enqueue(command_id="cmd-1", idempotency_key="idem-1", account_name="Sim101",
                      account_mode="Simulation", kind="CANCEL",
                      payload={"account_name": "Sim101", "target_order_id": "nt-1"},
                      qualification=qualification())


def test_qualification_verifier_is_mandatory_and_instrument_size_is_bound(tmp_path):
    unverified = MffuOrderGateway(tmp_path / "unverified.sqlite", queue_enabled=True)
    with pytest.raises(GatewayDisabled, match="verifier"):
        submit(unverified)
    store = new_gateway(tmp_path / "qualified.sqlite", queue_enabled=True)
    payload = {"account_name": "Sim101", "instrument": "ES 03-27", "side": "BUY",
               "quantity": 1, "order_type": "MARKET"}
    with pytest.raises(GatewayDisabled, match="not qualified"):
        store.enqueue(command_id="c", idempotency_key="i", account_name="Sim101",
                      account_mode="Simulation", kind="SUBMIT", payload=payload,
                      qualification=qualification())


def test_cancel_and_change_require_account_bound_working_order_and_fresh_policy(tmp_path):
    store = new_gateway(tmp_path / "ledger.sqlite", queue_enabled=True)
    cancel = store.enqueue(command_id="cancel-1", idempotency_key="cancel-1", account_name="Sim101",
                           account_mode="Simulation", kind="CANCEL",
                           payload={"account_name": "Sim101", "target_order_id": "nt-1"},
                           qualification=qualification())
    assert cancel["state"] == "QUEUED"
    with pytest.raises(GatewayDisabled, match="active order"):
        store.enqueue(command_id="cancel-2", idempotency_key="cancel-2", account_name="Sim101",
                      account_mode="Simulation", kind="CANCEL",
                      payload={"account_name": "Sim101", "target_order_id": "unknown"},
                      qualification=qualification())
    with pytest.raises(GatewayDisabled, match="replacement quantity"):
        store.enqueue(command_id="change-1", idempotency_key="change-1", account_name="Sim101",
                      account_mode="Simulation", kind="CHANGE",
                      payload={"account_name": "Sim101", "target_order_id": "nt-1", "quantity": 3},
                      qualification=qualification())


def test_event_replay_is_deduplicated_and_payload_conflict_rejected(tmp_path):
    gateway = new_gateway(tmp_path / "ledger.sqlite", queue_enabled=True)
    submit(gateway)
    event = {"account_name": "Sim101", "state": "ACKNOWLEDGED", "broker_order_id": "nt-1"}
    result = gateway.record_event(event_id="evt-1", command_id="cmd-1", event_type="ORDER_ACK",
                                  payload=event, now=101.0)
    assert result == {"event_id": "evt-1", "duplicate": False, "authoritative": False}
    replay = gateway.record_event(event_id="evt-1", command_id="cmd-1", event_type="ORDER_ACK",
                                  payload=event, now=102.0)
    assert replay["duplicate"] is True
    with pytest.raises(IdentityConflict):
        gateway.record_event(event_id="evt-1", command_id="cmd-1", event_type="ORDER_ACK",
                             payload={**event, "state": "COMPLETE"}, now=103.0)


def test_event_requires_existing_command_and_exact_account(tmp_path):
    gateway = new_gateway(tmp_path / "ledger.sqlite", queue_enabled=True)
    with pytest.raises(InvalidTransition, match="unknown command"):
        gateway.record_event(event_id="evt", command_id="missing", event_type="ORDER_ACK",
                             payload={"account_name": "Sim101", "state": "ACKNOWLEDGED"})
    submit(gateway)
    with pytest.raises(InvalidTransition, match="account"):
        gateway.record_event(event_id="evt", command_id="cmd-1", event_type="ORDER_ACK",
                             payload={"account_name": "Sim102", "state": "ACKNOWLEDGED"})
    assert gateway.snapshot()["commands"][0]["state"] == "QUEUED"


def test_execution_identity_cannot_cross_accounts_or_commands(tmp_path):
    gateway = new_gateway(tmp_path / "ledger.sqlite", queue_enabled=True)
    submit(gateway, command_id="cmd-sim101", idem="idem-sim101")
    submit(gateway, account="Sim102", command_id="cmd-sim102", idem="idem-sim102")
    fill = {"account_name": "Sim101", "execution_id": "shared-fill", "instrument": "MNQ 03-27",
            "side": "BUY", "quantity": 1, "price": 20000.0, "broker_order_id": "nt-1"}
    gateway.record_event(event_id="evt-add", command_id="cmd-sim101", event_type="EXECUTION_ADD", payload=fill)
    with pytest.raises(IdentityConflict, match="different command or account"):
        gateway.record_event(event_id="evt-cross", command_id="cmd-sim102", event_type="EXECUTION_UPDATE",
                             payload={**fill, "account_name": "Sim102", "broker_order_id": "nt-2", "price": 20001.0})
    assert gateway.snapshot()["executions"][0]["account_name"] == "Sim101"


def test_concurrent_identical_enqueue_returns_same_durable_command(tmp_path):
    gateway = new_gateway(tmp_path / "ledger.sqlite", queue_enabled=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: submit(gateway), range(2)))
    assert results[0] == results[1]
    assert len(gateway.snapshot()["commands"]) == 1


def test_in_memory_database_is_rejected_explicitly(tmp_path):
    with pytest.raises(ValueError, match="durable file path"):
        MffuOrderGateway(":memory:")


def test_capacity_limit_refuses_new_commands_without_evicting_evidence(tmp_path, monkeypatch):
    monkeypatch.setitem(gateway_module._LIMITS, "commands", 1)
    gateway = new_gateway(tmp_path / "ledger.sqlite", queue_enabled=True)
    submit(gateway, command_id="cmd-1", idem="idem-1")
    with pytest.raises(GatewayDisabled, match="capacity reached"):
        submit(gateway, command_id="cmd-2", idem="idem-2")
    assert [row["command_id"] for row in gateway.snapshot()["commands"]] == ["cmd-1"]


def test_execution_add_update_remove_preserves_event_identity(tmp_path):
    gateway = new_gateway(tmp_path / "ledger.sqlite", queue_enabled=True)
    submit(gateway)
    add = {"account_name": "Sim101", "execution_id": "fill-1", "instrument": "MNQ 03-27",
           "side": "BUY", "quantity": 1, "price": 20000.0, "broker_order_id": "nt-1"}
    gateway.record_event(event_id="evt-add", command_id="cmd-1", event_type="EXECUTION_ADD", payload=add)
    changed = {**add, "price": 20001.0}
    gateway.record_event(event_id="evt-update", command_id="cmd-1", event_type="EXECUTION_UPDATE", payload=changed)
    row = gateway.snapshot()["executions"][0]
    assert row["price"] == 20001.0
    assert row["state"] == "ACTIVE"
    gateway.record_event(event_id="evt-remove", command_id="cmd-1", event_type="EXECUTION_REMOVE", payload=changed)
    row = gateway.snapshot()["executions"][0]
    assert row["state"] == "REMOVED"
    assert gateway.snapshot()["strategy_ledger_authoritative"] is False


def test_partial_and_full_execution_events_advance_broker_lifecycle(tmp_path):
    gateway = new_gateway(tmp_path / "ledger.sqlite", queue_enabled=True)
    submit(gateway, quantity=2)
    for i in (1, 2):
        fill = {"account_name": "Sim101", "execution_id": f"fill-{i}", "instrument": "MNQ 03-27",
                "side": "BUY", "quantity": 1, "price": 20000.0 + i, "broker_order_id": "nt-1"}
        gateway.record_event(event_id=f"evt-{i}", command_id="cmd-1", event_type="EXECUTION_ADD", payload=fill)
        expected = "PART_FILLED" if i == 1 else "FILLED"
        assert gateway.snapshot()["commands"][0]["state"] == expected
    assert gateway.snapshot()["delivery_enabled"] is False


def test_execution_correction_requires_reconciliation_after_remove(tmp_path):
    gateway = new_gateway(tmp_path / "ledger.sqlite", queue_enabled=True)
    submit(gateway)
    fill = {"account_name": "Sim101", "execution_id": "fill-1", "instrument": "MNQ 03-27",
            "side": "BUY", "quantity": 1, "price": 20000.0, "broker_order_id": "nt-1"}
    gateway.record_event(event_id="evt-add", command_id="cmd-1", event_type="EXECUTION_ADD", payload=fill)
    assert gateway.snapshot()["commands"][0]["state"] == "FILLED"
    gateway.record_event(event_id="evt-remove", command_id="cmd-1", event_type="EXECUTION_REMOVE", payload=fill)
    assert gateway.snapshot()["commands"][0]["state"] == "RECONCILIATION_REQUIRED"


def test_late_fill_after_cancel_is_persisted_and_requires_reconciliation(tmp_path):
    gateway = new_gateway(tmp_path / "ledger.sqlite", queue_enabled=True)
    submit(gateway)
    gateway.record_event(event_id="evt-cancel", command_id="cmd-1", event_type="ORDER_UPDATE",
                         payload={"account_name": "Sim101", "state": "CANCELLED", "broker_order_id": "nt-1"})
    fill = {"account_name": "Sim101", "execution_id": "late-fill", "instrument": "MNQ 03-27",
            "side": "BUY", "quantity": 1, "price": 20000.0, "broker_order_id": "nt-1"}
    gateway.record_event(event_id="evt-late-fill", command_id="cmd-1", event_type="EXECUTION_ADD", payload=fill)
    assert gateway.snapshot()["commands"][0]["state"] == "RECONCILIATION_REQUIRED"
    assert gateway.snapshot()["executions"][0]["execution_id"] == "late-fill"


def test_mismatched_fill_and_overfill_are_not_lost_silently(tmp_path):
    gateway = new_gateway(tmp_path / "ledger.sqlite", queue_enabled=True)
    submit(gateway)
    wrong_instrument = {"account_name": "Sim101", "execution_id": "wrong", "instrument": "ES 03-27",
                        "side": "BUY", "quantity": 1, "price": 5000.0, "broker_order_id": "nt-1"}
    with pytest.raises(InvalidTransition, match="instrument or side"):
        gateway.record_event(event_id="evt-wrong", command_id="cmd-1", event_type="EXECUTION_ADD", payload=wrong_instrument)
    overfill = {"account_name": "Sim101", "execution_id": "overfill", "instrument": "MNQ 03-27",
                "side": "BUY", "quantity": 2, "price": 20000.0, "broker_order_id": "nt-1"}
    gateway.record_event(event_id="evt-overfill", command_id="cmd-1", event_type="EXECUTION_ADD", payload=overfill)
    snapshot = gateway.snapshot()
    assert snapshot["commands"][0]["state"] == "RECONCILIATION_REQUIRED"
    assert snapshot["executions"][0]["execution_id"] == "overfill"


def test_unknown_execution_update_and_remove_are_preserved_as_reconciliation_gap(tmp_path):
    gateway = new_gateway(tmp_path / "ledger.sqlite", queue_enabled=True)
    submit(gateway)
    event = {"account_name": "Sim101", "execution_id": "missing", "instrument": "MNQ 03-27",
             "side": "BUY", "quantity": 1, "price": 20000.0, "broker_order_id": "nt-1"}
    for kind in ("EXECUTION_UPDATE", "EXECUTION_REMOVE"):
        result = gateway.record_event(event_id=kind, command_id="cmd-1", event_type=kind, payload=event)
        assert result["reconciliation_required"] is True
        snapshot = gateway.snapshot()
        assert snapshot["commands"][0]["state"] == "RECONCILIATION_REQUIRED"
        with sqlite3.connect(tmp_path / "ledger.sqlite") as db:
            assert db.execute("SELECT COUNT(*) FROM broker_events WHERE event_id=?", (kind,)).fetchone()[0] == 1


@pytest.mark.parametrize("event_type,payload", [
    ("ORDER_UPDATE", {"state": "WORKING"}),
    ("ORDER_REJECT", {}),
])
def test_conflicting_order_callback_is_preserved_and_requires_reconciliation(tmp_path, event_type, payload):
    gateway = new_gateway(tmp_path / "ledger.sqlite", queue_enabled=True)
    submit(gateway)
    gateway.record_event(event_id="evt-cancel", command_id="cmd-1", event_type="ORDER_UPDATE",
                         payload={"account_name": "Sim101", "state": "CANCELLED", "broker_order_id": "nt-1"})
    callback = {"account_name": "Sim101", "broker_order_id": "nt-1", **payload}
    gateway.record_event(event_id="evt-conflict", command_id="cmd-1", event_type=event_type, payload=callback)
    snapshot = gateway.snapshot()
    assert snapshot["commands"][0]["state"] == "RECONCILIATION_REQUIRED"
    with sqlite3.connect(tmp_path / "ledger.sqlite") as db:
        assert db.execute("SELECT COUNT(*) FROM broker_events WHERE event_id='evt-conflict'").fetchone()[0] == 1


def test_reconciliation_required_is_sticky_across_later_order_callbacks(tmp_path):
    gateway = new_gateway(tmp_path / "ledger.sqlite", queue_enabled=True)
    submit(gateway)
    gateway.record_event(event_id="evt-cancel", command_id="cmd-1", event_type="ORDER_UPDATE",
                         payload={"account_name": "Sim101", "state": "CANCELLED", "broker_order_id": "nt-1"})
    gateway.record_event(event_id="evt-conflict", command_id="cmd-1", event_type="ORDER_UPDATE",
                         payload={"account_name": "Sim101", "state": "WORKING", "broker_order_id": "nt-1"})
    gateway.record_event(event_id="evt-later", command_id="cmd-1", event_type="ORDER_UPDATE",
                         payload={"account_name": "Sim101", "state": "WORKING", "broker_order_id": "nt-1"})
    assert gateway.snapshot()["commands"][0]["state"] == "RECONCILIATION_REQUIRED"


def test_order_event_cannot_rebind_broker_order_identity(tmp_path):
    gateway = new_gateway(tmp_path / "ledger.sqlite", queue_enabled=True)
    submit(gateway)
    gateway.record_event(event_id="evt-ack", command_id="cmd-1", event_type="ORDER_ACK",
                         payload={"account_name": "Sim101", "state": "WORKING", "broker_order_id": "broker-1"})
    with pytest.raises(IdentityConflict, match="broker order ID changed"):
        gateway.record_event(event_id="evt-update", command_id="cmd-1", event_type="ORDER_UPDATE",
                             payload={"account_name": "Sim101", "state": "CANCEL_PENDING", "broker_order_id": "broker-2"})


def test_comparison_receipt_requires_account_scoped_positions(tmp_path):
    gateway = new_gateway(tmp_path / "ledger.sqlite", queue_enabled=True)
    baseline = {"account_name": "Sim101", "positions": {"MNQ 03-27": 1}}
    result = gateway.record_comparison_receipt(receipt_id="rec-1", account_name="Sim101",
                                               source_revision="a" * 40, baseline=baseline,
                                               ledger={"account_name": "Sim101", "positions": {"MNQ 03-27": 1}},
                                               now=200.0)
    assert result["authoritative"] is False
    assert result["duplicate"] is False
    assert gateway.record_comparison_receipt(receipt_id="rec-1", account_name="Sim101",
                                              source_revision="a" * 40, baseline=baseline,
                                              ledger=baseline, now=201.0)["duplicate"] is True
    with pytest.raises(InvalidTransition, match="differ"):
        gateway.record_comparison_receipt(receipt_id="rec-2", account_name="Sim101",
                                          source_revision="a" * 40, baseline=baseline,
                                          ledger={"account_name": "Sim101", "positions": {}}, now=202.0)
    with pytest.raises(ValueError, match="account_name and positions"):
        gateway.record_comparison_receipt(receipt_id="rec-3", account_name="Sim101",
                                          source_revision="a" * 40, baseline={"MNQ": 1},
                                          ledger={"MNQ": 1}, now=203.0)
    assert gateway.snapshot()["execution_authorized"] is False


def test_strategy_intent_proposals_are_account_scoped_durable_and_idempotent(tmp_path):
    path = tmp_path / "ledger.sqlite"
    gateway = MffuOrderGateway(path)
    proposal = {
        "schema_version": "icarus.strategy-order-intent/1", "intent_id": "intent-1",
        "sequence": 1, "source": "PulseStrategy", "asset": "MNQ", "bar_index": 7,
        "bar_ts": 1700000000, "method": "entry", "args": {"qty": 1},
        "status": "OBSERVED_ONLY_BLOCKED", "execution_authorized": False,
    }
    first = gateway.record_strategy_intent(intent_id="intent-1", account_name="Sim101",
                                           proposal=proposal, now=200.0)
    reopened = MffuOrderGateway(path)
    duplicate = reopened.record_strategy_intent(intent_id="intent-1", account_name="Sim101",
                                                proposal=proposal, now=201.0)
    assert first["duplicate"] is False
    assert duplicate["duplicate"] is True
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM strategy_intents").fetchone()[0] == 1
        stored = db.execute("SELECT payload_json FROM strategy_intents").fetchone()[0]
    assert json.loads(stored)["execution_authorized"] is False
    assert reopened.snapshot()["execution_authorized"] is False


def test_strategy_intent_id_cannot_be_reused_across_accounts_or_content(tmp_path):
    gateway = MffuOrderGateway(tmp_path / "ledger.sqlite")
    proposal = {
        "schema_version": "icarus.strategy-order-intent/1", "intent_id": "intent-1",
        "sequence": 1, "source": "PulseStrategy", "asset": "MNQ", "bar_index": 7,
        "bar_ts": 1700000000, "method": "entry", "args": {"qty": 1},
        "status": "OBSERVED_ONLY_BLOCKED", "execution_authorized": False,
    }
    gateway.record_strategy_intent(intent_id="intent-1", account_name="Sim101", proposal=proposal)
    with pytest.raises(IdentityConflict, match="different account or content"):
        gateway.record_strategy_intent(intent_id="intent-1", account_name="Sim102", proposal=proposal)
    changed = dict(proposal, args={"qty": 2})
    with pytest.raises(IdentityConflict, match="different account or content"):
        gateway.record_strategy_intent(intent_id="intent-1", account_name="Sim101", proposal=changed)


def test_strategy_intent_capacity_fails_closed_without_evicting(tmp_path, monkeypatch):
    monkeypatch.setitem(gateway_module._LIMITS, "strategy_intents", 1)
    gateway = MffuOrderGateway(tmp_path / "ledger.sqlite")
    proposal = {
        "schema_version": "icarus.strategy-order-intent/1", "intent_id": "intent-1",
        "sequence": 1, "source": "PulseStrategy", "asset": "MNQ", "bar_index": 7,
        "bar_ts": 1700000000, "method": "entry", "args": {"qty": 1},
        "status": "OBSERVED_ONLY_BLOCKED", "execution_authorized": False,
    }
    gateway.record_strategy_intent(intent_id="intent-1", account_name="Sim101", proposal=proposal)
    second = dict(proposal, intent_id="intent-2", sequence=2)
    with pytest.raises(GatewayDisabled, match="capacity reached"):
        gateway.record_strategy_intent(intent_id="intent-2", account_name="Sim101", proposal=second)
    with sqlite3.connect(tmp_path / "ledger.sqlite") as db:
        rows = db.execute("SELECT intent_id FROM strategy_intents").fetchall()
    assert rows == [("intent-1",)]


def test_strategy_intent_store_validates_proposal_fields_itself(tmp_path):
    gateway = MffuOrderGateway(tmp_path / "ledger.sqlite")
    proposal = {
        "schema_version": "icarus.strategy-order-intent/1", "intent_id": "intent-1",
        "sequence": 1, "source": "PulseStrategy", "asset": "MNQ", "bar_index": 7,
        "bar_ts": 1700000000, "method": "entry", "args": {"qty": 1},
        "status": "OBSERVED_ONLY_BLOCKED", "execution_authorized": False,
    }
    invalid = [
        dict(proposal, source="unknown"),
        dict(proposal, method="submit"),
        dict(proposal, asset="mnq"),
        dict(proposal, bar_index=True),
        dict(proposal, bar_ts=False),
        dict(proposal, args={str(i): i for i in range(33)}),
    ]
    for row in invalid:
        with pytest.raises(ValueError, match="strategy proposal"):
            gateway.record_strategy_intent(intent_id="intent-1", account_name="Sim101", proposal=row)
    oversized = dict(proposal, args={"payload": "x" * 9_000})
    with pytest.raises(ValueError, match="durable size limit"):
        gateway.record_strategy_intent(intent_id="intent-1", account_name="Sim101", proposal=oversized)


def test_strategy_intent_storage_drops_comments_and_unknown_secret_fields(tmp_path):
    path = tmp_path / "ledger.sqlite"
    gateway = MffuOrderGateway(path)
    proposal = {
        "schema_version": "icarus.strategy-order-intent/1", "intent_id": "intent-safe",
        "sequence": 1, "source": "PulseStrategy", "asset": "MNQ", "bar_index": 7,
        "bar_ts": 1700000000, "method": "entry",
        "args": {"id": "Long", "direction": 1, "qty": 1, "limit": None,
                 "comment": "PRIVATE COMMENT", "api_key": "SECRET"},
        "status": "OBSERVED_ONLY_BLOCKED", "execution_authorized": False,
    }
    gateway.record_strategy_intent(intent_id="intent-safe", account_name="Sim101", proposal=proposal)
    with sqlite3.connect(path) as db:
        stored = db.execute("SELECT payload_json FROM strategy_intents").fetchone()[0]
    assert "PRIVATE COMMENT" not in stored
    assert "api_key" not in stored and "SECRET" not in stored
    assert json.loads(stored)["args"] == {"id": "Long", "direction": 1, "qty": 1, "limit": None}


@pytest.mark.parametrize("direction", [True, 1.0, 0, -2])
def test_strategy_intent_direction_requires_exact_integer_side(tmp_path, direction):
    gateway = MffuOrderGateway(tmp_path / "ledger.sqlite")
    proposal = {
        "schema_version": "icarus.strategy-order-intent/1", "intent_id": "intent-direction",
        "sequence": 1, "source": "PulseStrategy", "asset": "MNQ", "bar_index": 7,
        "bar_ts": 1700000000, "method": "entry",
        "args": {"id": "Long", "direction": direction, "qty": 1},
        "status": "OBSERVED_ONLY_BLOCKED", "execution_authorized": False,
    }
    with pytest.raises(ValueError, match="direction"):
        gateway.record_strategy_intent(intent_id="intent-direction", account_name="Sim101", proposal=proposal)
