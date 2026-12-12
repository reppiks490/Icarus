from copy import deepcopy

import pytest

from icarus_engine.mffu_command_journal import MffuCommandJournal
from icarus_engine.mffu_simulation_route import MffuSimulationRoute


def _intent(**changes):
    return {
        "intent_id": "run-1-bar-20-entry-1", "source": "test-strategy",
        "account_session": "Sim101-session-1", "scope": "Simulation",
        "instrument": "MNQ 03-27", "operation": "submit", "action": "Buy",
        "order_type": "Market", "quantity": 1, "limit_price": 0.0, "stop_price": 0.0,
        **changes,
    }


def _admit(request):
    # This fixture tests plumbing; it is not an account qualification provider.
    return {key: value for key, value in request.items() if key not in {"intent", "payload"}} | {
        "admitted": True, "qualification_revision": "fixture-revision", "preflight_id": "fixture-check",
    }


@pytest.fixture
def journal(tmp_path):
    value = MffuCommandJournal(tmp_path / "commands.sqlite")
    yield value
    value.close()


def _route(journal, **changes):
    return MffuSimulationRoute(journal, **{
        "enabled": True, "scope": "Simulation", "admission": _admit, **changes,
    })


def _attempted(journal, intent=None):
    intent = _intent() if intent is None else intent
    row = _route(journal).produce(intent)
    journal.claim_for_dispatch(intent["account_session"])
    return row


def _fact(row, **changes):
    return {
        "account_session": row["account_session"], "command_id": row["command_id"],
        "fact_type": "ORDER_OUTCOME", "instrument": row["payload"]["instrument"],
        "order_id": "broker-order-1", "order_state": "Working", "action": "Buy",
        "order_type": "Market", "quantity": 1, "filled": 0,
        "observed_at_utc": "2026-12-11T15:00:00Z", **changes,
    }


@pytest.mark.parametrize("options", [
    {}, {"enabled": True}, {"enabled": True, "scope": "Simulation"},
    {"enabled": True, "scope": "Live", "admission": _admit},
    {"enabled": False, "scope": "Simulation", "admission": _admit},
])
def test_default_and_incomplete_route_cannot_produce(journal, options):
    with pytest.raises(PermissionError):
        MffuSimulationRoute(journal, **options).produce(_intent())
    assert journal.claim_for_dispatch("Sim101-session-1") == []


@pytest.mark.parametrize("key,value", [
    ("admitted", 1), ("scope", "Live"), ("account_session", "other-session"),
    ("instrument", "NQ 03-27"), ("intent_id", "different"),
    ("command_id", "different"), ("payload_sha256", "different"),
    ("qualification_revision", None), ("preflight_id", ""),
])
def test_admission_must_bind_exact_request(journal, key, value):
    def admission(request):
        return {**_admit(request), key: value}

    with pytest.raises(PermissionError):
        _route(journal, admission=admission).produce(_intent())
    assert journal.observation_count("Sim101-session-1") == 0


def test_boolean_and_failing_callbacks_are_not_admission(journal):
    with pytest.raises(TypeError):
        _route(journal, admission=True)
    with pytest.raises(PermissionError):
        _route(journal, admission=lambda request: True).produce(_intent())

    def unavailable(request):
        raise RuntimeError("provider unavailable")

    with pytest.raises(RuntimeError):
        _route(journal, admission=unavailable).produce(_intent())
    assert journal.observation_count("Sim101-session-1") == 0


@pytest.mark.parametrize("changes", [
    {"scope": "Live"}, {"account_session": " padded "}, {"quantity": True},
    {"quantity": 11}, {"limit_price": float("nan")}, {"stop_price": None},
    {"order_type": "MarketIfTouched"}, {"limit_price": 1},
    {"order_type": "Limit"}, {"order_type": "StopMarket"},
    {"action": "BUY"}, {"operation": "exit"}, {"extra": True},
    {"instrument": "MNQ\n03-27"},
])
def test_strict_intent_rejection_before_admission(journal, changes):
    calls = []
    with pytest.raises(ValueError):
        _route(journal, admission=calls.append).produce(_intent(**changes))
    assert calls == []


@pytest.mark.parametrize("operation,fields", [
    ("submit", {"action": "SellShort", "order_type": "StopLimit", "quantity": 2,
                "limit_price": 20001, "stop_price": 20000}),
    ("cancel", {"order_id": "broker-order-1"}),
    ("change", {"order_id": "broker-order-1", "quantity": 2, "limit_price": 20001, "stop_price": 0}),
    ("flatten", {}),
])
def test_exact_operation_mapping(journal, operation, fields):
    intent = {key: value for key, value in _intent().items() if key in {
        "intent_id", "source", "account_session", "scope", "instrument", "operation",
    }} | {"operation": operation, **fields}
    row = _route(journal).produce(intent)
    assert row["payload"] == {"operation": operation, "instrument": intent["instrument"], **fields}
    assert row["state"] == "CREATED"
    assert row["execution_authorized"] is False
    assert len("ICARUS-CMD-" + row["command_id"]) <= 50


def test_callback_mutation_cannot_modify_command(journal):
    intent = _intent()

    def mutate(request):
        receipt = _admit(request)
        request["intent"]["quantity"] = 10
        request["payload"]["quantity"] = 10
        return receipt

    row = _route(journal, admission=mutate).produce(intent)
    assert intent == _intent()
    assert row["payload"]["quantity"] == 1


def test_restart_duplicate_conflict_and_one_shot_lifecycle(journal):
    route = _route(journal)
    row = route.produce(_intent())
    assert route.produce(_intent())["intent_status"] == "DUPLICATE"
    with pytest.raises(ValueError, match="different terms"):
        route.produce(_intent(quantity=2))
    first = journal.claim_for_dispatch(row["account_session"])
    assert [item["command_id"] for item in first] == [row["command_id"]]
    assert first[0]["state"] == "ATTEMPTED"
    journal.transition(row["account_session"], row["command_id"], "OUTCOME_UNKNOWN")
    recovered = MffuCommandJournal(journal.path)
    try:
        restored = _route(recovered).produce(_intent())
        assert restored["candidate_command_id"] == row["command_id"]
        assert restored["state"] == "OUTCOME_UNKNOWN"
        assert recovered.claim_for_dispatch(row["account_session"]) == []
        with pytest.raises(ValueError, match="different terms"):
            _route(recovered).produce(_intent(instrument="NQ 03-27"))
    finally:
        recovered.close()


def test_same_source_intent_in_other_session_has_distinct_identity(journal):
    row = _route(journal).produce(_intent())
    other = _route(journal).produce(_intent(account_session="Sim101-session-2"))
    assert row["command_id"] != other["command_id"]


@pytest.mark.parametrize("changes", [
    {"account_session": "other"}, {"command_id": "other"}, {"instrument": "NQ 03-27"},
    {"action": "Sell"}, {"quantity": 2}, {"order_type": "Limit"},
    {"order_id": None}, {"observed_at_utc": None}, {"order_state": "Filled", "filled": 0},
    {"unknown_field": "untrusted"},
    {"name_tag": "ICARUS-CMD-alien"},
])
def test_broker_binding_mismatch_is_not_recorded(journal, changes):
    row = _attempted(journal)
    with pytest.raises(ValueError):
        _route(journal).reconcile(_intent(), "event-1", _fact(row, **changes))
    assert journal.broker_fact_count(row["account_session"]) == 0


def test_unattempted_command_cannot_be_acknowledged(journal):
    row = _route(journal).produce(_intent())
    with pytest.raises(ValueError, match="unattempted"):
        _route(journal).reconcile(_intent(), "event-1", _fact(row))


@pytest.mark.parametrize("order_state,filled,expected", [
    ("Working", 0, "PENDING"), ("PartFilled", 0, "PENDING"),
    ("Filled", 1, "TERMINAL"), ("Cancelled", 0, "TERMINAL"),
    ("Rejected", 0, "TERMINAL"), ("Unknown", 0, "UNKNOWN"),
])
def test_broker_outcome_is_separate_from_strategy_ledger(journal, order_state, filled, expected):
    row = _attempted(journal)
    fact = _fact(row, order_state=order_state, filled=filled)
    result = _route(journal).reconcile(_intent(), "event-1", fact)
    assert result["reconciliation_state"] == expected
    assert result["ledger_reconciled"] is False
    assert result["baseline_reconciled"] is False
    assert result["execution_authorized"] is False
    assert journal.get(row["account_session"], row["command_id"])["state"] == "OBSERVED"
    assert _route(journal).reconcile(_intent(), "event-1", fact)["status"] == "DUPLICATE"


def test_conflicting_duplicate_never_reaches_ledger_sink(journal):
    row = _attempted(journal)
    route = _route(journal)
    route.reconcile(_intent(), "event-1", _fact(row))
    calls = []
    result = route.reconcile(_intent(), "event-1", _fact(row, order_state="Cancelled"), ledger_sink=calls.append)
    assert result["status"] == "CONFLICT"
    assert result["reconciliation_state"] == "UNKNOWN"
    assert calls == []


def test_cancel_candidate_cannot_claim_ordinary_callback_acknowledgement(journal):
    intent = {key: value for key, value in _intent().items() if key in {
        "intent_id", "source", "account_session", "scope", "instrument",
    }} | {"operation": "cancel", "order_id": "target-1"}
    row = _attempted(journal, intent)
    result = _route(journal).reconcile(intent, "event-1", _fact(row, order_id="target-1"))
    assert result["reason"] == "UNSUPPORTED_OPERATION_ACKNOWLEDGEMENT_REQUIRED"
    assert result["reconciliation_state"] == "UNKNOWN"
    assert result["ledger_reconciled"] is False
    assert journal.broker_fact_count(row["account_session"]) == 0


def test_execution_commit_requires_exact_idempotent_sink_receipt(journal):
    row = _attempted(journal)
    fact = _fact(row, fact_type="EXECUTION", execution_id="execution-1", operation="Add",
                 execution_quantity=1, price=20000, order_state="Filled", filled=1)
    route = _route(journal)
    result = route.reconcile(_intent(), "event-1", fact, ledger_sink=lambda request: True)
    assert result["reconciliation_state"] == "EXECUTION_OBSERVED"
    assert result["ledger_reconciled"] is False
    calls = []

    def commit(request):
        calls.append(deepcopy(request))
        return {"committed": True, "idempotency_key": request["idempotency_key"],
                "fact_sha256": request["fact_sha256"]}

    for _ in range(2):
        result = route.reconcile(_intent(), "event-1", fact, ledger_sink=commit)
        assert result["ledger_reconciled"] is True
        assert result["strategy_ledger_event_committed"] is True
        assert result["baseline_reconciled"] is False
    assert calls[0]["idempotency_key"] == calls[1]["idempotency_key"]
    assert journal.observation_count(row["account_session"], "simulation_ledger_commit") == 1


def test_unmatched_overfill_is_not_reported_as_execution_observed(journal):
    row = _attempted(journal)
    calls = []
    fact = _fact(row, fact_type="EXECUTION", execution_id="execution-overfill",
                 operation="Add", execution_quantity=2, price=20000,
                 order_state="Filled", filled=1)

    result = _route(journal).reconcile(
        _intent(), "event-overfill", fact, ledger_sink=calls.append,
    )

    assert result["correlation_status"] == "UNMATCHED"
    assert result["projection_status"] == "PROJECTED"
    assert result["reconciliation_state"] == "UNKNOWN"
    assert result["ledger_reconciled"] is False
    assert result["strategy_ledger_event_committed"] is False
    assert result["baseline_reconciled"] is False
    assert result["execution_authorized"] is False
    assert calls == []
    assert journal.strategy_positions(row["account_session"]) == []
    assert journal._db.execute(
        "SELECT COUNT(*) FROM mffu_strategy_execution_events WHERE account_session=?",
        (row["account_session"],),
    ).fetchone()[0] == 0


@pytest.mark.parametrize("order_state,filled", [
    ("Working", 0), ("Filled", 1), ("Cancelled", 0), ("Rejected", 0),
])
def test_unmatched_order_callback_is_never_reported_as_pending_or_terminal(journal, order_state, filled):
    row = _attempted(journal)
    journal.record_dispatch_result(row["account_session"], "dispatch-1", {
        "command_id": row["command_id"], "operation": "submit",
        "instrument": row["payload"]["instrument"], "target_order_ids": ["expected-order"],
        "dispatch_status": "CALL_RETURNED", "dispatch_started_at_utc": "2026-12-11T14:59:59Z",
        "observed_at_utc": "2026-12-11T15:00:00Z",
    })
    calls = []

    result = _route(journal).reconcile(
        _intent(), "event-unmatched-order", _fact(
            row, order_id="unexpected-order", order_state=order_state, filled=filled,
        ), ledger_sink=calls.append,
    )

    assert result["correlation_status"] == "UNMATCHED"
    assert result["reconciliation_state"] == "UNKNOWN"
    assert result["ledger_reconciled"] is False
    assert result["strategy_ledger_event_committed"] is False
    assert result["baseline_reconciled"] is False
    assert result["execution_authorized"] is False
    assert calls == []
    assert journal.broker_fact_count(row["account_session"]) == 1
    stored = journal.broker_fact(row["account_session"], "event-unmatched-order")
    assert stored["order_id"] == "unexpected-order"
    assert stored["order_state"] == order_state
    assert journal.strategy_positions(row["account_session"]) == []
    assert journal._db.execute(
        "SELECT COUNT(*) FROM mffu_strategy_execution_events WHERE account_session=?",
        (row["account_session"],),
    ).fetchone()[0] == 0


def test_execution_without_price_is_not_a_fill(journal):
    row = _attempted(journal)
    with pytest.raises(ValueError, match="positive finite price"):
        _route(journal).reconcile(_intent(), "event-1", _fact(
            row, fact_type="EXECUTION", execution_id="execution-1", operation="Add", execution_quantity=1,
        ))


def test_mismatched_source_terms_cannot_reconcile(journal):
    row = _attempted(journal)
    with pytest.raises(ValueError, match="source intent"):
        _route(journal).reconcile(_intent(quantity=2), "event-1", _fact(row))
    assert journal.broker_fact_count(row["account_session"]) == 0


def test_command_order_identity_cannot_change_after_restart(journal):
    row = _attempted(journal)
    _route(journal).reconcile(_intent(), "event-1", _fact(row))
    recovered = MffuCommandJournal(journal.path)
    try:
        with pytest.raises(ValueError, match="order identity changed"):
            _route(recovered).reconcile(_intent(), "event-2", _fact(row, order_id="alien-order"))
        assert recovered.broker_fact_count(row["account_session"]) == 1
    finally:
        recovered.close()


def test_execution_identity_cannot_be_corrected_into_another_command(journal):
    row = _attempted(journal)
    fact = _fact(row, fact_type="EXECUTION", execution_id="execution-1", operation="Add",
                 execution_quantity=1, price=20000)
    _route(journal).reconcile(_intent(), "event-1", fact)
    other_intent = _intent(intent_id="other-intent")
    other = _attempted(journal, other_intent)
    with pytest.raises(ValueError, match="another command or order"):
        _route(journal).reconcile(other_intent, "event-2", _fact(
            other, fact_type="EXECUTION", execution_id="execution-1", operation="Correction",
            execution_quantity=1, price=20001,
        ))


def test_ledger_sink_failure_never_reports_a_commit_and_is_retryable(journal):
    row = _attempted(journal)
    fact = _fact(row, fact_type="EXECUTION", execution_id="execution-1", operation="Add",
                 execution_quantity=1, price=20000)

    def unavailable(request):
        raise RuntimeError("ledger unavailable")

    with pytest.raises(RuntimeError, match="ledger unavailable"):
        _route(journal).reconcile(_intent(), "event-1", fact, ledger_sink=unavailable)
    assert journal.broker_fact_count(row["account_session"]) == 1
    assert journal.observation_count(row["account_session"], "simulation_ledger_commit") == 0
    result = _route(journal).reconcile(_intent(), "event-1", fact)
    assert result["status"] == "DUPLICATE"
    assert result["ledger_reconciled"] is False


def test_canonical_execution_replay_and_bridge_defaults_share_sink_receipt(journal):
    row = _attempted(journal)
    route = _route(journal)
    fact = _fact(row, fact_type="EXECUTION", execution_id="execution-1", operation="Add",
                 execution_quantity=1, price=20000, name_tag="ICARUS-CMD-" + row["command_id"])
    # The bridge may persist the exact event first, with default fields explicit.
    bridge_fact = {key: value for key, value in fact.items() if key != "account_session"}
    bridge_fact.update(average_fill_price=None, limit_price=None, stop_price=None)
    assert journal.record_broker_fact(row["account_session"], "event-1", **bridge_fact)["status"] == "NEW"
    calls = []

    def commit(request):
        calls.append(request)
        return {"committed": True, "idempotency_key": request["idempotency_key"],
                "fact_sha256": request["fact_sha256"]}

    first = route.reconcile(_intent(), "event-1", fact, ledger_sink=commit)
    replay = {**fact, "price": 20000.0, "average_fill_price": None,
              "limit_price": None, "stop_price": None}
    second = route.reconcile(_intent(), "event-1", replay, ledger_sink=commit)
    assert first["status"] == second["status"] == "DUPLICATE"
    assert first["ledger_reconciled"] is second["ledger_reconciled"] is True
    assert calls[0]["fact_sha256"] == calls[1]["fact_sha256"]
    assert calls[0]["idempotency_key"] == calls[1]["idempotency_key"]
    assert calls[0]["fact"] == journal.broker_fact(row["account_session"], "event-1")
    assert calls[0]["fact"]["name_tag"] == fact["name_tag"]
    assert calls[0]["fact"]["event_id"] == "event-1"


def test_reconcile_by_command_recovers_durable_original_after_restart(journal):
    row = _attempted(journal)
    recovered = MffuCommandJournal(journal.path)
    try:
        result = _route(recovered).reconcile_by_command(
            row["account_session"], row["command_id"], "event-1", _fact(row),
        )
        assert result["reconciliation_state"] == "PENDING"
        original = recovered.route_intent(row["account_session"], row["command_id"])
        assert original is not None
        assert original["intent_id"] == _intent()["intent_id"]
        with pytest.raises(ValueError, match="no durable original"):
            _route(recovered).reconcile_by_command("other-session", row["command_id"], "event-1", _fact(row))
    finally:
        recovered.close()


def test_legacy_digest_only_command_cannot_reconcile(journal):
    intent, command_id, payload = MffuSimulationRoute._intent(_intent())
    journal.record_observation(intent["account_session"], "simulation_route_intent", command_id, intent)
    row = journal.create(intent["account_session"], command_id, payload)
    journal.claim_for_dispatch(intent["account_session"])
    with pytest.raises(ValueError, match="durable original"):
        _route(journal).reconcile(intent, "event-1", _fact(row))
    assert journal.broker_fact_count(intent["account_session"]) == 0


def test_produce_canonicalizes_equivalent_price_terms(journal):
    row = _route(journal).produce(_intent(order_type="Limit", limit_price=20000))
    replay = _route(journal).produce(_intent(order_type="Limit", limit_price=20000.0))
    assert replay["intent_status"] == "DUPLICATE"
    assert replay["command_id"] == row["command_id"]
    assert journal.route_intent(row["account_session"], row["command_id"])["limit_price"] == 20000.0


def test_hostile_nested_values_rejected_before_deepcopy(journal):
    nested = []
    for _ in range(3000):
        nested = [nested]
    recursive = {}
    recursive["self"] = recursive
    route = _route(journal)
    for value in (nested, recursive, True, object()):
        with pytest.raises(ValueError):
            route.produce(_intent(instrument=value))
    row = _attempted(journal)
    for value in (nested, recursive, True, object()):
        with pytest.raises(ValueError):
            route.reconcile(_intent(), "event-1", _fact(row, price=value))
    assert journal.broker_fact_count(row["account_session"]) == 0


@pytest.mark.parametrize("operation,fields", [
    ("cancel", {"order_id": "target-1"}),
    ("change", {"order_id": "target-1", "quantity": 2, "limit_price": 20000, "stop_price": 0}),
    ("flatten", {}),
])
def test_non_submit_candidates_require_real_operation_receipt(journal, operation, fields):
    intent = {key: value for key, value in _intent().items() if key in {
        "intent_id", "source", "account_session", "scope", "instrument",
    }} | {"operation": operation, **fields}
    row = _attempted(journal, intent)
    assert row["operation_acknowledgement_required"] is True
    calls = []
    result = _route(journal).reconcile_by_command(
        row["account_session"], row["command_id"], "event-1", _fact(row, order_state="Cancelled"),
        ledger_sink=calls.append,
    )
    assert result["status"] == "BLOCKED"
    assert result["reason"] == "UNSUPPORTED_OPERATION_ACKNOWLEDGEMENT_REQUIRED"
    assert result["reconciliation_state"] == "UNKNOWN"
    assert calls == []
    assert journal.broker_fact_count(row["account_session"]) == 0
    assert journal.get(row["account_session"], row["command_id"])["state"] == "ATTEMPTED"
