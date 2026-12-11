import pytest
import sqlite3
from concurrent.futures import ThreadPoolExecutor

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


def test_transitions_are_monotonic_and_scoped_to_account_session(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    journal.create("session-a", "cmd-1", {"action": "change"})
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
    journal.create("session-a", "cmd-1", {"action": "flatten"})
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
    journal.create("session-a", "cmd-1", {"action": "cancel"})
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


def test_broker_facts_preserve_command_and_name_tag_correlation_without_reconciliation(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    journal.record_proposal("account-a", "proposal-7", **proposal())
    by_name = record_fact(journal, "account-a", "tagged-event", name_tag="ICARUS-proposal-7")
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
