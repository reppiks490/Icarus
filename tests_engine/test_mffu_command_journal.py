import pytest
import sqlite3

from icarus_engine.mffu_command_journal import MffuCommandJournal


def test_command_receipts_are_idempotent_and_payload_immutable(tmp_path):
    journal = MffuCommandJournal(tmp_path / "mffu.sqlite3")
    first = journal.create("session-a", "cmd-1", {"action": "submit", "quantity": 1})
    duplicate = journal.create("session-a", "cmd-1", {"quantity": 1, "action": "submit"})
    assert first == duplicate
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
