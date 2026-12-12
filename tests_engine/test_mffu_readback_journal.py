"""Durable MFFU lifecycle evidence never authorizes orders."""
import os
import sqlite3
from pathlib import Path
import pytest
from icarus_engine.mffu_readback_journal import ReadbackJournal, ReadbackStorageError
from icarus_engine.mffu_ninjatrader_bridge import MffuBridge as _MffuBridge


def MffuBridge(*args, **kwargs):
    kwargs.setdefault("profile_binding_key_provider", lambda: b"k" * 32)
    return _MffuBridge(*args, **kwargs)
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

def test_storage_failure_preserves_session_and_never_acknowledges(tmp_path, monkeypatch):
    now=[1000.0]
    b,t=connect(tmp_path,now)
    def fail_receipt(*args, **kwargs):
        raise ReadbackStorageError("private lifecycle receipt storage unavailable")
    monkeypatch.setattr(b._readback_journal, "record", fail_receipt)
    with pytest.raises(ReadbackStorageError):
        b.ingest_event(t,account_event())
    assert b.status()["account"]["account_name"] == "Sim101"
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


@pytest.mark.skipif(os.name != "nt", reason="Windows readback security lock")
def test_readback_journal_first_use_serializes_processes_and_secures_database(tmp_path):
    import subprocess
    import sys
    script = (
        "import sys; from icarus_engine.mffu_readback_journal import ReadbackJournal; "
        "j=ReadbackJournal(sys.argv[1]); j.ensure_profile_key('a'*64); "
        "print(j.record('Sim101', {'event_id':sys.argv[2],'kind':'ORDER_UPDATE'}, 1000.0))"
    )
    workers = [
        subprocess.Popen([sys.executable, "-c", script, str(tmp_path), f"process-{index}"],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        for index in range(2)
    ]
    results = [worker.communicate(timeout=30) + (worker.returncode,) for worker in workers]
    assert all(code == 0 for _, _, code in results), [stderr for _, stderr, _ in results]
    assert sorted(stdout.strip() for stdout, _, _ in results) == ["RECORDED", "RECORDED"]
    journal = ReadbackJournal(tmp_path)
    from icarus_engine.account_connections import ConnectionManager
    ConnectionManager._windows_key_acl(journal.path)
    lock_path = journal.path.with_name(journal.path.name + ".secure.lock")
    ConnectionManager._windows_key_acl(lock_path)
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = Path(str(journal.path) + suffix)
        if sidecar.exists():
            ConnectionManager._windows_key_acl(sidecar)
    with sqlite3.connect(journal.path) as db:
        assert db.execute("SELECT COUNT(*) FROM receipts").fetchone()[0] == 2


def test_profile_key_rotation_fails_before_pair_and_preserves_receipts_and_spool(tmp_path):
    import hashlib
    from contextlib import closing
    journal = ReadbackJournal(tmp_path)
    event = account_event()
    assert journal.record("Sim101", event, 1000.0) == "RECORDED"
    old_key = b"a" * 32
    journal.ensure_profile_key(hashlib.sha256(old_key).hexdigest())
    spool = tmp_path / "lifecycle-outbox.log"
    spool_bytes = b"preserve-existing-versioned-spool-bytes\n"
    spool.write_bytes(spool_bytes)

    changed = MffuBridge(
        clock=lambda: 1000.0, readback_root=tmp_path,
        profile_binding_key_provider=lambda: b"b" * 32,
    )
    with pytest.raises(ReadbackStorageError, match="key changed"):
        changed.pair(config())
    assert changed.status()["execution_authorized"] is False
    assert changed.status()["account"] is None
    assert spool.read_bytes() == spool_bytes
    with closing(sqlite3.connect(journal.path)) as db:
        assert db.execute("SELECT COUNT(*) FROM receipts").fetchone()[0] == 1
        assert db.execute("SELECT key_fingerprint FROM profile_key_state WHERE singleton=1").fetchone()[0] == hashlib.sha256(old_key).hexdigest()
    assert changed._pairing == {}
    assert changed._tokens == {}
    assert list(changed._commands) == []


def test_profile_key_marker_rejects_corrupt_fingerprint_without_mutation(tmp_path):
    journal = ReadbackJournal(tmp_path)
    with pytest.raises(ReadbackStorageError):
        journal.ensure_profile_key("not-a-fingerprint")
    assert not journal.path.exists()


def test_profile_key_rotation_after_pair_blocks_token_exchange(tmp_path):
    journal = ReadbackJournal(tmp_path)
    original_key = b"a" * 32
    bridge = MffuBridge(
        clock=lambda: 1000.0, readback_root=tmp_path,
        profile_binding_key_provider=lambda: original_key,
    )
    pair = bridge.pair(config())
    spool = tmp_path / "lifecycle-outbox.log"
    spool.write_bytes(b"existing-v2-spool\n")
    before = spool.read_bytes()
    bridge._profile_binding_key_provider = lambda: b"b" * 32
    with pytest.raises(ReadbackStorageError, match="key changed"):
        bridge.exchange(pair["pairing_code"])
    assert spool.read_bytes() == before
    assert bridge._tokens == {}
    assert bridge.status()["account"] is None
    assert bridge.status()["execution_authorized"] is False


@pytest.mark.skipif(os.name != "nt", reason="Windows readback ACL and sidecar validation")
def test_readback_journal_rejects_broad_database_and_sqlite_sidecar_acls(tmp_path):
    import subprocess
    journal = ReadbackJournal(tmp_path)
    journal.ensure_profile_key("a" * 64)
    changed = subprocess.run(["icacls.exe", str(journal.path), "/grant", "*S-1-1-0:(R)"], capture_output=True)
    assert changed.returncode == 0
    with pytest.raises(ReadbackStorageError, match="security"):
        journal.ensure_profile_key("a" * 64)

    sidecar_root = tmp_path / "sidecar-case"
    sidecar_root.mkdir()
    safe = ReadbackJournal(sidecar_root)
    safe.ensure_profile_key("b" * 64)
    sidecar = Path(str(safe.path) + "-wal")
    sidecar.write_bytes(b"fixture")
    changed = subprocess.run(["icacls.exe", str(sidecar), "/grant", "*S-1-1-0:(R)"], capture_output=True)
    assert changed.returncode == 0
    with pytest.raises(ReadbackStorageError, match="security"):
        safe.ensure_profile_key("b" * 64)


@pytest.mark.skipif(os.name != "nt", reason="Windows dangling-sidecar reparse validation")
def test_readback_journal_rejects_dangling_sidecar_reparse_before_sqlite_open(tmp_path):
    journal = ReadbackJournal(tmp_path)
    journal.ensure_profile_key("c" * 64)
    sidecar = Path(str(journal.path) + "-wal")
    target = tmp_path / "outside-sidecar-target"
    try:
        sidecar.symlink_to(target)
    except OSError as exc:
        pytest.skip(f"file symlink creation is unavailable: {type(exc).__name__}")
    assert not target.exists()
    with pytest.raises(ReadbackStorageError, match="sidecar security"):
        journal.ensure_profile_key("c" * 64)
    assert not target.exists()
    assert sidecar.is_symlink()


@pytest.mark.skipif(os.name != "nt", reason="Windows dangling-database reparse validation")
@pytest.mark.parametrize("target_exists", [False, True])
def test_readback_journal_rejects_main_database_reparse_before_create_or_open(tmp_path, target_exists):
    journal = ReadbackJournal(tmp_path)
    target_root = tmp_path.parent / f"{tmp_path.name}-outside-readback-{int(target_exists)}"
    target_root.mkdir()
    target = target_root / "readback-sentinel.sqlite3"
    sentinel = b"external-readback-sentinel-bytes"
    if target_exists:
        target.write_bytes(sentinel)
    try:
        journal.path.symlink_to(target)
    except OSError as exc:
        target.unlink(missing_ok=True)
        target_root.rmdir()
        pytest.skip(f"file symlink creation is unavailable: {type(exc).__name__}")
    try:
        with pytest.raises(ReadbackStorageError, match="security"):
            journal.ensure_profile_key("d" * 64)
        assert journal.path.is_symlink()
        if target_exists:
            assert target.read_bytes() == sentinel
        else:
            assert not target.exists()
    finally:
        journal.path.unlink(missing_ok=True)
        target.unlink(missing_ok=True)
        target_root.rmdir()


@pytest.mark.skipif(os.name != "nt", reason="Windows readback parent junction validation")
def test_readback_journal_rejects_parent_junction_before_lock_or_database_create(tmp_path):
    import subprocess
    real_root = tmp_path.parent / f"{tmp_path.name}-outside-junction-target"
    real_root.mkdir()
    junction = tmp_path / "readback-junction"
    result = subprocess.run(
        ["cmd.exe", "/d", "/c", "mklink", "/J", str(junction), str(real_root)],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        real_root.rmdir()
        pytest.skip("Windows directory junction creation is unavailable")
    journal = ReadbackJournal(junction)
    try:
        with pytest.raises(ReadbackStorageError, match="parent security"):
            journal.ensure_profile_key("e" * 64)
        assert not (real_root / "mffu-lifecycle-readback.sqlite3.secure.lock").exists()
        assert not (real_root / "mffu-lifecycle-readback.sqlite3").exists()
        assert not (real_root / "mffu-lifecycle-readback.sqlite3-wal").exists()
        assert list(real_root.iterdir()) == []
    finally:
        junction.rmdir()
        real_root.rmdir()


@pytest.mark.skipif(os.name != "nt", reason="Windows same-handle lock reparse validation")
def test_readback_lock_rejects_live_reparse_target_without_modifying_sentinel(tmp_path):
    from icarus_engine.account_connections import ConnectionManager
    journal = ReadbackJournal(tmp_path)
    target_root = tmp_path.parent / f"{tmp_path.name}-outside-lock-target"
    target_root.mkdir()
    target = target_root / "sentinel.lock"
    sentinel = b"lock-target-must-remain-byte-identical"
    target.write_bytes(sentinel)
    lock_path = journal.path.with_name(journal.path.name + ".secure.lock")
    try:
        lock_path.symlink_to(target)
    except OSError as exc:
        target.unlink(missing_ok=True)
        target_root.rmdir()
        pytest.skip(f"file symlink creation is unavailable: {type(exc).__name__}")
    try:
        with pytest.raises(ValueError):
            with ConnectionManager._windows_key_file_lock(lock_path):
                pytest.fail("reparse lock must fail before acquiring")
        assert target.read_bytes() == sentinel
        assert not journal.path.exists()
    finally:
        lock_path.unlink(missing_ok=True)
        target.unlink(missing_ok=True)
        target_root.rmdir()


@pytest.mark.skipif(os.name != "nt", reason="Windows post-open sidecar reparse validation")
def test_readback_begin_rejects_sidecar_reparse_before_transaction(tmp_path):
    journal = ReadbackJournal(tmp_path)
    target_root = tmp_path.parent / f"{tmp_path.name}-outside-sidecar-race-target"
    target_root.mkdir()
    target = target_root / "sentinel.wal"
    sentinel = b"sidecar-target-must-remain-byte-identical"
    target.write_bytes(sentinel)
    sidecar = Path(str(journal.path) + "-wal")
    try:
        sidecar.symlink_to(target)
    except OSError as exc:
        target.unlink(missing_ok=True)
        target_root.rmdir()
        pytest.skip(f"file symlink creation is unavailable: {type(exc).__name__}")

    class RecordingDatabase:
        def __init__(self):
            self.statements = []

        def execute(self, statement):
            self.statements.append(statement)

    db = RecordingDatabase()
    try:
        with pytest.raises(ReadbackStorageError, match="sidecar security"):
            journal._begin(db, {sidecar: False})
        assert db.statements == []
        assert target.read_bytes() == sentinel
    finally:
        sidecar.unlink(missing_ok=True)
        target.unlink(missing_ok=True)
        target_root.rmdir()


@pytest.mark.skipif(os.name != "posix", reason="POSIX readback file ownership and mode validation")
def test_posix_readback_database_rejects_broad_mode_without_changing_bytes(tmp_path):
    import stat

    journal = ReadbackJournal(tmp_path)
    journal.ensure_profile_key("d" * 64)
    database_before = journal.path.read_bytes()
    assert stat.S_IMODE(journal.path.stat().st_mode) == 0o600
    assert journal.path.stat().st_uid == os.geteuid()
    journal.path.chmod(0o644)
    broad_bytes = journal.path.read_bytes()
    with pytest.raises(ReadbackStorageError, match="not private"):
        journal.ensure_profile_key("d" * 64)
    assert journal.path.read_bytes() == broad_bytes
    assert broad_bytes == database_before


@pytest.mark.skipif(os.name != "posix", reason="POSIX process-scoped SQLite locks")
def test_posix_second_journal_validation_preserves_writer_lock(tmp_path):
    from contextlib import closing
    import subprocess
    import sys

    first = ReadbackJournal(tmp_path)
    second = ReadbackJournal(tmp_path)
    first.ensure_profile_key("a" * 64)
    probe = """
import sqlite3, sys
db = sqlite3.connect(sys.argv[1], timeout=0)
try:
    db.execute("BEGIN IMMEDIATE")
except sqlite3.OperationalError as exc:
    if str(exc) != "database is locked":
        raise
    print("blocked")
else:
    db.rollback()
    print("acquired")
finally:
    db.close()
"""

    def writer_status():
        return subprocess.run(
            [sys.executable, "-c", probe, str(first.path)], check=True,
            capture_output=True, text=True, timeout=10,
        ).stdout.strip()

    with first._windows_secure_paths() as sidecars, closing(sqlite3.connect(first.path)) as db:
        first._begin(db, sidecars)
        assert writer_status() == "blocked"
        with second._windows_secure_paths():
            pass
        assert writer_status() == "blocked"
        db.rollback()
        assert writer_status() == "acquired"


@pytest.mark.skipif(os.name != "posix", reason="POSIX SQLite file link validation")
@pytest.mark.parametrize("suffix", ["", "-journal", "-wal", "-shm"])
@pytest.mark.parametrize("link_type", ["hard", "symbolic"])
def test_posix_readback_rejects_linked_files_without_modifying_target(tmp_path, suffix, link_type):
    journal = ReadbackJournal(tmp_path)
    target = tmp_path / "sentinel"
    target.write_bytes(b"private data")
    target.chmod(0o600)
    path = Path(str(journal.path) + suffix)
    if link_type == "hard":
        os.link(target, path)
    else:
        path.symlink_to(target)
    with pytest.raises(ReadbackStorageError, match="single link|regular file"):
        journal.ensure_profile_key("a" * 64)
    assert target.read_bytes() == b"private data"


@pytest.mark.skipif(os.name != "posix", reason="POSIX SQLite sidecar mode validation")
def test_posix_new_broad_sqlite_sidecar_is_rejected_before_commit(tmp_path):
    import stat

    journal = ReadbackJournal(tmp_path)
    with journal._windows_secure_paths() as prior_sidecars:
        sidecar = Path(str(journal.path) + "-journal")
        fd = os.open(sidecar, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        os.close(fd)
        sidecar.chmod(0o644)
        prior_sidecars[sidecar] = False
        with pytest.raises(ReadbackStorageError, match="not private"):
            journal._secure_write_sidecars(prior_sidecars)
        assert stat.S_IMODE(sidecar.stat().st_mode) == 0o644
        assert sidecar.stat().st_uid == os.geteuid()


@pytest.mark.skipif(os.name != "posix", reason="POSIX SQLite-created sidecar permissions before commit")
def test_posix_sqlite_created_sidecar_is_private_before_commit(monkeypatch, tmp_path):
    import stat
    from icarus_engine import mffu_readback_journal

    journal = ReadbackJournal(tmp_path)
    original_connect = sqlite3.connect

    class CommitCheckedConnection:
        def __init__(self, connection):
            self.connection = connection

        def execute(self, *args, **kwargs):
            return self.connection.execute(*args, **kwargs)

        def commit(self):
            sidecars = [Path(str(journal.path) + suffix) for suffix in ("-wal", "-shm", "-journal")
                        if os.path.lexists(str(journal.path) + suffix)]
            assert sidecars
            for sidecar in sidecars:
                info = sidecar.stat()
                assert info.st_uid == os.geteuid()
                assert stat.S_IMODE(info.st_mode) == 0o600
            return self.connection.commit()

        def close(self):
            return self.connection.close()

        def __getattr__(self, name):
            return getattr(self.connection, name)

    monkeypatch.setattr(
        mffu_readback_journal.sqlite3, "connect",
        lambda *args, **kwargs: CommitCheckedConnection(original_connect(*args, **kwargs)),
    )
    journal.ensure_profile_key("a" * 64)


@pytest.mark.skipif(os.name != "posix", reason="POSIX existing SQLite sidecar mode validation")
def test_posix_existing_broad_sqlite_sidecar_fails_without_chmod(tmp_path):
    import stat

    journal = ReadbackJournal(tmp_path)
    journal.ensure_profile_key("e" * 64)
    sidecar = Path(str(journal.path) + "-journal")
    sidecar.write_bytes(b"existing-sidecar-preserve")
    sidecar.chmod(0o644)
    before = sidecar.read_bytes()
    with pytest.raises(ReadbackStorageError, match="not private"):
        journal.ensure_profile_key("e" * 64)
    assert sidecar.read_bytes() == before
    assert stat.S_IMODE(sidecar.stat().st_mode) == 0o644


@pytest.mark.skipif(os.name != "posix", reason="POSIX readback parent owner and mode validation")
@pytest.mark.parametrize("case", ["writable", "wrong_owner"])
def test_posix_readback_rejects_untrusted_parent_before_database_create(tmp_path, monkeypatch, case):
    root = tmp_path / f"readback-{case}"
    root.mkdir(mode=0o700)
    if case == "writable":
        root.chmod(0o777)
    else:
        actual_owner = root.stat().st_uid
        monkeypatch.setattr(os, "geteuid", lambda: actual_owner + 1)
    journal = ReadbackJournal(root)
    with pytest.raises(ReadbackStorageError, match="parent"):
        journal.ensure_profile_key("b" * 64)
    assert not journal.path.exists()
    assert not Path(str(journal.path) + "-wal").exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX readback ancestor symlink validation")
def test_posix_readback_rejects_symlinked_ancestor_before_database_create(tmp_path):
    outside = tmp_path / "outside-readback-root"
    target_root = outside / "nested"
    target_root.mkdir(parents=True)
    sentinel = target_root / "sentinel"
    sentinel.write_bytes(b"preserve-readback-parent-sentinel")
    alias = tmp_path / "readback-parent-link"
    try:
        alias.symlink_to(outside, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"directory symlink creation is unavailable: {type(exc).__name__}")
    journal = ReadbackJournal(alias / "nested")
    with pytest.raises(ReadbackStorageError, match="reparse path"):
        journal.ensure_profile_key("c" * 64)
    assert not journal.path.exists()
    assert not Path(str(journal.path) + "-wal").exists()
    assert sentinel.read_bytes() == b"preserve-readback-parent-sentinel"


@pytest.mark.skipif(os.name != "nt", reason="Windows SQLite sidecar ACL before commit")
def test_windows_sqlite_created_sidecar_acl_is_restricted_before_commit(monkeypatch, tmp_path):
    from icarus_engine import mffu_readback_journal
    from icarus_engine.account_connections import ConnectionManager

    journal = ReadbackJournal(tmp_path)
    with journal._windows_secure_paths():
        pass
    original_connect = sqlite3.connect
    original_acl = ConnectionManager._windows_key_acl
    restricted = set()
    sidecar_suffixes = ("-wal", "-shm", "-journal")

    def checked_acl(path, **kwargs):
        result = original_acl(path, **kwargs)
        if kwargs.get("set_restrictive") and str(path).endswith(sidecar_suffixes):
            restricted.add(Path(path))
        return result

    class CommitCheckedConnection:
        def __init__(self, connection):
            self.connection = connection

        def execute(self, *args, **kwargs):
            return self.connection.execute(*args, **kwargs)

        def commit(self):
            present = [Path(str(journal.path) + suffix) for suffix in sidecar_suffixes
                       if os.path.lexists(str(journal.path) + suffix)]
            assert present, "SQLite should create a transaction sidecar before commit"
            assert all(path in restricted for path in present)
            return self.connection.commit()

        def close(self):
            return self.connection.close()

        def __getattr__(self, name):
            return getattr(self.connection, name)

    monkeypatch.setattr(ConnectionManager, "_windows_key_acl", staticmethod(checked_acl))
    monkeypatch.setattr(
        mffu_readback_journal.sqlite3, "connect",
        lambda *args, **kwargs: CommitCheckedConnection(original_connect(*args, **kwargs)),
    )
    journal.ensure_profile_key("f" * 64)
