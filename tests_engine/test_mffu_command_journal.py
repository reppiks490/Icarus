import os
import sqlite3
import stat
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from icarus_engine.account_connections import ConnectionManager
from icarus_engine.mffu_command_journal import MffuCommandJournal


def intent(method="entry", **args):
    return {"schema_version": "icarus.strategy-order-intent/1", "intent_id": "p1", "sequence": 1,
            "source": "PulseStrategy", "asset": "MNQ", "bar_index": 10, "bar_ts": 1700000000,
            "method": method, "args": args, "execution_authorized": False}


@pytest.mark.parametrize(("method", "fields"), [
    ("entry", {"id": "L", "direction": 1, "qty": 1, "limit": 20012.25}),
    ("exit", {"id": "X", "from_entry": "L", "qty": None, "profit": 4, "loss": 8, "limit": None, "stop": 20000}),
    ("close", {"entry_id": "L"}), ("cancel", {"id": "L"}), ("cancel_pending_entries", {"entry_ids": ["L", "S"]}),
])
def test_strategy_terms_round_trip_through_restart(tmp_path, method, fields):
    path = tmp_path / "journal.db"
    payload = intent(method, **fields, comment="private note")
    journal = MffuCommandJournal(path)
    assert journal.record_strategy_proposal("session", payload)["status"] == "NEW"
    journal.close()
    journal = MffuCommandJournal(path)
    assert journal.record_strategy_proposal("session", payload)["status"] == "DUPLICATE"
    assert journal.proposals("session")[0]["order_terms"] == fields
    assert journal.proposals("other") == []
    journal.close()
    assert b"private note" not in path.read_bytes()


def test_racing_prices_cannot_share_an_intent_receipt(tmp_path):
    path = tmp_path / "journal.db"
    writers = [MffuCommandJournal(path), MffuCommandJournal(path)]
    intents = [intent(id="L", qty=1, direction=1, limit=price) for price in (20012.25, 20020)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(w.record_strategy_proposal, "s", p) for w, p in zip(writers, intents)]
        statuses = [f.result()["status"] for f in futures]
    assert sorted(statuses) == ["CONFLICT", "NEW"]
    assert writers[0].proposals("s")[0]["order_terms"] == intents[statuses.index("NEW")]["args"]
    assert writers[0].observation_count("s", "strategy_intent") == 1
    for writer in writers:
        writer.close()


def test_legacy_terms_require_matching_original_receipt(tmp_path):
    journal = MffuCommandJournal(tmp_path / "journal.db")
    p = intent(id="L", qty=1, direction=1, limit=20012.25)
    journal.record_proposal("s", "p1", sequence=1, bar_index=10, bar_ts=1700000000, source="PulseStrategy",
                            asset="MNQ", method="entry", side="long", quantity=1)
    assert journal.record_strategy_proposal("s", p)["status"] == "CONFLICT"
    assert journal.proposals("s")[0]["order_terms"] is None
    assert journal.observation_count("s", "strategy_intent") == 0
    journal.record_observation("s", "strategy_intent", "p1", p)
    changed = intent(id="L", qty=1, direction=1, limit=19000)
    assert journal.record_strategy_proposal("s", changed)["status"] == "CONFLICT"
    assert journal.proposals("s")[0]["order_terms"] is None
    assert journal.record_strategy_proposal("s", p)["status"] == "DUPLICATE"
    assert journal.proposals("s")[0]["order_terms"] == p["args"]
    journal.close()


def test_command_receipts_are_idempotent_and_payload_immutable(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    first = journal.create("session-a", "cmd-1", {"action": "submit", "quantity": 1})
    duplicate = journal.create("session-a", "cmd-1", {"quantity": 1, "action": "submit"})
    assert first == duplicate
    assert first["account_session"] == "session-a"
    assert first["state"] == "CREATED"
    assert first["automatic_replay_allowed"] is False
    with pytest.raises(ValueError, match="reused"):
        journal.create("session-a", "cmd-1", {"action": "submit", "quantity": 2})
    journal.close()



def test_command_outbox_claim_is_atomic_and_never_redelivered_after_restart(tmp_path):
    path = tmp_path / "mffu.sqlite3"
    first = MffuCommandJournal(path)
    second = MffuCommandJournal(path)
    first.create("session-a", "cmd-once", {"action": "submit", "quantity": 1})

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda journal: journal.claim_created("session-a"), (first, second)))

    delivered = [item for batch in results for item in batch]
    assert [item["command_id"] for item in delivered] == ["cmd-once"]
    assert delivered[0]["state"] == "DELIVERED"
    assert delivered[0]["automatic_replay_allowed"] is False
    assert first.claim_created("session-a") == []

    first.close()
    second.close()
    recovered = MffuCommandJournal(path)
    assert recovered.claim_created("session-a") == []
    assert recovered.get("session-a", "cmd-once")["state"] == "DELIVERED"
    recovered.close()



def test_dispatch_claim_marks_attempted_before_delivery_and_is_not_replayed(tmp_path):
    path = tmp_path / "mffu.sqlite3"
    journal = MffuCommandJournal(path)
    journal.create("session-a", "cmd-dispatch", {
        "operation": "submit", "instrument": "MNQ 12-26", "action": "Buy",
        "order_type": "Market", "quantity": 1, "limit_price": 0.0, "stop_price": 0.0,
    })

    result = journal.claim_for_dispatch("session-a")

    assert len(result) == 1
    assert result[0]["command_id"] == "cmd-dispatch"
    assert result[0]["state"] == "ATTEMPTED"
    assert result[0]["automatic_replay_allowed"] is False
    assert journal.get("session-a", "cmd-dispatch")["state"] == "ATTEMPTED"
    journal.close()

    recovered = MffuCommandJournal(path)
    assert recovered.claim_for_dispatch("session-a") == []
    assert recovered.get("session-a", "cmd-dispatch")["state"] == "ATTEMPTED"
    recovered.close()



def test_dispatch_claim_rejects_invalid_payload_without_marking_attempted(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    journal.create("session-a", "cmd-invalid", {
        "operation": "submit", "instrument": "MNQ 12-26", "action": "Buy",
        "order_type": "Market", "quantity": 11, "limit_price": 0.0, "stop_price": 0.0,
    })

    assert journal.claim_for_dispatch("session-a") == []

    assert journal.get("session-a", "cmd-invalid")["state"] == "REJECTED"
    assert journal.transitions("session-a", "cmd-invalid")[-1] == {
        "revision": 1, "state": "REJECTED", "detail": "dispatch wire validation failed: submit quantity is outside the NinjaTrader adapter bound",
    }
    journal.close()


def test_dispatch_claim_rejects_noncanonical_instrument_and_order_id_without_claiming(tmp_path):
    payloads = {
        "cmd-space-instrument": {"operation": "flatten", "instrument": "MNQ 12-26 "},
        "cmd-space-order-id": {"operation": "cancel", "instrument": "MNQ 12-26", "order_id": "NT-order-1 "},
    }
    for command_id, payload in payloads.items():
        journal = MffuCommandJournal(tmp_path / f"{command_id}.sqlite3")
        journal.create("session-a", command_id, payload)
        assert journal.claim_for_dispatch("session-a") == []
        assert journal.get("session-a", command_id)["state"] == "REJECTED"
        journal.close()


def test_submit_dispatch_accepts_optional_empty_name_values(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    for suffix, name in (("null", None), ("empty", "")):
        command_id = f"cmd-name-{suffix}"
        journal.create("session-a", command_id, {
            "operation": "submit", "instrument": "MNQ 12-26", "action": "Buy",
            "order_type": "Market", "quantity": 1, "limit_price": 0.0, "stop_price": 0.0,
            "name": name,
        })
    claimed = journal.claim_for_dispatch("session-a")
    assert {item["command_id"] for item in claimed} == {"cmd-name-null", "cmd-name-empty"}
    journal.close()


def test_dispatch_claim_skips_and_rejects_invalid_rows_without_poisoning_later_valid_commands(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    journal.create("session-a", "cmd-invalid-first", {
        "operation": "submit", "instrument": "MNQ 12-26", "action": [],
        "order_type": "Market", "quantity": 1, "limit_price": 0.0, "stop_price": 0.0,
    })
    journal.create("session-a", "cmd-valid-second", {
        "operation": "flatten", "instrument": "MNQ 12-26",
    })

    claimed = journal.claim_for_dispatch("session-a")

    assert [item["command_id"] for item in claimed] == ["cmd-valid-second"]
    assert journal.get("session-a", "cmd-invalid-first")["state"] == "REJECTED"
    assert journal.get("session-a", "cmd-valid-second")["state"] == "ATTEMPTED"
    journal.close()


def test_selected_dispatch_cannot_claim_another_producers_commands(tmp_path):
    path = tmp_path / "mffu.sqlite3"
    journal = MffuCommandJournal(path)
    payload = {"operation": "flatten", "instrument": "MNQ 12-26"}
    journal.create("s", "unrelated", payload)
    journal.create("s", "admitted", payload)
    journal.create("other", "admitted", payload)
    claimed = journal.claim_for_dispatch("s", command_ids=["admitted"])
    assert [row["command_id"] for row in claimed] == ["admitted"]
    assert journal.get("s", "unrelated")["state"] == "CREATED"
    assert journal.get("other", "admitted")["state"] == "CREATED"
    journal.close()
    journal = MffuCommandJournal(path)
    assert journal.claim_for_dispatch("s", command_ids=["admitted"]) == []
    assert journal.claim_for_dispatch("s", command_ids=[]) == []
    assert journal.get("s", "unrelated")["state"] == "CREATED"
    journal.close()


@pytest.mark.parametrize("selection", ["admitted", ["admitted", "admitted"], [True], ["x"] * 17, [" admitted "]])
def test_invalid_dispatch_selection_changes_no_command(tmp_path, selection):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    journal.create("s", "admitted", {"operation": "flatten", "instrument": "MNQ 12-26"})
    with pytest.raises(ValueError):
        journal.claim_for_dispatch("s", command_ids=selection)
    assert journal.get("s", "admitted")["state"] == "CREATED"
    journal.close()


def test_dispatch_claim_rejects_utf16_overlength_optional_name(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    name = "😀" * 26
    journal.create("session-a", "cmd-unicode-name", {
        "operation": "submit", "instrument": "MNQ 12-26", "action": "Buy",
        "order_type": "Market", "quantity": 1, "limit_price": 0.0, "stop_price": 0.0,
        "name": name,
    })

    assert journal.claim_for_dispatch("session-a") == []
    assert journal.get("session-a", "cmd-unicode-name")["state"] == "REJECTED"
    journal.close()


def test_dispatch_claim_rejects_command_ids_that_cannot_fit_order_name_tag(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    journal.create("session-a", "x" * 40, {
        "operation": "flatten", "instrument": "MNQ 12-26",
    })

    assert journal.claim_for_dispatch("session-a") == []

    assert journal.get("session-a", "x" * 40)["state"] == "REJECTED"
    journal.close()


def test_attempted_command_is_not_replayed_and_correlated_broker_event_observes_it(tmp_path):
    path = tmp_path / "mffu.sqlite3"
    journal = MffuCommandJournal(path)
    journal.create("session-a", "cmd-submit", {
        "operation": "submit", "instrument": "MNQ 12-26", "action": "Buy",
        "order_type": "Limit", "quantity": 1, "limit_price": 20000.0, "stop_price": 0.0,
    })
    assert len(journal.claim_created("session-a")) == 1

    attempted = journal.mark_attempted("session-a", "cmd-submit")
    assert attempted["state"] == "ATTEMPTED"
    assert attempted["automatic_replay_allowed"] is False
    assert journal.mark_attempted("session-a", "cmd-submit")["revision"] == attempted["revision"]

    fact = journal.record_broker_fact(
        "session-a", "event-1", fact_type="ORDER_OUTCOME", instrument="MNQ 12-26",
        order_id="broker-order-1", command_id="cmd-submit", order_state="Accepted",
        action="Buy", order_type="Limit", quantity=1, filled=0,
    )
    assert fact["status"] == "NEW"
    assert fact["correlation_status"] == "MATCHED_TO_COMMAND"
    assert fact["ledger_reconciled"] is False
    assert journal.get("session-a", "cmd-submit")["state"] == "OBSERVED"

    journal.close()
    recovered = MffuCommandJournal(path)
    assert recovered.get("session-a", "cmd-submit")["state"] == "OBSERVED"
    assert recovered.claim_created("session-a") == []
    recovered.close()


def test_command_correlated_execution_larger_than_order_is_retained_unmatched(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    create_attempted_submit(journal, "account-a", "cmd-one", quantity=1)

    recorded = record_command_add(
        journal, "account-a", "overfill-single", "cmd-one", execution_id="exec-overfill",
        order_quantity=1, filled=1, execution_quantity=2,
    )

    assert recorded["correlation_status"] == "UNMATCHED"
    stored = journal.broker_fact("account-a", "overfill-single")
    assert stored is not None and stored["execution_quantity"] == 2
    assert journal.apply_strategy_execution_add("account-a", "overfill-single")["status"] == "UNMATCHED"
    assert journal.strategy_positions("account-a") == []
    journal.close()


@pytest.mark.parametrize("second_order_id", ["broker-order-1", "broker-order-2"])
def test_cumulative_command_execution_overfill_is_retained_without_projection(tmp_path, second_order_id):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    create_attempted_submit(journal, "account-a", "cmd-one", quantity=1)
    receipt = dispatch_receipt(command_id="cmd-one", status="OUTCOME_UNKNOWN", targets=[])
    receipt["instrument"] = "MNQ 03-27"
    journal.record_dispatch_result("account-a", "dispatch", receipt)
    first = record_command_add(
        journal, "account-a", "fill-one", "cmd-one", execution_id="exec-one",
        order_quantity=1, filled=1, execution_quantity=1,
    )
    assert first["correlation_status"] == "MATCHED_TO_COMMAND"
    assert journal.apply_strategy_execution_add("account-a", "fill-one")["net_quantity"] == 1

    second = record_command_add(
        journal, "account-a", "fill-two", "cmd-one", execution_id="exec-two",
        order_id=second_order_id, order_quantity=1, filled=None, execution_quantity=1,
    )

    assert second["correlation_status"] == "UNMATCHED"
    stored = journal.broker_fact("account-a", "fill-two")
    assert stored is not None and stored["execution_quantity"] == 1
    assert journal.apply_strategy_execution_add("account-a", "fill-two")["status"] == "UNMATCHED"
    assert journal.strategy_positions("account-a")[0]["net_quantity"] == 1
    assert len(journal.broker_facts("account-a")) == 2
    journal.close()


def test_cumulative_command_partial_fills_within_order_quantity_project_once(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    create_attempted_submit(journal, "account-a", "cmd-two", quantity=2)
    first = record_command_add(
        journal, "account-a", "fill-one", "cmd-two", execution_id="exec-one",
        order_quantity=2, filled=1, execution_quantity=1,
    )
    assert first["correlation_status"] == "MATCHED_TO_COMMAND"
    assert journal.apply_strategy_execution_add("account-a", "fill-one")["net_quantity"] == 1

    second = record_command_add(
        journal, "account-a", "fill-two", "cmd-two", execution_id="exec-two",
        order_quantity=2, filled=2, execution_quantity=1,
    )

    assert second["correlation_status"] == "MATCHED_TO_COMMAND"
    assert journal.apply_strategy_execution_add("account-a", "fill-two")["net_quantity"] == 2
    assert journal.strategy_positions("account-a")[0]["net_quantity"] == 2
    journal.close()


@pytest.mark.parametrize("projection_status", ["NOT_APPLICABLE", "UNKNOWN"])
def test_legacy_or_unknown_execution_projection_status_cannot_mutate_strategy_position(
        tmp_path, projection_status):
    path = tmp_path / "mffu.sqlite3"
    journal = MffuCommandJournal(path)
    create_attempted_submit(journal, "account-a", "cmd-one", quantity=1)
    recorded = record_command_add(
        journal, "account-a", "legacy-fill", "cmd-one", execution_id="legacy-exec",
        order_quantity=1, filled=1, execution_quantity=1,
    )
    assert recorded["correlation_status"] == "MATCHED_TO_COMMAND"

    with sqlite3.connect(path) as db:
        db.execute(
            "UPDATE mffu_broker_facts SET projection_status=? WHERE event_id=?",
            (projection_status, "legacy-fill"),
        )

    result = journal.apply_strategy_execution_add("account-a", "legacy-fill")

    assert result["status"] == "BLOCKED_UNMATCHED_EXECUTION"
    assert result["execution_authorized"] is False
    assert journal.strategy_positions("account-a") == []
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM mffu_strategy_execution_events").fetchone()[0] == 0
    stored = journal.broker_fact("account-a", "legacy-fill")
    assert stored is not None and stored["execution_quantity"] == 1
    journal.close()


@pytest.mark.parametrize("linkage", ["command", "proposal", "route"])
def test_precolumn_migrated_matched_add_still_consumes_fill_budget_after_restart(tmp_path, linkage):
    path = tmp_path / "mffu.sqlite3"
    journal = MffuCommandJournal(path)
    proposal_tag = "strategy-tag"
    if linkage != "proposal":
        create_attempted_submit(journal, "account-a", "cmd-a", quantity=1)
    if linkage != "command":
        journal.record_proposal(
            "account-a", "p1", **proposal(quantity=1,
                command_id=None, name_tag=proposal_tag),
        )
    if linkage == "route":
        intent = route_intent(session="account-a")
        intent.update(intent_id="p1", instrument="MNQ 03-27", order_type="Market",
                      quantity=1, limit_price=0.0, stop_price=0.0)
        assert journal.record_route_intent("account-a", "cmd-a", intent) == "NEW"

    if linkage == "command":
        first = record_command_add(
            journal, "account-a", "old-fill", "cmd-a", execution_id="old-exec",
            order_quantity=1, filled=1, execution_quantity=1,
        )
    else:
        first = record_fact(
            journal, "account-a", "old-fill", execution_id="old-exec", name_tag=proposal_tag,
            order_id="broker-order-1", quantity=1, filled=1, execution_quantity=1,
        )
    assert first["correlation_status"] == (
        "MATCHED_TO_COMMAND" if linkage == "command" else "MATCHED_TO_PROPOSAL"
    )
    assert journal.apply_strategy_execution_add("account-a", "old-fill")["net_quantity"] == 1
    journal.close()

    # Recreate the pre-column schema and remove indexes that referenced the newer column.
    with closing(sqlite3.connect(path)) as db, db:
        for index in (
            "mffu_fill_command", "mffu_fill_tag", "mffu_fill_command_all", "mffu_fill_tag_all",
        ):
            db.execute(f"DROP INDEX IF EXISTS {index}")
        db.execute("ALTER TABLE mffu_broker_facts DROP COLUMN projection_status")

    # Reopening performs the actual schema migration, assigning NOT_APPLICABLE.
    journal = MffuCommandJournal(path)
    migrated = next(row for row in journal.broker_facts("account-a") if row["event_id"] == "old-fill")
    assert migrated["projection_status"] == "NOT_APPLICABLE"

    if linkage == "proposal":
        second = record_fact(
            journal, "account-a", "new-fill", execution_id="new-exec", name_tag=proposal_tag,
            order_id="broker-order-2", quantity=1, filled=None, execution_quantity=1,
        )
    else:
        second = record_command_add(
            journal, "account-a", "new-fill", "cmd-a", execution_id="new-exec",
            order_quantity=1, filled=None, execution_quantity=1, order_id="broker-order-2",
        )

    assert second["correlation_status"] == "UNMATCHED"
    assert second["execution_authorized"] is False
    stored = journal.broker_fact("account-a", "new-fill")
    assert stored is not None and stored["execution_quantity"] == 1
    assert journal.apply_strategy_execution_add("account-a", "new-fill")["status"] == "UNMATCHED"
    assert journal.strategy_positions("account-a")[0]["net_quantity"] == 1
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM mffu_strategy_execution_events").fetchone()[0] == 1
    journal.close()


def test_mark_attempted_rejects_invalid_delivered_payload_durably(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    journal.create("session-a", "cmd-invalid-delivered", {"action": "submit"})
    assert journal.claim_created("session-a")

    with pytest.raises(ValueError, match="failed wire validation"):
        journal.mark_attempted("session-a", "cmd-invalid-delivered")

    assert journal.get("session-a", "cmd-invalid-delivered")["state"] == "REJECTED"
    assert journal.transitions("session-a", "cmd-invalid-delivered")[-1]["state"] == "REJECTED"
    journal.close()


def test_manual_prepared_transition_validates_stored_payload(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    journal.create("session-a", "cmd-invalid-prepared", {"operation": "submit"})
    journal.transition("session-a", "cmd-invalid-prepared", "DELIVERED")

    with pytest.raises(ValueError, match="invalid submit command fields"):
        journal.transition("session-a", "cmd-invalid-prepared", "PREPARED")

    assert journal.get("session-a", "cmd-invalid-prepared")["state"] == "DELIVERED"
    journal.close()


def test_only_delivered_command_can_cross_attempt_boundary(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    journal.create("session-a", "cmd-new", {"action": "submit", "quantity": 1})
    with pytest.raises(ValueError, match="delivered"):
        journal.mark_attempted("session-a", "cmd-new")
    journal.close()


def test_transitions_are_monotonic_and_scoped_to_account_session(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    journal.create("session-a", "cmd-1", {"operation": "flatten", "instrument": "MNQ 12-26"})
    for state in ("DELIVERED", "PREPARED", "ATTEMPTED", "OBSERVED"):
        record = journal.transition("session-a", "cmd-1", state)
        assert record["account_session"] == "session-a"
    assert record["state"] == "OBSERVED"
    assert record["revision"] == 4
    with pytest.raises(ValueError, match="invalid command transition"):
        journal.transition("session-a", "cmd-1", "ATTEMPTED")
    with pytest.raises(KeyError):
        journal.get("session-b", "cmd-1")
    assert [event["state"] for event in journal.transitions("session-a", "cmd-1")] == [
        "CREATED", "DELIVERED", "PREPARED", "ATTEMPTED", "OBSERVED"
    ]
    journal.close()


def test_restart_preserves_attempted_for_explicit_reconciliation_without_replay(tmp_path):
    path = tmp_path / "mffu.sqlite3"
    journal = MffuCommandJournal(path)
    journal.create("session-a", "cmd-1", {"operation": "flatten", "instrument": "MNQ 12-26"})
    journal.transition("session-a", "cmd-1", "DELIVERED")
    journal.transition("session-a", "cmd-1", "PREPARED")
    journal.transition("session-a", "cmd-1", "ATTEMPTED")
    journal.close()

    recovered = MffuCommandJournal(path)
    concurrent_reader = MffuCommandJournal(path)
    record = recovered.get("session-a", "cmd-1")
    assert record["state"] == "ATTEMPTED"
    assert record["automatic_replay_allowed"] is False
    assert record["durable_storage"] is True
    assert recovered.transitions("session-a", "cmd-1")[-1]["state"] == "ATTEMPTED"
    with pytest.raises(ValueError, match="invalid command transition"):
        recovered.transition("session-a", "cmd-1", "ATTEMPTED")
    assert concurrent_reader.get("session-a", "cmd-1")["state"] == "ATTEMPTED"
    recovered.close()
    concurrent_reader.close()


def test_restart_leaves_prepared_command_unattempted(tmp_path):
    path = tmp_path / "mffu.sqlite3"
    journal = MffuCommandJournal(path)
    journal.create("session-a", "cmd-1", {"operation": "cancel", "instrument": "MNQ 12-26", "order_id": "NT-order-1"})
    journal.transition("session-a", "cmd-1", "DELIVERED")
    journal.transition("session-a", "cmd-1", "PREPARED")
    journal.close()

    recovered = MffuCommandJournal(path)
    assert recovered.get("session-a", "cmd-1")["state"] == "PREPARED"
    recovered.close()


def test_invalid_or_nonfinite_command_data_is_rejected(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    with pytest.raises(ValueError):
        journal.create("session-a", "cmd-1", {"price": float("nan")})
    with pytest.raises(ValueError):
        journal.create("session-a", "cmd-1", ["not", "an", "object"])
    journal.close()


def test_in_memory_storage_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="file-backed"):
        MffuCommandJournal(":memory:")


def test_readback_observations_are_durable_and_conflicts_are_detected(tmp_path):
    path = tmp_path / "mffu.sqlite3"
    journal = MffuCommandJournal(path)
    assert journal.record_observation("session-a", "account_event", "evt-1", {"state": "Working"}) == "NEW"
    assert journal.record_observation("session-a", "account_event", "evt-1", {"state": "Working"}) == "DUPLICATE"
    assert journal.record_observation("session-a", "account_event", "evt-1", {"state": "Filled"}) == "CONFLICT"
    journal.close()

    recovered = MffuCommandJournal(path)
    assert recovered.record_observation("session-a", "account_event", "evt-1", {"state": "Working"}) == "DUPLICATE"
    assert recovered.observation_count("session-a", "account_event") == 1
    recovered.close()


def test_readback_receipts_store_only_payload_hashes_and_are_session_scoped(tmp_path):
    path = tmp_path / "mffu.sqlite3"
    journal = MffuCommandJournal(path)
    payload = {"label": "owner-token-do-not-persist"}
    assert journal.record_observation("account-a", "account_event", "evt-1", payload) == "NEW"
    assert journal.record_observation("account-b", "account_event", "evt-1", payload) == "NEW"
    journal.close()

    with sqlite3.connect(path) as db:
        columns = {row[1] for row in db.execute("PRAGMA table_info(mffu_observations)")}
        values = list(db.execute("SELECT * FROM mffu_observations"))
    assert "payload_sha256" in columns
    assert "payload_json" not in columns
    assert len(values) == 2
    assert all("owner-token-do-not-persist" not in str(row) for row in values)


def proposal(**changes):
    row = {
        "sequence": 7,
        "bar_index": 101,
        "bar_ts": 1700000000,
        "source": "PulseStrategy",
        "asset": "MNQ",
        "method": "entry",
        "side": "long",
        "quantity": 2,
        "command_id": "cmd-a",
        "name_tag": "ICARUS-proposal-7",
    }
    row.update(changes)
    return row


def fact(event_id, **changes):
    row = {
        "fact_type": "EXECUTION",
        "instrument": "MNQ 03-27",
        "order_id": "NT-order-1",
        "command_id": None,
        "name_tag": None,
        "execution_id": "NT-exec-1",
        "operation": "Add",
        "order_state": "Filled",
        "action": "Buy",
        "order_type": "Market",
        "quantity": 1,
        "filled": 1,
        "execution_quantity": 1,
        "price": 20000.25,
        "observed_at_utc": "2026-12-04T12:00:00Z",
    }
    row.update(changes)
    return row


def record_fact(journal, account_session, event_id, **fields):
    return journal.record_broker_fact(account_session, event_id, **fact(event_id, **fields))


def create_attempted_submit(journal, account_session, command_id, quantity):
    journal.create(account_session, command_id, {
        "operation": "submit", "instrument": "MNQ 03-27", "action": "Buy",
        "order_type": "Market", "quantity": quantity, "limit_price": 0.0, "stop_price": 0.0,
    })
    assert len(journal.claim_created(account_session)) == 1
    return journal.mark_attempted(account_session, command_id)


def record_command_add(journal, account_session, event_id, command_id, *, execution_id,
                       order_quantity, filled, execution_quantity, order_id="broker-order-1"):
    return journal.record_broker_fact(
        account_session, event_id, fact_type="EXECUTION", instrument="MNQ 03-27",
        order_id=order_id, command_id=command_id, execution_id=execution_id,
        operation="Add",
        order_state="Filled" if filled is not None and filled >= order_quantity else "PartFilled",
        action="Buy", order_type="Market", quantity=order_quantity, filled=filled,
        execution_quantity=execution_quantity, price=20000.25,
        observed_at_utc="2026-12-11T12:00:00Z",
    )


def correlated_execution_add(journal, account_session, event_id, *, execution_id="NT-exec-1",
                             instrument="MNQ 03-27", action="Buy", quantity=1, operation="Add"):
    tag = "ICARUS-" + event_id
    journal.record_proposal(
        account_session, "proposal-" + event_id, sequence=1, bar_index=1, bar_ts=1700000000,
        source="PulseStrategy", asset=instrument.split()[0], method="entry",
        side="long" if action in {"Buy", "Sell"} else "short", quantity=quantity,
        name_tag=tag,
    )
    return record_fact(
        journal, account_session, event_id, execution_id=execution_id, instrument=instrument,
        name_tag=tag, action=action, operation=operation, quantity=quantity, filled=quantity,
        execution_quantity=quantity if operation != "Remove" else 0,
    )


def test_minimized_proposal_records_are_durable_idempotent_and_conflict_checked(tmp_path):
    path = tmp_path / "mffu.sqlite3"
    journal = MffuCommandJournal(path)
    expected = proposal()
    result = journal.record_proposal("private-session-label", "proposal-7", **expected)
    assert result["status"] == "NEW"
    duplicate = journal.record_proposal("private-session-label", "proposal-7", **expected)
    assert duplicate["status"] == "DUPLICATE"
    conflict = journal.record_proposal("private-session-label", "proposal-7", **proposal(quantity=3))
    assert conflict["status"] == "CONFLICT"
    assert result["execution_authorized"] is False
    rows = journal.proposals("private-session-label")
    assert len(rows) == 1
    assert rows[0]["quantity"] == 2
    assert "args" not in rows[0]
    journal.close()

    with sqlite3.connect(path) as db:
        stored = db.execute("SELECT account_session,sequence,bar_index,bar_ts,source,asset,method,side,quantity,command_id,name_tag FROM mffu_proposals").fetchone()
    assert stored[0] != "private-session-label"
    assert "args" not in {"sequence", "bar_index", "bar_ts", "source", "asset", "method", "side", "quantity", "command_id", "name_tag"}


def test_broker_event_ids_are_account_scoped_idempotent_and_conflict_checked(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    first = record_fact(journal, "account-a", "event-1")
    assert first["status"] == "NEW"
    assert record_fact(journal, "account-a", "event-1")["status"] == "DUPLICATE"
    assert record_fact(journal, "account-a", "event-1", price=20001.0)["status"] == "CONFLICT"
    assert record_fact(journal, "account-b", "event-1")["status"] == "NEW"
    assert len(journal.broker_facts("account-a")) == 1
    assert len(journal.broker_facts("account-b")) == 1
    journal.close()


def test_execution_corrections_append_history_and_update_account_scoped_projection(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    assert record_fact(journal, "account-a", "add-1")["status"] == "NEW"
    projection = journal.execution_projection("account-a", "NT-exec-1")
    assert projection["active"] is True
    assert projection["correlation_status"] == "UNMATCHED"
    assert projection["ledger_reconciled"] is False

    correction = record_fact(
        journal, "account-a", "correction-1", operation="Correction", quantity=1,
        filled=1, price=19999.75, observed_at_utc="2026-12-04T12:00:01Z",
    )
    assert correction["status"] == "NEW"
    assert correction["correlation_status"] == "UNMATCHED"
    corrected = journal.execution_projection("account-a", "NT-exec-1")
    assert corrected["latest_event_id"] == "correction-1"
    assert corrected["fact"]["price"] == 19999.75
    assert corrected["active"] is True
    assert len(journal.broker_facts("account-a")) == 2
    with pytest.raises(KeyError):
        journal.execution_projection("account-b", "NT-exec-1")
    journal.close()


def test_execution_quantity_delta_survives_restart_for_add_update_correction_and_remove(tmp_path):
    path = tmp_path / "mffu.sqlite3"
    journal = MffuCommandJournal(path)
    record_fact(journal, "account-a", "add-delta", quantity=10, filled=2, execution_quantity=2)
    journal.close()
    journal = MffuCommandJournal(path)
    record_fact(journal, "account-a", "update-delta", operation="Update", quantity=10,
                filled=3, execution_quantity=1, observed_at_utc="2026-12-04T12:00:01Z")
    record_fact(journal, "account-a", "correction-delta", operation="Correction", quantity=10,
                filled=3, execution_quantity=1, observed_at_utc="2026-12-04T12:00:02Z")
    record_fact(journal, "account-a", "remove-delta", operation="Remove", quantity=10,
                filled=3, execution_quantity=0, observed_at_utc="2026-12-04T12:00:03Z")
    persisted = [row["fact"]["execution_quantity"] for row in journal.broker_facts("account-a")]
    assert persisted == [2, 1, 1, 0]
    projection = journal.execution_projection("account-a", "NT-exec-1")
    assert projection["fact"]["execution_quantity"] == 0
    assert projection["active"] is False
    journal.close()


def test_strategy_position_add_is_account_instrument_scoped_and_does_not_touch_paper_fills(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    assert correlated_execution_add(journal, "account-a", "event-a1", execution_id="exec-a1")["correlation_status"] == "MATCHED_TO_PROPOSAL"
    result = journal.apply_strategy_execution_add("account-a", "event-a1")
    assert result["status"] == "NEW"
    assert result["net_quantity"] == 1
    assert result["ledger_reconciled"] is False
    assert result["baseline_reconciled"] is False

    correlated_execution_add(journal, "account-a", "event-a2", execution_id="exec-a2",
                             instrument="ES 03-27", action="SellShort", quantity=2)
    assert journal.apply_strategy_execution_add("account-a", "event-a2")["net_quantity"] == -2
    correlated_execution_add(journal, "account-b", "event-b1", execution_id="exec-a1")
    assert journal.apply_strategy_execution_add("account-b", "event-b1")["net_quantity"] == 1

    assert journal.strategy_positions("account-a") == [
        {"instrument": "ES 03-27", "net_quantity": -2, "last_event_id": "event-a2",
         "ledger_reconciled": False, "baseline_reconciled": False, "execution_authorized": False},
        {"instrument": "MNQ 03-27", "net_quantity": 1, "last_event_id": "event-a1",
         "ledger_reconciled": False, "baseline_reconciled": False, "execution_authorized": False},
    ]
    with sqlite3.connect(journal.path) as db:
        names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "fills" not in names and "trades" not in names
    journal.close()


@pytest.mark.parametrize(("proposal_changes", "fact_changes"), [
    ({"asset": "ES"}, {}),
    ({"side": "short"}, {}),
    ({"quantity": 2}, {}),
    ({"quantity": 1}, {"execution_quantity": 2}),
    ({"quantity": 1}, {"filled": 2}),
])
def test_proposal_tag_requires_semantic_execution_match_before_position_projection(
        tmp_path, proposal_changes, fact_changes):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    event_id = "mismatched-proposal-event"
    tag = "ICARUS-" + event_id
    proposal_fields = {"sequence": 1, "bar_index": 1, "bar_ts": 1700000000,
                       "source": "PulseStrategy", "asset": "MNQ", "method": "entry",
                       "side": "long", "quantity": 1, "name_tag": tag}
    proposal_fields.update(proposal_changes)
    journal.record_proposal("account-a", "proposal-" + event_id, **proposal_fields)
    fact_fields = {"execution_id": "mismatched-exec", "instrument": "MNQ 03-27",
                   "name_tag": tag, "action": "Buy", "operation": "Add", "quantity": 1,
                   "filled": 1, "execution_quantity": 1}
    fact_fields.update(fact_changes)
    recorded = record_fact(journal, "account-a", event_id, **fact_fields)
    assert recorded["correlation_status"] == "UNMATCHED"
    assert recorded["execution_authorized"] is False
    stored = journal.broker_fact("account-a", event_id)
    assert stored is not None and stored["filled"] == fact_fields["filled"]
    assert journal.apply_strategy_execution_add("account-a", event_id)["status"] == "UNMATCHED"
    assert journal.strategy_positions("account-a") == []
    journal.close()


@pytest.mark.parametrize("quantity", [1, 2])
def test_proposal_add_fills_share_quantity_across_aliases_and_orders(tmp_path, quantity):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    journal.record_proposal("account-a", "p1", **proposal(quantity=quantity))
    aliases = ({"name_tag": "ICARUS-proposal-7"}, {"command_id": "cmd-a"}, {"name_tag": "p1"})
    for index, identity in enumerate(aliases[:quantity + 1]):
        event_id = f"fill-{index}"
        result = record_fact(journal, "account-a", event_id, **identity, quantity=quantity,
                             filled=None, execution_id=event_id, order_id=f"order-{index}")
        applied = journal.apply_strategy_execution_add("account-a", event_id)
        assert applied["execution_authorized"] is False
        if index < quantity:
            assert result["correlation_status"] == "MATCHED_TO_PROPOSAL"
            assert applied["net_quantity"] == index + 1
        else:
            assert result["correlation_status"] == applied["status"] == "UNMATCHED"
            stored = journal.broker_fact("account-a", event_id)
            assert stored is not None and stored["execution_quantity"] == 1
    assert journal.strategy_positions("account-a")[0]["net_quantity"] == quantity
    journal.close()


@pytest.mark.parametrize("link", ["explicit", "route"])
@pytest.mark.parametrize("proposal_first", [True, False])
def test_linked_proposal_and_command_share_fill_budget(tmp_path, link, proposal_first):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    journal.record_proposal("account-a", "p1", **proposal(
        quantity=2, command_id="cmd-a" if link == "explicit" else None, name_tag="strategy-tag"))
    if link == "route":
        intent = route_intent(session="account-a")
        intent.update(intent_id="p1", instrument="MNQ 03-27", order_type="Market",
                      quantity=2, limit_price=0.0)
        journal.record_route_intent("account-a", "cmd-a", intent)
    create_attempted_submit(journal, "account-a", "cmd-a", quantity=2)
    by_proposal, by_command = {"name_tag": "strategy-tag"}, {"command_id": "cmd-a"}
    identities = (by_proposal, by_command) if proposal_first else (by_command, by_proposal)
    for index, identity in enumerate((*identities, identities[0])):
        event_id = f"fill-{index}"
        recorded = record_fact(journal, "account-a", event_id, **identity, quantity=2,
                               filled=None, execution_id=event_id, order_id=f"order-{index}")
        applied = journal.apply_strategy_execution_add("account-a", event_id)
        if index < 2:
            assert applied["net_quantity"] == index + 1
        else:
            assert recorded["correlation_status"] == applied["status"] == "UNMATCHED"
            stored = journal.broker_fact("account-a", event_id)
            assert stored is not None and stored["execution_quantity"] == 1
            assert applied["execution_authorized"] is False
    assert journal.strategy_positions("account-a")[0]["net_quantity"] == 2
    journal.close()


@pytest.mark.parametrize("identity", [{"command_id": "cmd-a"}, {"name_tag": "first"}])
def test_ambiguous_linked_proposals_cannot_project_an_add(tmp_path, identity):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    create_attempted_submit(journal, "account-a", "cmd-a", quantity=1)
    for tag in ("first", "second"):
        journal.record_proposal("account-a", tag, **proposal(quantity=1, name_tag=tag))
    result = record_fact(journal, "account-a", "event", **identity)
    assert result["correlation_status"] == "UNMATCHED"
    assert journal.apply_strategy_execution_add("account-a", "event")["status"] == "UNMATCHED"
    assert journal.strategy_positions("account-a") == []
    journal.close()


@pytest.mark.parametrize("legacy_delta", [1, None])
def test_historical_matched_add_blocks_overfill_on_restart(tmp_path, legacy_delta):
    path = tmp_path / "mffu.sqlite3"
    journal = MffuCommandJournal(path)
    journal.record_proposal("account-a", "p1", **proposal(quantity=1))
    record_fact(journal, "account-a", "pending", name_tag="p1")
    old_fact = fact("old", execution_id="old-exec", name_tag="ICARUS-proposal-7")
    old_fact["event_id"] = "old"
    if legacy_delta is None:
        del old_fact["execution_quantity"]
    # Seed a matched row as written by the prior version. Immutable receipts
    # survive upgrades and cannot let a delayed projection spend the unit twice.
    with sqlite3.connect(path) as db:
        db.execute(
            "INSERT INTO mffu_broker_facts(account_session,event_id,fact_type,fact_json,"
            "correlation_status,projection_status) VALUES (?,?,'EXECUTION',?,'MATCHED_TO_PROPOSAL','PROJECTED')",
            (journal._account_key("account-a"), "old", journal._json(old_fact)),
        )
    journal.close()
    journal = MffuCommandJournal(path)
    assert journal.apply_strategy_execution_add("account-a", "pending")["status"] == "BLOCKED_UNMATCHED_EXECUTION"
    assert journal.strategy_positions("account-a") == []
    assert journal.broker_fact_count("account-a") == 2
    journal.close()


def test_strategy_position_add_is_idempotent_and_execution_id_conflicts_fail_closed(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    correlated_execution_add(journal, "account-a", "event-1", execution_id="exec-1", quantity=2)
    assert journal.apply_strategy_execution_add("account-a", "event-1")["net_quantity"] == 2
    assert journal.apply_strategy_execution_add("account-a", "event-1")["status"] == "DUPLICATE"

    correlated_execution_add(journal, "account-a", "event-2", execution_id="exec-1", quantity=3)
    conflict = journal.apply_strategy_execution_add("account-a", "event-2")
    assert conflict["status"] == "CONFLICT"
    assert journal.strategy_positions("account-a")[0]["net_quantity"] == 2
    journal.close()


def test_strategy_position_add_survives_restart_without_double_applying(tmp_path):
    path = tmp_path / "mffu.sqlite3"
    journal = MffuCommandJournal(path)
    correlated_execution_add(journal, "account-a", "event-1", execution_id="exec-1", quantity=2)
    assert journal.apply_strategy_execution_add("account-a", "event-1")["net_quantity"] == 2
    journal.close()

    journal = MffuCommandJournal(path)
    assert journal.apply_strategy_execution_add("account-a", "event-1")["status"] == "DUPLICATE"
    assert journal.strategy_positions("account-a")[0]["net_quantity"] == 2
    journal.close()


@pytest.mark.parametrize("operation", ["Update", "Correction", "Remove"])
def test_strategy_position_blocks_unverified_execution_operation_without_mutation(tmp_path, operation):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    correlated_execution_add(journal, "account-a", "event-1", execution_id="exec-1", operation=operation)
    blocked = journal.apply_strategy_execution_add("account-a", "event-1")
    assert blocked["status"] == "BLOCKED_UNSUPPORTED_EXECUTION_OPERATION"
    assert blocked["ledger_reconciled"] is False
    assert journal.strategy_positions("account-a") == []
    journal.close()


def test_broker_facts_preserve_command_and_name_tag_correlation_without_reconciliation(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    journal.record_proposal("account-a", "proposal-7", **proposal())
    by_name = record_fact(journal, "account-a", "tagged-event", name_tag="ICARUS-proposal-7", quantity=2)
    by_command = record_fact(
        journal, "account-a", "command-event", fact_type="ORDER_OUTCOME",
        instrument="MNQ 03-27", command_id="cmd-a", order_id="NT-order-1", order_state="Accepted",
        execution_id=None, operation=None, execution_quantity=None,
    )
    assert by_name["correlation_status"] == "MATCHED_TO_PROPOSAL"
    assert by_command["correlation_status"] == "MATCHED_TO_PROPOSAL"
    assert by_name["ledger_reconciled"] is False
    facts = journal.broker_facts("account-a")
    assert facts[0]["fact"]["name_tag"] == "ICARUS-proposal-7"
    assert facts[1]["fact"]["command_id"] == "cmd-a"
    journal.close()


def test_unmatched_outcomes_and_execution_updates_are_retained(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    outcome = journal.record_broker_fact(
        "account-a", "order-outcome-1", fact_type="ORDER_OUTCOME", instrument="MNQ 03-27",
        order_id="reused-order-id", order_state="Rejected", observed_at_utc="2026-12-04T12:00:00Z",
    )
    unmatched = record_fact(
        journal, "account-a", "execution-update-unknown", operation="Update",
        execution_id="missing-exec", order_id="reused-order-id", price=20000.5,
    )
    assert outcome["status"] == "NEW"
    assert outcome["correlation_status"] == "UNMATCHED"
    assert unmatched["status"] == "NEW"
    assert unmatched["correlation_status"] == "UNMATCHED"
    facts = journal.broker_facts("account-a")
    assert len(facts) == 2
    assert facts[0]["fact"]["order_id"] == "reused-order-id"
    assert journal.execution_projection("account-a", "missing-exec")["active"] is None
    journal.close()


def test_order_outcome_persists_action_type_and_all_price_fields_without_execution_quantity(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    result = journal.record_broker_fact(
        "account-a", "limit-outcome", fact_type="ORDER_OUTCOME", instrument="MNQ 03-27",
        order_id="order-7", order_state="Working", action="Buy", order_type="Limit",
        quantity=3, filled=1, price=20001.0, average_fill_price=20000.5,
        limit_price=20001.0, stop_price=19998.0, observed_at_utc="2026-12-04T12:00:00Z",
    )
    assert result["status"] == "NEW"
    stored = journal.broker_facts("account-a")[0]["fact"]
    assert stored["action"] == "Buy"
    assert stored["order_type"] == "Limit"
    assert stored["average_fill_price"] == 20000.5
    assert stored["limit_price"] == 20001.0
    assert stored["stop_price"] == 19998.0
    assert "execution_quantity" not in stored
    journal.close()


def test_execution_quantity_validation_is_operation_specific(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    with pytest.raises(ValueError, match="execution_quantity"):
        record_fact(journal, "account-a", "missing-delta", execution_quantity=None)
    with pytest.raises(ValueError, match="execution_quantity"):
        record_fact(journal, "account-a", "negative-delta", execution_quantity=-1)
    with pytest.raises(ValueError, match="zero execution_quantity"):
        record_fact(journal, "account-a", "zero-add", execution_quantity=0)
    with pytest.raises(ValueError, match="execution fields"):
        journal.record_broker_fact("account-a", "outcome-delta", fact_type="ORDER_OUTCOME",
                                   instrument="MNQ 03-27", execution_quantity=1)
    journal.close()


def test_pre_expansion_fact_replay_conflicts_without_rewriting_and_new_event_is_accepted(tmp_path):
    path = tmp_path / "mffu.sqlite3"
    journal = MffuCommandJournal(path)
    account_key = journal._account_key("account-a")
    legacy = {
        "fact_type": "EXECUTION", "event_id": "legacy-add", "instrument": "MNQ 03-27",
        "order_id": "NT-order-1", "command_id": None, "name_tag": None,
        "execution_id": "NT-exec-1", "operation": "Add", "order_state": "Filled",
        "quantity": 1, "filled": 1, "price": 20000.25,
        "observed_at_utc": "2026-12-04T12:00:00Z",
    }
    legacy_json = journal._json(legacy)
    with journal._lock:
        journal._db.execute(
            "INSERT INTO mffu_broker_facts(account_session,event_id,fact_type,fact_json,correlation_status,projection_status) "
            "VALUES (?,?,?,?,?,?)",
            (account_key, "legacy-add", "EXECUTION", legacy_json, "UNMATCHED", "PROJECTED"),
        )
        journal._db.execute(
            "INSERT INTO mffu_execution_projection(account_session,execution_id,latest_event_id,active,correlation_status,fact_json) "
            "VALUES (?,?,?,?,?,?)",
            (account_key, "NT-exec-1", "legacy-add", 1, "UNMATCHED", legacy_json),
        )

    replay = record_fact(journal, "account-a", "legacy-add")
    assert replay["status"] == "CONFLICT"
    assert replay["projection_status"] == "PROJECTED"
    assert journal.execution_projection("account-a", "NT-exec-1")["latest_event_id"] == "legacy-add"
    with journal._lock:
        stored = journal._db.execute(
            "SELECT fact_json FROM mffu_broker_facts WHERE account_session=? AND event_id=?",
            (account_key, "legacy-add"),
        ).fetchone()[0]
    assert stored == legacy_json

    new_event = record_fact(journal, "account-a", "new-update", operation="Update",
                            observed_at_utc="2026-12-04T12:00:01Z")
    assert new_event["status"] == "NEW"
    assert journal.execution_projection("account-a", "NT-exec-1")["latest_event_id"] == "new-update"
    assert journal.broker_facts("account-a")[-1]["fact"]["execution_quantity"] == 1
    journal.close()


def test_remove_is_retained_and_marks_known_execution_inactive(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    record_fact(journal, "account-a", "add-1")
    removed = record_fact(journal, "account-a", "remove-1", operation="Remove", execution_quantity=0)
    assert removed["status"] == "NEW"
    projection = journal.execution_projection("account-a", "NT-exec-1")
    assert projection["active"] is False
    assert projection["latest_event_id"] == "remove-1"
    assert len(journal.broker_facts("account-a")) == 2
    journal.close()


def test_duplicate_add_fact_is_retained_as_conflict_without_overwriting_projection(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    record_fact(journal, "account-a", "add-1")
    before = journal.execution_projection("account-a", "NT-exec-1")
    duplicate_add = record_fact(journal, "account-a", "add-2", observed_at_utc="2026-12-04T12:00:02Z")
    assert duplicate_add["status"] == "CONFLICT"
    assert duplicate_add["projection_status"] == "CONFLICT"
    assert len(journal.broker_facts("account-a")) == 2
    assert journal.execution_projection("account-a", "NT-exec-1") == before
    assert record_fact(journal, "account-a", "add-2", observed_at_utc="2026-12-04T12:00:02Z")["status"] == "DUPLICATE"
    assert journal.execution_projection("account-a", "NT-exec-1") == before
    journal.close()


def test_add_after_remove_is_retained_as_conflict_without_resurrection(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    record_fact(journal, "account-a", "add-1")
    record_fact(journal, "account-a", "remove-1", operation="Remove", execution_quantity=0)
    before = journal.execution_projection("account-a", "NT-exec-1")
    after_remove_add = record_fact(journal, "account-a", "add-after-remove", operation="Add",
                                   observed_at_utc="2026-12-04T12:00:02Z")
    assert after_remove_add["status"] == "CONFLICT"
    assert after_remove_add["projection_status"] == "CONFLICT"
    after = journal.execution_projection("account-a", "NT-exec-1")
    assert after == before
    assert after["active"] is False
    assert after["latest_event_id"] == "remove-1"
    assert len(journal.broker_facts("account-a")) == 3
    journal.close()


def test_account_session_is_returned_by_api_but_hashed_at_rest(tmp_path):
    path = tmp_path / "mffu.sqlite3"
    journal = MffuCommandJournal(path)
    created = journal.create("private-session-label", "cmd-1", {"action": "submit"})
    transitioned = journal.transition("private-session-label", "cmd-1", "DELIVERED")
    assert created["account_session"] == "private-session-label"
    assert transitioned["account_session"] == "private-session-label"
    assert journal.get("private-session-label", "cmd-1")["account_session"] == "private-session-label"
    journal.close()
    with sqlite3.connect(path) as db:
        stored = db.execute("SELECT DISTINCT account_session FROM mffu_commands").fetchone()[0]
    assert stored != "private-session-label"


def test_capacity_rejects_without_silent_eviction_or_acknowledgement(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3", max_records=1)
    result = record_fact(journal, "account-a", "event-1")
    assert result["status"] == "NEW"
    with pytest.raises(OverflowError, match="no records were evicted"):
        record_fact(journal, "account-a", "event-2", execution_id="NT-exec-2")
    assert [row["event_id"] for row in journal.broker_facts("account-a")] == ["event-1"]
    journal.close()



def route_intent(operation="submit", session="private-route-session") -> dict:
    result: dict = {"intent_id": "source-intent-1", "source": "PulseStrategy", "account_session": session,
              "scope": "Simulation", "instrument": "MNQ 12-26", "operation": operation}
    if operation == "submit":
        result.update(action="Buy", order_type="Limit", quantity=1, limit_price=20000.0, stop_price=0.0)
    elif operation == "change":
        result.update(order_id="NT-order-1", quantity=1, limit_price=20001.0, stop_price=0.0)
    elif operation == "cancel":
        result.update(order_id="NT-order-1")
    return result


@pytest.mark.parametrize("operation", ["submit", "change", "cancel", "flatten"])
def test_all_route_operations_round_trip_after_restart_without_raw_session(tmp_path, operation):
    path = tmp_path / "route.db"
    value = route_intent(operation)
    journal = MffuCommandJournal(path)
    assert journal.record_route_intent(value["account_session"], "cmd-1", value) == "NEW"
    assert journal.record_route_intent(value["account_session"], "cmd-1", value) == "DUPLICATE"
    loaded = journal.route_intent(value["account_session"], "cmd-1")
    assert loaded is not None
    assert loaded == value
    loaded["source"] = "changed copy"
    assert journal.route_intent(value["account_session"], "cmd-1") == value
    assert journal.route_intent("other-session", "cmd-1") is None
    journal.close()
    recovered = MffuCommandJournal(path)
    assert recovered.route_intent(value["account_session"], "cmd-1") == value
    recovered.close()
    with sqlite3.connect(path) as db:
        account_key, encoded = db.execute("SELECT account_session,intent_json FROM mffu_route_intents").fetchone()
    assert account_key != value["account_session"]
    assert "account_session" not in encoded
    assert value["account_session"].encode() not in path.read_bytes()


def test_route_intent_conflict_is_immutable_and_first_writer_is_atomic(tmp_path):
    path = tmp_path / "route.db"
    writers = [MffuCommandJournal(path), MffuCommandJournal(path)]
    values = [route_intent(), {**route_intent(), "limit_price": 20002.0}]
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(w.record_route_intent, "private-route-session", "cmd-1", value)
                   for w, value in zip(writers, values)]
        statuses = [f.result() for f in futures]
    assert sorted(statuses) == ["CONFLICT", "NEW"]
    original = values[statuses.index("NEW")]
    assert writers[0].route_intent("private-route-session", "cmd-1") == original
    for writer in writers:
        writer.close()


@pytest.mark.parametrize("field,value", [("credential_token", "redacted"), ("unexpected", 1),
    ("source", {"nested": "value"}), ("source", ["nested"]), ("scope", "Live"),
    ("account_session", "another-session"), ("limit_price", float("nan")),
    ("limit_price", float("inf")), ("limit_price", None), ("quantity", True),
    ("source", "x" * 17000)])
def test_route_intent_rejects_non_normalized_or_oversized_input_without_write(tmp_path, field, value):
    journal = MffuCommandJournal(tmp_path / "route.db")
    original = route_intent()
    original[field] = value
    with pytest.raises(ValueError):
        journal.record_route_intent("private-route-session", "cmd-1", original)
    assert journal.route_intent("private-route-session", "cmd-1") is None
    journal.close()


def test_route_intents_count_against_capacity_and_failures_roll_back(tmp_path):
    path = tmp_path / "route.db"
    journal = MffuCommandJournal(path, max_records=2)
    value = route_intent()
    assert journal.record_route_intent(value["account_session"], "cmd-1", value) == "NEW"
    with pytest.raises(OverflowError):
        journal.create(value["account_session"], "cmd-1", {"operation": "flatten", "instrument": "MNQ 12-26"})
    with pytest.raises(KeyError):
        journal.get(value["account_session"], "cmd-1")
    assert journal.route_intent(value["account_session"], "cmd-1") == value
    assert journal.record_route_intent(value["account_session"], "cmd-2", value) == "NEW"
    with pytest.raises(OverflowError):
        journal.record_route_intent(value["account_session"], "cmd-3", value)
    assert journal.route_intent(value["account_session"], "cmd-3") is None
    assert journal.record_route_intent(value["account_session"], "cmd-1", value) == "DUPLICATE"
    journal.close()


def test_route_intent_session_key_is_in_legacy_migration_coverage(tmp_path):
    path = tmp_path / "route.db"
    value = route_intent()
    journal = MffuCommandJournal(path)
    journal.record_route_intent(value["account_session"], "cmd-1", value)
    journal.close()
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE mffu_route_intents SET account_session=?", (value["account_session"],))
        db.execute("DELETE FROM mffu_meta WHERE key='account_session_hash_v1'")
    recovered = MffuCommandJournal(path)
    assert recovered.route_intent(value["account_session"], "cmd-1") == value
    recovered.close()


@pytest.mark.parametrize("operation", ["submit", "change"])
@pytest.mark.parametrize("price", [None, True, "20000", [], -1, 10 ** 400])
@pytest.mark.parametrize("field", ["limit_price", "stop_price"])
def test_dispatch_rejects_null_non_numeric_negative_or_huge_prices(tmp_path, operation, price, field):
    journal = MffuCommandJournal(tmp_path / "route.db")
    payload = {k: v for k, v in route_intent(operation).items()
               if k not in {"source", "intent_id", "account_session", "scope"}}
    payload[field] = price
    journal.create("s", "cmd-1", payload)
    assert journal.claim_for_dispatch("s") == []
    assert journal.get("s", "cmd-1")["state"] == "REJECTED"
    assert not any(row["state"] == "ATTEMPTED" for row in journal.transitions("s", "cmd-1"))
    journal.close()


@pytest.mark.parametrize("order_type,limit,stop", [
    ("Market", 0, 0), ("Limit", 20000, 0), ("StopMarket", 0, 20000), ("StopLimit", 20001, 20000),
])
def test_dispatch_submit_requires_exact_order_type_price_roles(tmp_path, order_type, limit, stop):
    journal = MffuCommandJournal(tmp_path / "route.db")
    payload = {"operation": "submit", "instrument": "MNQ 12-26", "action": "Buy", "quantity": 1,
               "order_type": order_type, "limit_price": limit, "stop_price": stop}
    journal.create("s", "valid", payload)
    assert [row["command_id"] for row in journal.claim_for_dispatch("s")] == ["valid"]
    for key in ("limit_price", "stop_price"):
        changed = {**payload, key: 0 if payload[key] > 0 else 20000}
        command_id = "bad-" + key
        journal.create("s", command_id, changed)
        assert journal.claim_for_dispatch("s") == []
        assert journal.get("s", command_id)["state"] == "REJECTED"
    journal.close()


@pytest.mark.parametrize("operation", ["cancel", "flatten"])
@pytest.mark.parametrize("field", ["limit_price", "stop_price"])
def test_cancel_flatten_reject_incompatible_price_fields(tmp_path, operation, field):
    journal = MffuCommandJournal(tmp_path / "route.db")
    payload = {k: v for k, v in route_intent(operation).items()
               if k not in {"source", "intent_id", "account_session", "scope"}}
    payload[field] = None
    journal.create("s", "cmd-1", payload)
    assert journal.claim_for_dispatch("s") == []
    assert journal.get("s", "cmd-1")["state"] == "REJECTED"
    journal.close()


def test_broker_fact_getter_is_canonical_defensive_and_session_scoped(tmp_path):
    journal = MffuCommandJournal(tmp_path / "route.db")
    assert record_fact(journal, "s", "event-1", price=20000)["status"] == "NEW"
    assert record_fact(journal, "s", "event-1", price=20000.0)["status"] == "DUPLICATE"
    stored = journal.broker_fact("s", "event-1")
    assert stored is not None
    assert stored == journal.broker_facts("s")[0]["fact"]
    assert stored["price"] == 20000.0
    assert "account_session" not in stored
    stored["price"] = -1
    refreshed = journal.broker_fact("s", "event-1")
    assert refreshed is not None
    assert refreshed["price"] == 20000.0
    assert journal.broker_fact("other", "event-1") is None
    assert journal.broker_fact("s", "missing") is None
    journal.close()


@pytest.mark.parametrize("operation", ["submit", "change", "cancel", "flatten"])
def test_valid_wire_dispatch_for_each_supported_operation(tmp_path, operation):
    journal = MffuCommandJournal(tmp_path / "route.db")
    payload = {k: v for k, v in route_intent(operation).items()
               if k not in {"source", "intent_id", "account_session", "scope"}}
    journal.create("s", "cmd-1", payload)
    assert [row["command_id"] for row in journal.claim_for_dispatch("s")] == ["cmd-1"]
    assert journal.get("s", "cmd-1")["state"] == "ATTEMPTED"
    journal.close()


@pytest.mark.parametrize("operation", ["submit", "change"])
@pytest.mark.parametrize("price", [float("nan"), float("inf"), -float("inf")])
def test_wire_rejects_nonfinite_prices_before_durable_claim(operation, price):
    payload = {k: v for k, v in route_intent(operation).items()
               if k not in {"source", "intent_id", "account_session", "scope"}}
    payload["limit_price"] = price
    with pytest.raises(ValueError):
        MffuCommandJournal._validate_dispatch_payload("cmd-1", payload)



def operation_observation(operation="cancel"):
    return {
        "command_id": "cmd-1", "operation": operation, "instrument": "MNQ 12-26",
        "dispatch_event_id": "dispatch-1", "observed_at_utc": "2026-12-11T16:00:02Z",
        "target_order_ids": ["NT-order-1", "NT-order-2"] if operation == "flatten" else ["NT-order-1"],
        "target_order_state": "Working" if operation == "change" else "Cancelled",
        "quantity": 1 if operation == "change" else None,
        "limit_price": 20001.0 if operation == "change" else None,
        "stop_price": 0.0 if operation == "change" else None,
        "open_order_count": 0 if operation == "flatten" else None,
        "position_count": 0 if operation == "flatten" else None,
    }


@pytest.mark.parametrize("operation", ["cancel", "change"])
def test_separate_operation_evidence_survives_restart_without_resolving_command(tmp_path, operation):
    path = tmp_path / "target.db"
    session = "private-dispatch-session"
    journal = MffuCommandJournal(path)
    attempted_command(journal, operation)
    observation = operation_observation(operation)
    with pytest.raises(ValueError):
        journal.record_operation_observation(session, "post-1", observation)
    journal.record_dispatch_result(session, "dispatch-1",
                                   dispatch_receipt(operation=operation, targets=observation["target_order_ids"]))
    assert journal.operation_observations(session) == []
    assert journal.record_operation_observation(session, "post-1", observation) == "NEW"
    journal.close()
    journal = MffuCommandJournal(path)
    assert journal.operation_observations(session) == [dict(observation, event_id="post-1")]
    assert journal.operation_observations("other") == []
    assert journal.record_operation_observation(session, "post-1", observation) == "DUPLICATE"
    assert journal.record_operation_observation(session, "post-2", observation) == "CONFLICT"
    changed = dict(observation, observed_at_utc="2026-12-11T16:00:03Z")
    assert journal.record_operation_observation(session, "post-1", changed) == "CONFLICT"
    assert journal.get(session, "cmd-1")["state"] == "ATTEMPTED"
    assert journal.claim_for_dispatch(session) == []
    assert journal.broker_facts(session) == []
    journal.close()


def test_flatten_operation_observation_requires_contemporaneous_inventory_baseline(tmp_path):
    journal = MffuCommandJournal(tmp_path / "target.db")
    session = "private-dispatch-session"
    attempted_command(journal, "flatten")
    observation = operation_observation("flatten")
    journal.record_dispatch_result(session, "dispatch-1",
                                   dispatch_receipt(operation="flatten", targets=observation["target_order_ids"]))
    with pytest.raises(ValueError, match="contemporaneous broker inventory baseline"):
        journal.record_operation_observation(session, "post-1", observation)
    assert journal.operation_observations(session) == []
    assert journal.get(session, "cmd-1")["state"] == "ATTEMPTED"
    journal.close()


@pytest.mark.parametrize("operation,changes", [
    ("cancel", {"command_id": "other"}), ("cancel", {"operation": "flatten"}),
    ("cancel", {"instrument": "ES 12-26"}), ("cancel", {"target_order_ids": ["other"]}),
    ("cancel", {"dispatch_event_id": "other"}), ("cancel", {"target_order_state": "CancelPending"}),
    ("cancel", {"observed_at_utc": "2026-12-11T16:00:01Z"}),
    ("cancel", {"observed_at_utc": "2026-12-11T16:00:00.9999999Z"}),
    ("cancel", {"quantity": 1}), ("cancel", {"api_key": "do not persist"}),
    ("change", {"quantity": True}), ("change", {"quantity": 2}),
    ("change", {"limit_price": 20000.0}), ("change", {"stop_price": False}),
    ("change", {"target_order_state": "ChangeSubmitted"}),
    ("flatten", {"target_order_ids": ["NT-order-1"]}),
    ("flatten", {"target_order_ids": ["NT-order-2", "NT-order-1"]}),
    ("flatten", {"position_count": False}), ("flatten", {"open_order_count": 1}),
    ("flatten", {"target_order_state": "Filled"}),
])
def test_operation_observation_rejects_mismatched_attempt_and_partial_state(tmp_path, operation, changes):
    journal = MffuCommandJournal(tmp_path / "target.db")
    session = "private-dispatch-session"
    attempted_command(journal, operation)
    observation = operation_observation(operation)
    journal.record_dispatch_result(session, "dispatch-1",
                                   dispatch_receipt(operation=operation, targets=observation["target_order_ids"]))
    with pytest.raises(ValueError):
        journal.record_operation_observation(session, "post-1", {**observation, **changes})
    assert journal.operation_observations(session) == []
    assert journal.get(session, "cmd-1")["state"] == "ATTEMPTED"
    journal.close()


@pytest.mark.parametrize("status", ["OUTCOME_UNKNOWN", "REJECTED_BEFORE_CALL"])
def test_uncertain_or_rejected_dispatch_cannot_acquire_operation_evidence(tmp_path, status):
    journal = MffuCommandJournal(tmp_path / "target.db")
    session = "private-dispatch-session"
    attempted_command(journal, "cancel")
    journal.record_dispatch_result(session, "dispatch-1",
                                   dispatch_receipt(operation="cancel", targets=["NT-order-1"], status=status))
    with pytest.raises(ValueError):
        journal.record_operation_observation(session, "post-1", operation_observation())
    assert journal.operation_observations(session) == []
    journal.close()


def dispatch_receipt(command_id="cmd-1", operation="submit", status="CALL_RETURNED", targets=None):
    return {"command_id": command_id, "operation": operation, "instrument": "MNQ 12-26",
            "target_order_ids": ([] if targets is None else targets), "dispatch_status": status,
            "dispatch_started_at_utc": None if status == "REJECTED_BEFORE_CALL" else "2026-12-11T16:00:00Z",
            "observed_at_utc": "2026-12-11T16:00:01Z"}


def attempted_command(journal, operation="submit", command_id="cmd-1", session="private-dispatch-session"):
    payload = {k: v for k, v in route_intent(operation).items()
               if k not in {"source", "intent_id", "account_session", "scope"}}
    journal.create(session, command_id, payload)
    assert [row["command_id"] for row in journal.claim_for_dispatch(session, command_ids=[command_id])] == [command_id]


@pytest.mark.parametrize("operation,targets", [("submit", ["new-order"]), ("cancel", ["NT-order-1"]),
                                               ("change", ["NT-order-1"]), ("flatten", ["order-1", "order-2"])])
def test_dispatch_result_is_durable_exact_private_and_never_proves_observed(tmp_path, operation, targets):
    path = tmp_path / "results.db"
    journal = MffuCommandJournal(path)
    attempted_command(journal, operation)
    value = dispatch_receipt(operation=operation, targets=targets)
    assert journal.record_dispatch_result("private-dispatch-session", "event-1", value)["status"] == "NEW"
    assert journal.get("private-dispatch-session", "cmd-1")["state"] == "ATTEMPTED"
    assert journal.dispatch_result("private-dispatch-session", "cmd-1") == value
    assert journal.dispatch_result("other", "cmd-1") is None
    assert journal.dispatch_results("other") == []
    changed_copy = journal.dispatch_result("private-dispatch-session", "cmd-1")
    assert changed_copy is not None
    changed_copy["target_order_ids"].append("untrusted mutation")
    assert journal.dispatch_result("private-dispatch-session", "cmd-1") == value
    journal.close()
    recovered = MffuCommandJournal(path)
    assert recovered.dispatch_results("private-dispatch-session") == [value]
    assert recovered.record_dispatch_result("private-dispatch-session", "event-1", value)["status"] == "DUPLICATE"
    recovered.close()
    assert b"private-dispatch-session" not in path.read_bytes()
    with sqlite3.connect(path) as db:
        session, encoded = db.execute("SELECT account_session,result_json FROM mffu_dispatch_results").fetchone()
    assert session != "private-dispatch-session"
    assert "account_session" not in encoded


@pytest.mark.parametrize("status,expected", [("CALL_RETURNED", "ATTEMPTED"),
    ("OUTCOME_UNKNOWN", "OUTCOME_UNKNOWN"), ("REJECTED_BEFORE_CALL", "REJECTED")])
def test_dispatch_result_only_applies_permitted_transition_and_duplicate_survives(tmp_path, status, expected):
    journal = MffuCommandJournal(tmp_path / "results.db")
    attempted_command(journal)
    value = dispatch_receipt(status=status)
    first = journal.record_dispatch_result("private-dispatch-session", "event-1", value)
    assert first["command_state"] == expected
    before = journal.transitions("private-dispatch-session", "cmd-1")
    assert journal.record_dispatch_result("private-dispatch-session", "event-1", value)["status"] == "DUPLICATE"
    assert journal.transitions("private-dispatch-session", "cmd-1") == before
    assert journal.get("private-dispatch-session", "cmd-1")["state"] == expected
    if expected != "REJECTED":
        journal.transition("private-dispatch-session", "cmd-1", "OBSERVED")
        assert journal.record_dispatch_result("private-dispatch-session", "event-1", value)["status"] == "DUPLICATE"
        assert journal.get("private-dispatch-session", "cmd-1")["state"] == "OBSERVED"
    journal.close()


@pytest.mark.parametrize("status", ["CALL_RETURNED", "OUTCOME_UNKNOWN", "REJECTED_BEFORE_CALL"])
def test_late_dispatch_result_does_not_regress_observed_command(tmp_path, status):
    journal = MffuCommandJournal(tmp_path / "results.db")
    attempted_command(journal)
    journal.transition("private-dispatch-session", "cmd-1", "OBSERVED")
    before = journal.transitions("private-dispatch-session", "cmd-1")
    assert journal.record_dispatch_result("private-dispatch-session", "event-1", dispatch_receipt(status=status))["status"] == "NEW"
    assert journal.get("private-dispatch-session", "cmd-1")["state"] == "OBSERVED"
    assert journal.transitions("private-dispatch-session", "cmd-1") == before
    journal.close()


def test_dispatch_receipt_event_and_command_binding_are_immutable(tmp_path):
    journal = MffuCommandJournal(tmp_path / "results.db")
    attempted_command(journal)
    attempted_command(journal, command_id="cmd-2")
    value = dispatch_receipt()
    assert journal.record_dispatch_result("private-dispatch-session", "event-1", value)["status"] == "NEW"
    assert journal.record_dispatch_result("private-dispatch-session", "different-event", value)["status"] == "CONFLICT"
    assert journal.record_dispatch_result("private-dispatch-session", "event-1", dispatch_receipt("cmd-2"))["status"] == "CONFLICT"
    changed = {**value, "observed_at_utc": "2026-12-11T16:00:02Z"}
    assert journal.record_dispatch_result("private-dispatch-session", "event-1", changed)["status"] == "CONFLICT"
    assert journal.dispatch_result("private-dispatch-session", "cmd-1") == value
    assert journal.dispatch_result("private-dispatch-session", "cmd-2") is None
    journal.close()


def test_dispatch_receipt_rejects_wrong_session_missing_command_and_unattempted(tmp_path):
    journal = MffuCommandJournal(tmp_path / "results.db")
    payload = {"operation": "flatten", "instrument": "MNQ 12-26"}
    journal.create("s", "cmd-1", payload)
    value = dispatch_receipt(operation="flatten")
    with pytest.raises(KeyError):
        journal.record_dispatch_result("other", "event-1", value)
    with pytest.raises(KeyError):
        journal.record_dispatch_result("s", "event-1", {**value, "command_id": "unknown"})
    with pytest.raises(ValueError, match="attempted"):
        journal.record_dispatch_result("s", "event-1", value)
    journal.transition("s", "cmd-1", "REJECTED")
    with pytest.raises(ValueError, match="attempted"):
        journal.record_dispatch_result("s", "event-1", value)
    assert journal.dispatch_results("s") == []
    journal.close()


@pytest.mark.parametrize("field,value", [
    ("operation", "cancel"), ("instrument", "NQ 12-26"), ("target_order_ids", ["one", "two"]),
    ("target_order_ids", ["b", "a"]), ("target_order_ids", ["same", "same"]),
    ("target_order_ids", [None]), ("target_order_ids", [" padded "]),
    ("target_order_ids", ["x" * 129]), ("target_order_ids", [str(n) for n in range(129)]),
    ("target_order_ids", "not-a-list"), ("dispatch_status", "OBSERVED"),
    ("dispatch_started_at_utc", None), ("dispatch_started_at_utc", "2026-12-11T16:00:02Z"),
    ("observed_at_utc", "2026-12-11T16:00:01+00:00"), ("observed_at_utc", "not-a-dateZ"),
    ("credential_token", "redacted"),
])
def test_dispatch_result_schema_target_and_time_mismatch_rejected_without_write(tmp_path, field, value):
    journal = MffuCommandJournal(tmp_path / "results.db")
    attempted_command(journal)
    receipt = dispatch_receipt()
    receipt[field] = value
    with pytest.raises(ValueError):
        journal.record_dispatch_result("private-dispatch-session", "event-1", receipt)
    assert journal.dispatch_results("private-dispatch-session") == []
    assert journal.get("private-dispatch-session", "cmd-1")["state"] == "ATTEMPTED"
    journal.close()


@pytest.mark.parametrize("operation", ["cancel", "change"])
@pytest.mark.parametrize("targets", [[], ["different"], ["NT-order-1", "other"]])
def test_dispatch_receipt_requires_exact_cancel_change_target(tmp_path, operation, targets):
    journal = MffuCommandJournal(tmp_path / "results.db")
    attempted_command(journal, operation)
    with pytest.raises(ValueError, match="target"):
        journal.record_dispatch_result("private-dispatch-session", "event-1", dispatch_receipt(operation=operation, targets=targets))
    assert journal.dispatch_results("private-dispatch-session") == []
    journal.close()


def test_rejected_before_call_requires_null_start_time(tmp_path):
    journal = MffuCommandJournal(tmp_path / "results.db")
    attempted_command(journal)
    value = dispatch_receipt(status="REJECTED_BEFORE_CALL")
    value["dispatch_started_at_utc"] = "2026-12-11T16:00:00Z"
    with pytest.raises(ValueError):
        journal.record_dispatch_result("private-dispatch-session", "event-1", value)
    assert journal.get("private-dispatch-session", "cmd-1")["state"] == "ATTEMPTED"
    journal.close()


@pytest.mark.parametrize("status", ["OUTCOME_UNKNOWN", "REJECTED_BEFORE_CALL"])
def test_dispatch_receipt_capacity_rolls_back_insert_and_state_atomically(tmp_path, status):
    journal = MffuCommandJournal(tmp_path / "results.db", max_records=6)
    attempted_command(journal)
    before = journal.transitions("private-dispatch-session", "cmd-1")
    with pytest.raises(OverflowError):
        journal.record_dispatch_result("private-dispatch-session", "event-1", dispatch_receipt(status=status))
    assert journal.dispatch_results("private-dispatch-session") == []
    assert journal.get("private-dispatch-session", "cmd-1")["state"] == "ATTEMPTED"
    assert journal.transitions("private-dispatch-session", "cmd-1") == before
    assert journal.record_dispatch_result("private-dispatch-session", "event-1", dispatch_receipt())["status"] == "NEW"
    with pytest.raises(OverflowError):
        journal.record_observation("private-dispatch-session", "extra", "extra", {})
    journal.close()


def test_dispatch_receipt_racing_first_writer_cannot_replace_result(tmp_path):
    path = tmp_path / "results.db"
    writers = [MffuCommandJournal(path), MffuCommandJournal(path)]
    attempted_command(writers[0])
    values = [dispatch_receipt(), dispatch_receipt(status="OUTCOME_UNKNOWN")]
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(w.record_dispatch_result, "private-dispatch-session", "event-1", value)
                   for w, value in zip(writers, values)]
        statuses = [f.result()["status"] for f in futures]
    assert sorted(statuses) == ["CONFLICT", "NEW"]
    assert writers[0].dispatch_result("private-dispatch-session", "cmd-1") == values[statuses.index("NEW")]
    for writer in writers:
        writer.close()


def test_dispatch_result_list_is_latest_bounded_chronological_and_migrates_session(tmp_path):
    path = tmp_path / "results.db"
    journal = MffuCommandJournal(path)
    for n in range(3):
        attempted_command(journal, command_id=f"cmd-{n}")
        journal.record_dispatch_result("private-dispatch-session", f"event-{n}", dispatch_receipt(f"cmd-{n}"))
    assert [row["command_id"] for row in journal.dispatch_results("private-dispatch-session", limit=2)] == ["cmd-1", "cmd-2"]
    invalid_limits: list[Any] = [0, -1, 129, True, 1.0]
    for invalid in invalid_limits:
        with pytest.raises(ValueError):
            journal.dispatch_results("private-dispatch-session", limit=invalid)
    journal.close()
    with closing(sqlite3.connect(path)) as db, db:
        for table in ("mffu_commands", "mffu_command_transitions", "mffu_dispatch_results"):
            db.execute(f"UPDATE {table} SET account_session=?", ("private-dispatch-session",))
        db.execute("DELETE FROM mffu_meta WHERE key='account_session_hash_v1'")
    recovered = MffuCommandJournal(path)
    assert len(recovered.dispatch_results("private-dispatch-session")) == 3
    recovered.close()



def test_dispatch_receipt_preserves_dotnet_submicrosecond_time_order(tmp_path):
    journal = MffuCommandJournal(tmp_path / "results.db")
    attempted_command(journal)
    value = dispatch_receipt()
    value["dispatch_started_at_utc"] = "2026-12-11T16:00:00.1234568Z"
    value["observed_at_utc"] = "2026-12-11T16:00:00.1234567Z"
    with pytest.raises(ValueError):
        journal.record_dispatch_result("private-dispatch-session", "event-1", value)
    value["observed_at_utc"] = "2026-12-11T16:00:00.1234568Z"
    assert journal.record_dispatch_result("private-dispatch-session", "event-1", value)["status"] == "NEW"
    journal.close()


@pytest.mark.parametrize("operation", ["cancel", "change"])
def test_missing_target_precall_rejection_is_durable_negative_receipt(tmp_path, operation):
    journal = MffuCommandJournal(tmp_path / "results.db")
    attempted_command(journal, operation)
    value = dispatch_receipt(operation=operation, status="REJECTED_BEFORE_CALL", targets=[])
    result = journal.record_dispatch_result("private-dispatch-session", "event-negative", value)
    assert result["status"] == "NEW"
    assert result["command_state"] == "REJECTED"
    assert journal.dispatch_result("private-dispatch-session", "cmd-1") == value
    journal.close()


@pytest.mark.parametrize("field,value", [("instrument", "NQ 12-26"), ("action", "Sell"),
    ("order_type", "Market"), ("quantity", 2), ("action", None), ("order_type", None),
    ("quantity", None), ("order_id", None), ("name_tag", "ICARUS-CMD-another")])
def test_tagged_wrong_or_incomplete_callback_never_observes_command(tmp_path, field, value):
    journal = MffuCommandJournal(tmp_path / "results.db")
    attempted_command(journal)
    fields = {"fact_type": "ORDER_OUTCOME", "instrument": "MNQ 12-26", "order_id": "NT-order-1",
              "command_id": "cmd-1", "name_tag": "ICARUS-CMD-cmd-1", "order_state": "Accepted",
              "action": "Buy", "order_type": "Limit", "quantity": 1}
    fields[field] = value
    result = journal.record_broker_fact("private-dispatch-session", "bad-callback", **fields)
    assert result["correlation_status"] == "UNMATCHED"
    assert result["ledger_reconciled"] is False
    assert journal.get("private-dispatch-session", "cmd-1")["state"] == "ATTEMPTED"
    assert len(journal.broker_facts("private-dispatch-session")) == 1
    journal.close()


@pytest.mark.parametrize("binding", ["dispatch", "original-order-pin"])
def test_submit_callback_wrong_broker_target_does_not_observe_command(tmp_path, binding):
    journal = MffuCommandJournal(tmp_path / "results.db")
    attempted_command(journal)
    if binding == "dispatch":
        journal.record_dispatch_result("private-dispatch-session", "dispatch-1", dispatch_receipt(targets=["exact-order"]))
    else:
        journal.record_observation("private-dispatch-session", "simulation_command_order", "cmd-1",
                                   {"order_id": "exact-order", "instrument": "MNQ 12-26"})
    result = journal.record_broker_fact("private-dispatch-session", "wrong-order", fact_type="ORDER_OUTCOME",
        instrument="MNQ 12-26", order_id="wrong-order", command_id="cmd-1", order_state="Accepted",
        action="Buy", order_type="Limit", quantity=1)
    assert result["correlation_status"] == "UNMATCHED"
    assert journal.get("private-dispatch-session", "cmd-1")["state"] == "ATTEMPTED"
    journal.close()


@pytest.mark.parametrize("operation", ["cancel", "change", "flatten"])
def test_order_callback_cannot_acknowledge_non_submit_operation_command(tmp_path, operation):
    journal = MffuCommandJournal(tmp_path / "results.db")
    attempted_command(journal, operation)
    result = journal.record_broker_fact("private-dispatch-session", "operation-callback", fact_type="ORDER_OUTCOME",
        instrument="MNQ 12-26", order_id="NT-order-1", command_id="cmd-1", order_state="Cancelled",
        action="Buy", order_type="Limit", quantity=1)
    assert result["correlation_status"] == "UNMATCHED"
    assert journal.get("private-dispatch-session", "cmd-1")["state"] == "ATTEMPTED"
    journal.close()


def test_unmapped_legacy_session_rows_are_quarantined_without_rekeying(tmp_path):
    path = tmp_path / "legacy-profile-history.db"
    legacy_session = '["old-random-connection-id","Sim101"]'
    journal = MffuCommandJournal(path)
    legacy_key = journal._account_key(legacy_session)
    journal.record_proposal(
        legacy_session, "old-proposal", sequence=1, bar_index=1, bar_ts=None,
        source="LegacyStrategy", asset="MNQ", method="entry", side="long", quantity=1,
    )
    assert journal.profile_history_integrity()["status"] == "UNATTRIBUTED_LEGACY_HISTORY"
    journal.close()

    # Model a pre-v2 journal that had no stable-profile attribution marker.
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DELETE FROM mffu_meta WHERE key='mffu_profile_v2_history_quarantine_v1'")
        assert db.execute("SELECT account_session FROM mffu_proposals").fetchone()[0] == legacy_key

    recovered = MffuCommandJournal(path)
    state = recovered.profile_history_integrity()
    assert state["status"] == "UNATTRIBUTED_LEGACY_HISTORY"
    assert state["legacy_session_history_unattributed"] is True
    assert state["history_complete"] is False
    assert state["baseline_reconciled"] is False
    assert state["execution_authorized"] is False
    assert recovered.proposals(legacy_session)[0]["proposal_id"] == "old-proposal"
    assert recovered.proposals("mffu-profile-v2:" + "a" * 64) == []

    with sqlite3.connect(path) as db:
        assert db.execute("SELECT account_session FROM mffu_proposals").fetchone()[0] == legacy_key
        assert db.execute(
            "SELECT value FROM mffu_meta WHERE key='mffu_profile_v2_history_quarantine_v1'"
        ).fetchone()[0] == "UNATTRIBUTED_LEGACY_HISTORY"
    recovered.close()


def test_stable_profile_session_writes_keep_clean_history_attribution(tmp_path):
    journal = MffuCommandJournal(tmp_path / "clean-profile-history.db")
    profile_session = "mffu-profile-v2:" + "a" * 64

    assert journal.record_observation(profile_session, "account_event", "event-1", {"kind": "heartbeat"}) == "NEW"
    state = journal.profile_history_integrity()

    assert state["status"] == "NO_PREEXISTING_SESSION_HISTORY_AT_PROFILE_V2_CUTOVER"
    assert state["legacy_session_history_unattributed"] is False
    assert state["history_complete"] is False
    assert state["baseline_reconciled"] is False
    assert state["execution_authorized"] is False
    journal.close()


def test_prepare_parent_is_private_repeatable_and_creates_no_database(tmp_path):
    parent = tmp_path / "audit"
    for _ in range(2):
        MffuCommandJournal.prepare_parent(parent)
        assert list(parent.iterdir()) == []
        if os.name == "nt":
            ConnectionManager._windows_key_acl(parent)
        else:
            assert stat.S_IMODE(parent.stat().st_mode) == 0o700


@pytest.mark.skipif(os.name != "posix", reason="POSIX directory permissions")
def test_prepare_parent_rejects_exposed_directory_without_chmod(tmp_path):
    parent = tmp_path / "audit"
    parent.mkdir()
    parent.chmod(0o755)
    with pytest.raises(ValueError, match="not private"):
        MffuCommandJournal.prepare_parent(parent)
    assert stat.S_IMODE(parent.stat().st_mode) == 0o755
    assert list(parent.iterdir()) == []


def test_private_command_storage_before_schema_and_after_restart(tmp_path, monkeypatch):
    base = tmp_path / "base"
    base.mkdir()
    path = base / "audit" / "mffu_bridge.sqlite3"
    if os.name == "posix":
        base.chmod(0o755)

    initialize = MffuCommandJournal._initialize_schema
    checks = []

    def assert_private_before_schema(self):
        files = [path, Path(str(path) + "-wal"), Path(str(path) + "-shm")]
        assert all(item.is_file() for item in files)
        if os.name == "nt":
            ConnectionManager._windows_key_acl(path.parent)
            for item in files:
                ConnectionManager._windows_key_acl(item)
        else:
            assert stat.S_IMODE(base.stat().st_mode) == 0o755
            assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
            assert all(stat.S_IMODE(item.stat().st_mode) == 0o600 for item in files)
        checks.append(True)
        initialize(self)

    monkeypatch.setattr(MffuCommandJournal, "_initialize_schema", assert_private_before_schema)
    previous = os.umask(0o022) if os.name == "posix" else None
    try:
        with closing(MffuCommandJournal(path)) as journal:
            journal.create("scope", "cmd-1", {"action": "submit"})
        with closing(MffuCommandJournal(path)) as recovered:
            assert recovered.get("scope", "cmd-1")["state"] == "CREATED"
    finally:
        if previous is not None:
            os.umask(previous)
    assert checks == [True, True]


@pytest.mark.parametrize("suffix", ["parent", "", "-wal", "-shm", "-journal"])
def test_command_journal_rejects_exposed_storage_before_sqlite(tmp_path, monkeypatch, suffix):
    path = tmp_path / "audit" / "mffu_bridge.sqlite3"
    MffuCommandJournal(path).close()
    target = path.parent if suffix == "parent" else Path(str(path) + suffix)
    if not target.exists():
        target.write_bytes(b"retain sidecar")
    if os.name == "nt":
        import subprocess
        subprocess.run(["icacls.exe", str(target), "/grant", "*S-1-1-0:(R)"], check=True, capture_output=True)
    else:
        target.chmod(0o755 if suffix == "parent" else 0o644)
    before = {p: p.read_bytes() for p in path.parent.iterdir()}
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **kw: pytest.fail("unsafe SQLite open"))
    with pytest.raises(ValueError):
        MffuCommandJournal(path)
    assert {p: p.read_bytes() for p in path.parent.iterdir()} == before
    if os.name == "posix":
        assert stat.S_IMODE(target.stat().st_mode) == (0o755 if suffix == "parent" else 0o644)


@pytest.mark.parametrize("suffix", ["-wal", "-shm", "-journal"])
def test_command_journal_does_not_recreate_database_over_orphan_sidecars(tmp_path, suffix):
    path = tmp_path / "mffu_bridge.sqlite3"
    sidecar = Path(str(path) + suffix)
    sidecar.write_bytes(b"unreconciled history")
    with pytest.raises(ValueError, match="orphaned sidecars"):
        MffuCommandJournal(path)
    assert not path.exists()
    assert sidecar.read_bytes() == b"unreconciled history"


@pytest.mark.parametrize("suffix", ["", "-wal", "-shm", "-journal"])
def test_command_journal_rejects_dangling_database_and_sidecars(tmp_path, suffix):
    path = tmp_path / "mffu_bridge.sqlite3"
    if suffix:
        MffuCommandJournal(path).close()
    link = Path(str(path) + suffix)
    target = tmp_path / "missing"
    try:
        link.symlink_to(target)
    except OSError as exc:
        pytest.skip(f"file symlink creation is unavailable: {type(exc).__name__}")
    with pytest.raises(ValueError):
        MffuCommandJournal(path)
    assert link.is_symlink()
    assert not target.exists()


def test_command_journal_rejects_redirected_ancestor_before_mkdir(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    alias = tmp_path / "alias"
    try:
        alias.symlink_to(outside, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"directory symlink creation is unavailable: {type(exc).__name__}")
    with pytest.raises(ValueError):
        MffuCommandJournal(alias / "audit" / "mffu_bridge.sqlite3")
    assert list(outside.iterdir()) == []
