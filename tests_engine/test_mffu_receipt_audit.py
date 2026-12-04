"""Audit only a private, offline SQLite copy; never certify account authority."""
from contextlib import closing
import hashlib
import json
import sqlite3
import pytest
from icarus_engine.mffu_receipt_audit import audit_receipts
from tests_engine.test_mffu_readback_journal import connect
from tests_engine.test_mffu_ninjatrader_bridge import account_event

def archive(root):
    b,t=connect(root,[1000.0])
    b.ingest_event(t,account_event())
    b.ingest_event(t,account_event("EXECUTION_UPDATE",event_id="execution-fixture"))
    b.close()
    return root/"mffu-lifecycle-readback.sqlite3"

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def test_actual_bridge_receipts_validated_without_private_payload_output(tmp_path):
    p=archive(tmp_path); before=digest(p)
    result=audit_receipts(p)
    assert result["archive_consistent"] is True
    assert result["receipt_count"]==2
    assert result["scope_count"]==1
    assert result["kind_counts"]=={"ORDER_UPDATE":1,"EXECUTION_UPDATE":1}
    assert result["complete_history_verified"] is False
    assert result["execution_authorized"] is False
    assert digest(p)==before
    output=json.dumps(result)
    for private in ("Sim101","MNQ 03-27","order-event-1",str(tmp_path),"execution-fixture"):
        assert private not in output

@pytest.mark.parametrize("change",["scope","id","extra-field","quantity","time","canonical","invalid-json"])
def test_invalid_rows_fail_closed_without_identity_disclosure(tmp_path,change):
    p=archive(tmp_path)
    with closing(sqlite3.connect(p)) as db:
        scope,event,payload,stamp=db.execute("SELECT scope,event_id,payload,received_at FROM receipts WHERE event_id='order-event-1'").fetchone()
        value=json.loads(payload)
        if change=="scope":scope="0"*64
        elif change=="id":event="other-private-id"
        elif change=="extra-field":value["token"]="secret-fixture"
        elif change=="quantity":value["filled"]=True
        elif change=="time":stamp=float("inf")
        encoded=json.dumps(value,sort_keys=True,separators=(",",":"))
        if change=="canonical":encoded=json.dumps(value)
        elif change=="invalid-json":encoded="{"
        db.execute("UPDATE receipts SET scope=?,event_id=?,payload=?,received_at=? WHERE event_id='order-event-1'",(scope,event,encoded,stamp))
        db.commit()
    before=digest(p)
    r=audit_receipts(p)
    assert r["archive_consistent"] is False
    assert r["execution_authorized"] is False
    assert r["blockers"]
    assert "secret-fixture" not in json.dumps(r)
    assert digest(p)==before

def test_missing_unexpected_schema_and_bounded_scan(tmp_path):
    missing=tmp_path/"missing.sqlite3"
    assert not audit_receipts(missing)["archive_consistent"]
    assert not missing.exists()
    wrong=tmp_path/"wrong.sqlite3"
    with closing(sqlite3.connect(wrong)) as db:
        db.execute("CREATE VIEW receipts AS SELECT 'anything' AS payload")
        db.commit()
    assert not audit_receipts(wrong)["archive_consistent"]
    p=archive(tmp_path)
    assert "RECORD_LIMIT_EXCEEDED" in audit_receipts(p,max_records=1)["blockers"]
    assert "FILE_SIZE_LIMIT_EXCEEDED" in audit_receipts(p,max_bytes=1)["blockers"]

def test_active_sidecar_refused(tmp_path):
    p=archive(tmp_path)
    side=p.with_name(p.name+"-wal")
    side.write_bytes(b"fixture")
    r=audit_receipts(p)
    assert "ACTIVE_OR_UNCHECKPOINTED_SIDECAR" in r["blockers"]
    assert not r["archive_consistent"]
    assert side.read_bytes()==b"fixture"
