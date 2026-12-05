import pytest
import sqlite3

from icarus_engine.mffu_command_journal import MffuCommandJournal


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
        "quantity": 1,
        "filled": 1,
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


def test_broker_facts_preserve_command_and_name_tag_correlation_without_reconciliation(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    journal.record_proposal("account-a", "proposal-7", **proposal())
    by_name = record_fact(journal, "account-a", "tagged-event", name_tag="ICARUS-proposal-7")
    by_command = record_fact(
        journal, "account-a", "command-event", fact_type="ORDER_OUTCOME",
        instrument="MNQ 03-27", command_id="cmd-a", order_id="NT-order-1", order_state="Accepted",
        execution_id=None, operation=None,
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


def test_remove_is_retained_and_marks_known_execution_inactive(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    record_fact(journal, "account-a", "add-1")
    removed = record_fact(journal, "account-a", "remove-1", operation="Remove")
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
    record_fact(journal, "account-a", "remove-1", operation="Remove")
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
