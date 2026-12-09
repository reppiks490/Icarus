"""Durable MFFU lifecycle evidence never authorizes orders."""
import sqlite3
import pytest
from icarus_engine.mffu_readback_journal import ReadbackJournal, ReadbackStorageError
from icarus_engine.mffu_ninjatrader_bridge import MffuBridge
from tests_engine.test_mffu_ninjatrader_bridge import config, snapshot, account_event

def connect(root, now, account="Sim101"):
    bridge = MffuBridge(clock=lambda: now[0], readback_root=root)
    token = bridge.exchange(bridge.pair(dict(config(), account_name=account))["pairing_code"])["bridge_token"]
    bridge.ingest(token, snapshot(account_name=account))
    return bridge, token

def test_restart_replay_and_conflicting_payload(tmp_path):
    now = [1000.0]
    b,t = connect(tmp_path,now)
    event = account_event()
    assert b.ingest_event(t,event)["accepted"]
    b.close()
    now[0] += 10
    restarted = MffuBridge(clock=lambda: now[0], readback_root=tmp_path)
    assert restarted.status()["account"] is None
    with pytest.raises(PermissionError):
        restarted.ingest_event(t,event)
    b,t = connect(tmp_path,now)
    assert b.ingest_event(t,event)["duplicate"]
    assert b.status()["account_lifecycle_event_count"] == 0
    with pytest.raises(ValueError,match="conflict"):
        b.ingest_event(t,dict(event,filled=1))
    assert b.status()["account"] is None
    assert b.commands(t)["commands"] == []
    with sqlite3.connect(tmp_path/"mffu-lifecycle-readback.sqlite3") as db:
        assert db.execute("SELECT COUNT(*) FROM receipts").fetchone()[0] == 1

def test_eviction_does_not_allow_replay(tmp_path):
    now=[1000.0]
    b,t=connect(tmp_path,now)
    for i in range(257):
        assert b.ingest_event(t,account_event(event_id=f"evt-{i}"))["accepted"]
    assert b.status()["account_lifecycle_event_count"] == 256
    assert b.ingest_event(t,account_event(event_id="evt-0"))["duplicate"]
    assert b.status()["account_lifecycle_event_count"] == 256

def test_account_names_are_isolated(tmp_path):
    now=[1000.0]
    a,t=connect(tmp_path,now)
    assert a.ingest_event(t,account_event())["accepted"]
    a.close()
    b,t=connect(tmp_path,now,"Sim202")
    assert b.ingest_event(t,account_event(account_name="Sim202"))["accepted"]
    with sqlite3.connect(tmp_path/"mffu-lifecycle-readback.sqlite3") as db:
        assert db.execute("SELECT COUNT(DISTINCT scope), COUNT(*) FROM receipts").fetchone() == (2,2)

def test_storage_failure_disconnects_and_never_acknowledges(tmp_path):
    now=[1000.0]
    b,t=connect(tmp_path,now)
    (tmp_path/"mffu-lifecycle-readback.sqlite3").mkdir()
    with pytest.raises(ReadbackStorageError):
        b.ingest_event(t,account_event())
    assert b.status()["account"] is None
    assert b.status()["account_lifecycle_event_count"] == 0
    assert b.commands(t)["commands"] == []

def test_journal_capacity_fails_closed_without_evicting(tmp_path):
    j=ReadbackJournal(tmp_path,max_records=1)
    e=account_event()
    assert j.record("Sim101",e,1000.0) == "RECORDED"
    assert j.record("Sim101",e,1001.0) == "DUPLICATE"
    with pytest.raises(ReadbackStorageError):
        j.record("Sim101",dict(e,event_id="new"),1002.0)
    assert j.record("Sim101",e,1003.0) == "DUPLICATE"

def test_invalid_authenticated_snapshot_clears_freshness_immediately(tmp_path):
    now=[1000.0]
    b,t=connect(tmp_path,now)
    with pytest.raises(ValueError):
        b.ingest(t,snapshot(connection_mode="Live"))
    assert b.status()["account"] is None
    assert b.status()["connection_status"] == "DISCONNECTED_OR_STALE"
    with pytest.raises(PermissionError):
        b.ingest_event(t,account_event())

def test_unauthenticated_invalid_snapshot_does_not_clear_owner_state(tmp_path):
    now=[1000.0]
    b,t=connect(tmp_path,now)
    with pytest.raises(PermissionError):
        b.ingest("invalid",{})
    assert b.status()["connection_status"] == "CONNECTED_SIMULATED"

def test_clock_rollback_cannot_keep_snapshot_fresh(tmp_path):
    now=[1000.0]
    b,t=connect(tmp_path,now)
    now[0]=999.0
    assert b.status()["connection_status"] == "DISCONNECTED_OR_STALE"
    with pytest.raises(PermissionError):
        b.ingest_event(t,account_event())

def test_expired_session_cannot_keep_last_snapshot_fresh(tmp_path):
    now=[1000.0]
    b,t=connect(tmp_path,now)
    now[0]+=86399
    b.ingest(t,snapshot())
    now[0]+=1
    assert b.status()["connection_status"] == "DISCONNECTED_OR_STALE"
    with pytest.raises(PermissionError):
        b.ingest_event(t,account_event())

def test_receipt_commit_contention_does_not_acknowledge_or_corrupt(tmp_path):
    from contextlib import closing
    j=ReadbackJournal(tmp_path)
    assert j.record("Sim101",account_event(),1000.0)=="RECORDED"
    with closing(sqlite3.connect(j.path)) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            with pytest.raises(ReadbackStorageError):
                j.record("Sim101",account_event(event_id="second"),1001.0)
        finally:
            db.rollback()
    with closing(sqlite3.connect(j.path)) as db:
        assert db.execute("SELECT COUNT(*) FROM receipts").fetchone()[0]==1
        assert db.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
    assert j.record("Sim101",account_event(event_id="second"),1002.0)=="RECORDED"

def test_concurrent_duplicate_receipts_commit_exactly_once(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import closing
    j=ReadbackJournal(tmp_path)
    event=account_event()
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(lambda _: j.record("Sim101",event,1000.0),range(8)))
    assert results.count("RECORDED")==1
    assert results.count("DUPLICATE")==7
    with closing(sqlite3.connect(j.path)) as db:
        assert db.execute("SELECT COUNT(*) FROM receipts").fetchone()[0]==1
