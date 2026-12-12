from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

from icarus_engine.mffu_command_journal import MffuCommandJournal
from icarus_engine.mffu_ninjatrader_bridge import MffuBridge
from icarus_engine.mffu_readback_journal import ReadbackJournal
from icarus_engine.mffu_readback_store_audit import audit_readback_copies
from tests_engine.test_mffu_ninjatrader_bridge import account_event, config, snapshot


class CopiedStores:
    account = "Private Synthetic Account"
    connection = "fixture connection"

    def __init__(self, directory):
        self.root = directory
        self.raw = ReadbackJournal(directory)
        self.normalized = directory / "normalized.sqlite3"
        self.manifest = directory / "pair.json"
        self.raw.record("other scope", {"event_id": "ignored", "kind": "ORDER_UPDATE"}, 1)
        MffuCommandJournal(self.normalized).close()

    @staticmethod
    def digest(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def write(self, event_id, *, account=None, receipt=True, observation=True, fact=True,
              kind="ORDER_UPDATE", fact_type=None, change_observation=False):
        account = account or self.account
        session = MffuBridge._account_session({"connection_id": self.connection, "account_name": account})
        event = {"event_id": event_id, "kind": kind}
        if receipt:
            self.raw.record(account, event, 2)
        journal = MffuCommandJournal(self.normalized)
        try:
            if observation:
                payload = {**event, "variant": True} if change_observation else event
                journal.record_observation(session, "account_event", event_id, payload)
            if fact:
                classification = fact_type or {"ORDER_UPDATE": "ORDER_OUTCOME", "EXECUTION_UPDATE": "EXECUTION"}[kind]
                journal.record_broker_fact(
                    session, event_id, fact_type=classification, instrument="MNQ", order_id="order-1",
                    execution_id=f"execution-{event_id}" if classification == "EXECUTION" else None,
                    operation="Add" if classification == "EXECUTION" else None,
                    execution_quantity=1 if classification == "EXECUTION" else None,
                )
        finally:
            journal.close()

    def bind(self, **changes):
        descriptor = {
            "schema_version": "icarus-mffu-readback-copy-pair-v1",
            "capture": "QUIESCENT_PAIRED_COPIES",
            "single_connection_cohort": True,
            "account_name": self.account,
            "connection_id": self.connection,
            "raw": {"file": self.raw.path.name, "sha256": self.digest(self.raw.path)},
            "normalized": {"file": self.normalized.name, "sha256": self.digest(self.normalized)},
        }
        descriptor.update(changes)
        self.manifest.write_text(json.dumps(descriptor), encoding="utf-8")
        return self.manifest


def _paired_copies(directory, *, change_profile=False):
    pair = CopiedStores(directory)
    pair.account = config()["account_name"]
    bridge = MffuBridge(
        clock=lambda: 1000.0, readback_root=directory, journal_path=pair.normalized,
        profile_binding_key_provider=lambda: b"k" * 32,
    )
    try:
        for index in range(2):
            pair.connection = f"pair-attempt-{index}"
            profile = dict(config(), connection_id=pair.connection)
            if index and change_profile:
                profile["size_usd"] = 25000
            token = bridge.exchange(bridge.pair(profile)["pairing_code"])["bridge_token"]
            bridge.ingest(token, snapshot())
            event = account_event(event_id=f"private-event-{index}", order_id=f"order-{index}")
            assert bridge.ingest_event(token, event)["accepted"] is True
    finally:
        bridge.close()
    return pair


def test_paired_receipts_use_exact_normalized_session_across_pair_attempts(tmp_path):
    pair = _paired_copies(tmp_path)
    with closing(sqlite3.connect(pair.raw.path)) as db:
        binding, = db.execute("SELECT DISTINCT profile_binding FROM receipt_profiles").fetchone()
    session = hashlib.sha256(binding.encode()).hexdigest()
    report = audit_readback_copies(pair.bind())
    assert report["status"] == "MATCHED"
    assert report["counts"]["matched"] == 2
    assert not report["history_complete"] and not report["execution_authorized"]
    for private in (binding, session, pair.account, pair.connection, "private-event-0"):
        assert private not in json.dumps(report)

    # The same event ID in the legacy session must not hide a missing v2 fact.
    legacy = MffuBridge._account_session({"connection_id": pair.connection, "account_name": pair.account})
    with closing(sqlite3.connect(pair.normalized)) as db:
        db.execute("UPDATE mffu_broker_facts SET account_session=? WHERE event_id='private-event-0'",
                   (hashlib.sha256(legacy.encode()).hexdigest(),))
        db.commit()
    report = audit_readback_copies(pair.bind())
    assert report["status"] == "DISCREPANCIES"
    assert report["counts"]["observation_without_fact"] == 1
    assert report["counts"]["matched"] == 1


def test_different_paired_profiles_cannot_be_pooled_into_a_single_cohort(tmp_path):
    pair = _paired_copies(tmp_path, change_profile=True)
    report = audit_readback_copies(pair.bind())
    assert report["status"] == "INDETERMINATE"
    assert report["reason"] == "RECEIPT_PROFILE_AMBIGUOUS"
    assert report["counts"] is None


@pytest.mark.parametrize("mutation", [
    "DELETE FROM receipt_profiles WHERE event_id='private-event-0'",
    "DELETE FROM receipt_profiles",
    "DELETE FROM receipts WHERE event_id='private-event-0'",
    "UPDATE receipt_profiles SET profile_binding='invalid'",
    "UPDATE receipt_profiles SET profile_binding=zeroblob(8192)",
])
def test_ambiguous_profile_history_never_falls_back_to_legacy(tmp_path, mutation):
    pair = _paired_copies(tmp_path)
    with closing(sqlite3.connect(pair.raw.path)) as db:
        db.execute(mutation)
        db.commit()
    report = audit_readback_copies(pair.bind())
    assert report["status"] == "INDETERMINATE"
    assert report["counts"] is None
    assert not report["execution_authorized"]


def test_missing_v2_scope_does_not_hide_normalized_history_as_empty_legacy(tmp_path):
    pair = _paired_copies(tmp_path)
    with closing(sqlite3.connect(pair.raw.path)) as db:
        db.execute("DELETE FROM receipt_profiles")
        db.execute("DELETE FROM receipts")
        db.commit()
    report = audit_readback_copies(pair.bind())
    assert report["status"] == "INDETERMINATE"
    assert report["reason"] == "RECEIPT_PROFILE_INCOMPLETE"


def test_pre_profile_schema_still_reads_legacy_session(tmp_path):
    pair = CopiedStores(tmp_path)
    pair.write("legacy")
    with closing(sqlite3.connect(pair.raw.path)) as db:
        db.execute("DROP TABLE receipt_profiles")
        db.commit()
    assert audit_readback_copies(pair.bind())["status"] == "MATCHED"


def test_classifies_each_gap_without_reading_another_account_or_changing_copies(tmp_path):
    pair = CopiedStores(tmp_path)
    pair.write("private-event-complete", kind="EXECUTION_UPDATE")
    pair.write("private-event-complete", account="other scope", change_observation=True)
    pair.write("only-raw", observation=False, fact=False)
    pair.write("no-fact", fact=False)
    pair.write("no-observation", observation=False)
    pair.write("no-receipt", receipt=False)
    pair.write("digest-mismatch", change_observation=True)
    pair.write("kind-mismatch", fact_type="EXECUTION")
    manifest = pair.bind()
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}

    report = audit_readback_copies(manifest)

    assert report["status"] == "DISCREPANCIES"
    assert report["counts"] == {
        "matched": 1,
        "receipt_only": 1,
        "observation_without_fact": 1,
        "fact_without_observation": 1,
        "normalized_without_receipt": 1,
        "digest_or_type_conflict": 2,
    }
    assert not report["history_complete"]
    assert not report["reconciled_to_icarus_strategy_ledger"]
    assert not report["execution_authorized"]
    serialized = json.dumps(report)
    for value in (pair.account, pair.connection, str(tmp_path), "private-event-complete"):
        assert value not in serialized
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


def test_later_durable_observation_and_fact_close_the_gap_in_a_new_pair(tmp_path):
    pair = CopiedStores(tmp_path)
    pair.write("event", observation=False, fact=False)
    assert audit_readback_copies(pair.bind())["counts"]["receipt_only"] == 1
    pair.write("event")
    assert audit_readback_copies(pair.manifest)["reason"] == "COPY_DIGEST_MISMATCH"
    assert audit_readback_copies(pair.bind())["status"] == "MATCHED"


def test_distinct_normalized_scope_does_not_match_by_event_id(tmp_path):
    pair = CopiedStores(tmp_path)
    pair.write("shared", account="another account")
    status = audit_readback_copies(pair.bind())
    assert status["status"] == "EMPTY_SCOPE"
    assert not status["history_complete"]


@pytest.mark.parametrize("metadata_change", [
    "DROP TABLE mffu_meta",
    "DELETE FROM mffu_meta WHERE key='account_session_hash_v1'",
    "UPDATE mffu_meta SET value='2' WHERE key='account_session_hash_v1'",
])
def test_unqualified_normalized_session_format_is_not_a_missing_receipt(tmp_path, metadata_change):
    pair = CopiedStores(tmp_path)
    pair.write("same-event")
    plaintext = MffuBridge._account_session({"connection_id": pair.connection, "account_name": pair.account})
    with closing(sqlite3.connect(pair.normalized)) as db:
        db.execute("UPDATE mffu_observations SET account_session=?", (plaintext,))
        db.execute("UPDATE mffu_broker_facts SET account_session=?", (plaintext,))
        db.execute(metadata_change)
        db.commit()
    manifest = pair.bind()
    before = pair.normalized.read_bytes()

    report = audit_readback_copies(manifest)

    assert report["status"] == "INDETERMINATE"
    assert report["reason"] == "NORMALIZED_SESSION_FORMAT_UNSUPPORTED"
    assert report["counts"] is None
    assert pair.normalized.read_bytes() == before


@pytest.mark.parametrize(("mutation", "replacement", "reason"), [
    ("UPDATE mffu_observations SET external_id=?", "x" * 4096, "STORE_SCHEMA_OR_ID_INVALID"),
    ("UPDATE mffu_observations SET payload_sha256=?", "x" * 4096, "NORMALIZED_ROW_INVALID"),
    ("UPDATE mffu_observations SET payload_sha256=?", "x" * 64, "NORMALIZED_ROW_INVALID"),
    ("UPDATE mffu_broker_facts SET fact_type=?", "not a fact type", "NORMALIZED_ROW_INVALID"),
])
def test_invalid_normalized_rows_do_not_count_as_a_durable_gap(tmp_path, mutation, replacement, reason):
    pair = CopiedStores(tmp_path)
    pair.write("no-raw-receipt", receipt=False)
    with closing(sqlite3.connect(pair.normalized)) as db:
        db.execute(mutation, (replacement,))
        db.commit()

    report = audit_readback_copies(pair.bind())

    assert report["status"] == "INDETERMINATE"
    assert report["reason"] == reason
    assert report["counts"] is None


def test_unproven_capture_and_sidecars_are_indeterminate(tmp_path):
    pair = CopiedStores(tmp_path)
    unproven = pair.bind(single_connection_cohort=False)
    assert audit_readback_copies(unproven)["reason"] == "UNPROVEN_CAPTURE_COHORT"
    valid = pair.bind()
    pair.normalized.with_name(pair.normalized.name + "-wal").touch()
    assert audit_readback_copies(valid)["reason"] == "DATABASE_SIDECAR_PRESENT"


def test_store_bounds_missing_digest_and_corrupt_database_fail_closed(tmp_path, monkeypatch):
    pair = CopiedStores(tmp_path)
    pair.write("one")
    pair.write("two")
    manifest = pair.bind()
    monkeypatch.setattr("icarus_engine.mffu_readback_store_audit.MAX_SCOPE_ROWS", 1)
    assert audit_readback_copies(manifest)["reason"] == "SCOPE_ROW_LIMIT"
    pair.normalized.unlink()
    assert audit_readback_copies(manifest)["reason"] == "COPY_UNAVAILABLE"
    pair.normalized.write_bytes(b"not a database")
    assert audit_readback_copies(pair.bind())["status"] == "INDETERMINATE"


def test_cli_reports_only_aggregate_status(tmp_path):
    pair = CopiedStores(tmp_path)
    manifest = pair.bind()
    result = subprocess.run(
        [sys.executable, "-B", "-m", "icarus_engine.mffu_readback_store_audit", str(manifest)],
        cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=20,
    )
    assert result.returncode == 1
    assert not result.stderr
    assert json.loads(result.stdout)["status"] == "EMPTY_SCOPE"
