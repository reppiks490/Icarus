"""Account isolation and policy gates; transports use synthetic responses only."""
import json
import os
from pathlib import Path
import time

import pytest

from icarus_engine.account_connections import ConnectionManager, evaluate_rules


@pytest.fixture(scope="module")
def _private_store_owner():
    from tests_engine.windows_private_store_fixture import hosted_store_owner

    with hosted_store_owner() as hosted:
        yield hosted


@pytest.fixture
def tmp_path(_private_store_owner, tmp_path):
    """Only the test's new directory is prepared. Production checks stay on."""
    if _private_store_owner:
        ConnectionManager._windows_key_acl(tmp_path, set_restrictive=True, allow_admin=True)
        ConnectionManager._windows_key_acl(tmp_path, allow_admin=True)
    return tmp_path


def test_mffu_profile_key_uses_domain_separated_current_user_dpapi_not_env(monkeypatch, tmp_path):
    import base64
    import hashlib
    import hmac
    manager = ConnectionManager(
        tmp_path,
        env={"ICARUS_CONNECTION_STORE_KEY": base64.b64encode(b"e" * 32).decode()},
    )
    monkeypatch.setattr(manager, "_windows_dpapi_key", lambda: b"d" * 32)
    key = manager.mffu_profile_binding_key()
    assert key == hmac.new(b"d" * 32, b"ICARUS:MFFU:PROFILE_BINDING:V2", hashlib.sha256).digest()
    assert key != b"e" * 32


def test_established_profile_marker_blocks_missing_dpapi_key_recreation(monkeypatch, tmp_path):
    from contextlib import nullcontext
    import sqlite3
    manager = ConnectionManager(tmp_path, env={})
    marker_db = tmp_path / "mffu-lifecycle-readback.sqlite3"
    with sqlite3.connect(marker_db) as db:
        db.execute("CREATE TABLE profile_key_state (singleton INTEGER PRIMARY KEY, key_fingerprint TEXT NOT NULL)")
        db.execute("INSERT INTO profile_key_state VALUES (1, ?)", ("a" * 64,))
    if os.name == "posix":
        marker_db.chmod(0o600)
    key_path = manager.root / "connection-store.key.dpapi"
    key_path.parent.mkdir(parents=True, exist_ok=True)
    key_path.write_bytes(b"previously-provisioned-protected-blob")
    key_path.unlink()
    called = []
    monkeypatch.setattr(manager, "_windows_key_file_lock", lambda _: nullcontext())
    monkeypatch.setattr(manager, "_windows_key_acl", lambda *args, **kwargs: None)
    monkeypatch.setattr(manager, "_windows_dpapi_key_locked", lambda _: called.append(True))
    with pytest.raises(ValueError, match="established MFFU profile identity key is missing"):
        manager._windows_dpapi_key()
    assert called == []
    assert not key_path.exists()


def test_independent_provisioned_marker_blocks_rekey_when_database_is_missing(monkeypatch, tmp_path):
    from contextlib import nullcontext
    manager = ConnectionManager(tmp_path, env={})
    marker = manager.root / "connection-store.key.dpapi.provisioned"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("previous-key-was-provisioned\n", encoding="ascii")
    key_path = manager.root / "connection-store.key.dpapi"
    called = []
    monkeypatch.setattr(manager, "_windows_key_file_lock", lambda _: nullcontext())
    monkeypatch.setattr(manager, "_windows_key_acl", lambda *args, **kwargs: None)
    monkeypatch.setattr(manager, "_windows_dpapi_key_locked", lambda _: called.append(True))
    with pytest.raises(ValueError, match="established MFFU profile identity key is missing"):
        manager._windows_dpapi_key()
    assert called == []
    assert not (tmp_path / "mffu-lifecycle-readback.sqlite3").exists()
    assert not key_path.exists()
    assert marker.read_text(encoding="ascii") == "previous-key-was-provisioned\n"


@pytest.mark.parametrize("table", ["receipts", "receipt_profiles"])
def test_legacy_readback_history_blocks_rekey_when_all_key_markers_are_missing(monkeypatch, tmp_path, table):
    from contextlib import nullcontext
    import sqlite3
    manager = ConnectionManager(tmp_path, env={})
    marker_db = tmp_path / "mffu-lifecycle-readback.sqlite3"
    with sqlite3.connect(marker_db) as db:
        if table == "receipts":
            db.execute("CREATE TABLE receipts (scope TEXT, event_id TEXT, payload TEXT, received_at REAL)")
            db.execute("INSERT INTO receipts VALUES ('scope', 'legacy-event', '{}', 1000)")
        else:
            db.execute("CREATE TABLE receipt_profiles (scope TEXT, event_id TEXT, profile_binding TEXT)")
            db.execute("INSERT INTO receipt_profiles VALUES ('scope', 'legacy-event', 'legacy-v1')")
    if os.name == "posix":
        marker_db.chmod(0o600)
    database_before = marker_db.read_bytes()
    key_path = manager.root / "connection-store.key.dpapi"
    markers = manager._dpapi_key_provision_markers()
    key_path.unlink(missing_ok=True)
    for marker in markers:
        marker.unlink(missing_ok=True)
    called = []
    monkeypatch.setattr(manager, "_windows_key_file_lock", lambda _: nullcontext())
    monkeypatch.setattr(manager, "_windows_key_acl", lambda *args, **kwargs: None)
    monkeypatch.setattr(manager, "_windows_dpapi_key_locked", lambda _: called.append(True))
    with pytest.raises(ValueError, match="established MFFU profile identity key is missing"):
        manager._windows_dpapi_key()
    assert called == []
    assert not key_path.exists()
    assert all(not marker.exists() for marker in markers)
    assert marker_db.read_bytes() == database_before


@pytest.mark.parametrize("history", ["command", "broker_fact", "wal_observation"])
def test_v2_command_history_blocks_rekey_after_all_other_identity_state_is_lost(
    monkeypatch, tmp_path, history,
):
    from contextlib import nullcontext
    from icarus_engine.mffu_command_journal import MffuCommandJournal

    original = ConnectionManager(tmp_path, env={})
    key = original.root / "connection-store.key.dpapi"
    markers = original._dpapi_key_provision_markers()
    readback = tmp_path / "mffu-lifecycle-readback.sqlite3"
    for lost in (key, *markers, readback):
        lost.write_bytes(b"prior-state")
    path = tmp_path / "audit" / "mffu_bridge.sqlite3"
    session = "mffu-profile-v2:" + "a" * 64
    journal = MffuCommandJournal(path)
    try:
        if history == "command":
            journal.create(session, "command-1", {"kind": "fixture"})
        elif history == "broker_fact":
            journal.record_broker_fact(
                session, "event-1", fact_type="ORDER_OUTCOME", instrument="ES",
                order_id="order-1", order_state="Working",
            )
        else:
            assert journal.record_observation(session, "snapshot", "event-1", {}) == "NEW"
        assert journal.profile_history_integrity()["legacy_session_history_unattributed"] is False
        if history != "wal_observation":
            journal.close()
        else:
            assert Path(str(path) + "-wal").stat().st_size > 0
        before = {p: p.read_bytes() for p in (path, Path(str(path) + "-wal")) if p.exists()}
        for lost in (key, *markers, readback):
            lost.unlink()
        restarted = ConnectionManager(tmp_path, env={})
        monkeypatch.setattr(restarted, "_windows_key_file_lock", lambda _: nullcontext())
        monkeypatch.setattr(restarted, "_windows_key_acl", lambda *args, **kwargs: None)
        monkeypatch.setattr(restarted, "_windows_dpapi_key_locked", lambda _: pytest.fail("rekey attempted"))
        with pytest.raises(ValueError, match="established MFFU profile identity key is missing"):
            restarted._windows_dpapi_key()
        assert all(not item.exists() for item in (key, *markers, readback))
        assert all(p.read_bytes() == data for p, data in before.items())
        if history != "wal_observation":
            assert not any(Path(str(path) + suffix).exists() for suffix in ("-wal", "-shm", "-journal"))
    finally:
        journal.close()


def test_empty_initialized_command_journal_allows_first_key_with_or_without_open_writer(tmp_path):
    from icarus_engine.mffu_command_journal import MffuCommandJournal

    manager = ConnectionManager(tmp_path, env={})
    path = tmp_path / "audit" / "mffu_bridge.sqlite3"
    journal = MffuCommandJournal(path)
    try:
        assert manager._dpapi_key_is_established() is False
    finally:
        journal.close()
    before = path.read_bytes()
    assert manager._dpapi_key_is_established() is False
    assert path.read_bytes() == before
    assert not any(Path(str(path) + suffix).exists() for suffix in ("-wal", "-shm", "-journal"))


@pytest.mark.parametrize("suffix", ["-wal", "-shm", "-journal"])
def test_orphaned_command_sidecar_blocks_key_recreation(monkeypatch, tmp_path, suffix):
    from contextlib import nullcontext

    manager = ConnectionManager(tmp_path, env={})
    path = tmp_path / "audit" / "mffu_bridge.sqlite3"
    path.parent.mkdir(mode=0o700)
    if os.name == "nt":
        manager._windows_key_acl(path.parent, set_restrictive=True, allow_admin=True)
    sidecar = Path(str(path) + suffix)
    sidecar.write_bytes(b"orphaned-history")
    monkeypatch.setattr(manager, "_windows_key_file_lock", lambda _: nullcontext())
    monkeypatch.setattr(manager, "_windows_key_acl", lambda *args, **kwargs: None)
    monkeypatch.setattr(manager, "_windows_dpapi_key_locked", lambda _: pytest.fail("rekey attempted"))
    with pytest.raises(ValueError, match="orphaned MFFU command journal sidecar"):
        manager._windows_dpapi_key()
    assert sidecar.read_bytes() == b"orphaned-history"
    assert not path.exists()
    assert not (manager.root / "connection-store.key.dpapi").exists()
    assert all(not marker.exists() for marker in manager._dpapi_key_provision_markers())


def test_parent_level_marker_blocks_rekey_after_key_adjacent_marker_and_db_loss(monkeypatch, tmp_path):
    from contextlib import nullcontext
    import sqlite3
    manager = ConnectionManager(tmp_path, env={})
    key_path = manager.root / "connection-store.key.dpapi"
    adjacent = key_path.with_name(key_path.name + ".provisioned")
    key_path.parent.mkdir(parents=True, exist_ok=True)
    key_path.write_bytes(b"old-protected-key")
    adjacent.write_bytes(b"old-adjacent-marker")
    key_path.unlink()
    adjacent.unlink()
    db_path = tmp_path / "mffu-lifecycle-readback.sqlite3"
    db = sqlite3.connect(db_path)
    try:
        db.execute("CREATE TABLE receipts (scope TEXT NOT NULL, event_id TEXT NOT NULL, payload TEXT NOT NULL, received_at REAL NOT NULL)")
        db.commit()
    finally:
        db.close()
    db_path.unlink()
    parent_marker = tmp_path / ".account_connections.dpapi-provisioned"
    parent_marker.write_bytes(b"established-store-marker")
    called = []
    monkeypatch.setattr(manager, "_windows_key_file_lock", lambda _: nullcontext())
    monkeypatch.setattr(manager, "_windows_key_acl", lambda *args, **kwargs: None)
    monkeypatch.setattr(manager, "_windows_dpapi_key_locked", lambda _: called.append(True))
    with pytest.raises(ValueError, match="established MFFU profile identity key is missing"):
        manager._windows_dpapi_key()
    assert called == []
    assert not key_path.exists()
    assert not adjacent.exists()
    assert not db_path.exists()
    assert parent_marker.read_bytes() == b"established-store-marker"


def test_existing_encrypted_credentials_block_missing_dpapi_key_recreation(monkeypatch, tmp_path):
    import base64
    from contextlib import nullcontext
    original = ConnectionManager(
        tmp_path,
        env={"ICARUS_CONNECTION_STORE_KEY": base64.b64encode(b"e" * 32).decode()},
    )
    body = record()
    body["credential_refs"] = {}
    body["credentials"] = {"api_key": "SYNTHETIC_KEY", "secret_key": "SYNTHETIC_SECRET"}
    original.upsert(body)
    key_path = original.root / "connection-store.key.dpapi"
    encrypted_path = original.root / original._records["paper_one"]["secret_ref"]
    encrypted_before = encrypted_path.read_bytes()
    restarted = ConnectionManager(tmp_path, env=None)
    called = []
    monkeypatch.setattr(restarted, "_windows_key_file_lock", lambda _: nullcontext())
    monkeypatch.setattr(restarted, "_windows_key_acl", lambda *args, **kwargs: None)
    monkeypatch.setattr(restarted, "_windows_dpapi_key_locked", lambda _: called.append(True))
    with pytest.raises(ValueError, match="established MFFU profile identity key is missing"):
        restarted._windows_dpapi_key()
    assert called == []
    assert not key_path.exists()
    assert encrypted_path.read_bytes() == encrypted_before


@pytest.mark.parametrize("exposed", [
    False,
    pytest.param(True, marks=pytest.mark.skipif(os.name != "posix", reason="POSIX file permissions")),
])
def test_protected_dpapi_blob_is_flushed_before_atomic_no_overwrite_publish(monkeypatch, tmp_path, exposed):
    manager = ConnectionManager(tmp_path, env={})
    target = tmp_path / "connection-store.key.dpapi"
    monkeypatch.setattr(manager, "_windows_key_acl", lambda *args, **kwargs: None)

    def competing_initializer(source, destination):
        assert Path(source).read_bytes() == b"protected-complete-blob"
        assert not Path(destination).exists()
        fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(b"winner-complete-blob")
        if exposed:
            Path(destination).chmod(0o644)
        raise FileExistsError("another initializer published first")

    monkeypatch.setattr("icarus_engine.account_connections.os.rename", competing_initializer)
    if exposed:
        with pytest.raises(ValueError, match="account store permissions are not private"):
            manager._publish_windows_dpapi_blob(target, b"protected-complete-blob")
        assert target.stat().st_mode & 0o777 == 0o644
    else:
        result = manager._publish_windows_dpapi_blob(target, b"protected-complete-blob")
        assert result == b"winner-complete-blob"
    assert target.read_bytes() == b"winner-complete-blob"
    assert list(tmp_path.glob("connection-store.key.dpapi.*.tmp")) == []


def test_provisioned_marker_binds_the_exact_protected_key_blob(monkeypatch, tmp_path):
    import hashlib
    manager = ConnectionManager(tmp_path, env={})
    key_path = manager.root / "connection-store.key.dpapi"
    monkeypatch.setattr(manager, "_windows_key_acl", lambda *args, **kwargs: None)
    manager._ensure_dpapi_key_provisioned(key_path, b"protected-key-one")
    marker = key_path.with_name(key_path.name + ".provisioned")
    root_id = hashlib.sha256(os.path.normcase(str(manager.root.absolute())).encode("utf-8")).hexdigest()
    expected = "v1:" + root_id + ":" + hashlib.sha256(b"protected-key-one").hexdigest() + "\n"
    assert marker.read_text(encoding="ascii") == expected
    assert (tmp_path / ".account_connections.dpapi-provisioned").read_text(encoding="ascii") == expected
    with pytest.raises(ValueError, match="does not match its provisioned marker"):
        manager._ensure_dpapi_key_provisioned(key_path, b"protected-key-two")


@pytest.mark.skipif(os.name != "nt", reason="Windows file ACL verification")
def test_dpapi_key_acl_restricts_existing_and_new_files(tmp_path):
    from icarus_engine.account_connections import ConnectionManager
    import subprocess
    path = tmp_path / "key.dpapi"
    path.write_bytes(b"fixture")
    manager = ConnectionManager(tmp_path, env={})
    manager._windows_key_acl(path, set_restrictive=True)
    manager._windows_key_acl(path)
    changed = subprocess.run(["icacls.exe", str(path), "/grant", "*S-1-1-0:(R)"], capture_output=True)
    assert changed.returncode == 0
    with pytest.raises(ValueError, match="grants access beyond"):
        manager._windows_key_acl(path)
    store_root = tmp_path / ".account_connections"
    store_root.mkdir(exist_ok=True)
    manager._windows_key_acl(store_root, set_restrictive=True, allow_admin=True)
    manager._windows_key_acl(store_root, allow_admin=True)
    changed = subprocess.run(["icacls.exe", str(store_root), "/grant", "*S-1-1-0:(R)"], capture_output=True)
    assert changed.returncode == 0
    with pytest.raises(ValueError, match="grants access beyond"):
        manager._windows_key_acl(store_root, allow_admin=True)


def test_windows_key_sddl_local_alias_requires_native_trustee_proof():
    owner = "S-1-5-21-111-222-333-500"
    acl = "O:LAD:PAI(A;;FA;;;SY)(A;;FA;;;LA)"
    validate = ConnectionManager._validate_windows_key_sddl
    # The owner text or terminal RID alone cannot prove the identity.
    with pytest.raises(ValueError, match="grants access beyond"):
        validate(owner, acl)
    with pytest.raises(ValueError, match="grants access beyond"):
        validate(owner, acl, owner_ace_matches=lambda index: False)
    with pytest.raises(ValueError, match="grants access beyond"):
        validate(owner, acl.replace("O:LA", "O:" + owner), owner_ace_matches=lambda index: True)
    # Bind each short-form trustee to the same entry in the native ACL.
    validate(owner, acl, owner_ace_matches=lambda index: index == 1)
    validate(owner, acl, allow_admin=True, owner_ace_matches=lambda index: index == 1)
    for invalid in (
        acl + "(A;;FA;;;LA)",
        acl + "(A;;FA;;;BA)",
        acl + "(A;;FA;;;S-1-5-21-444-555-666-500)",
        acl.replace(";;;LA)", ";;;BA)"),
        acl.replace("FA;;;LA)", "FR;;;LA)"),
    ):
        with pytest.raises(ValueError, match="grants access beyond"):
            validate(owner, invalid, owner_ace_matches=lambda index: index == 1)


def test_windows_key_sddl_validator_rejects_unsupported_allow_ace_forms():
    owner = "S-1-5-21-111-222-333-1001"
    valid = f"O:{owner}D:P(A;;FA;;;{owner})(A;;FA;;;SY)"
    ConnectionManager._validate_windows_key_sddl(owner, valid)
    inherited_base = (
        f"O:{owner}D:(A;OICIID;FA;;;SY)(A;OICIID;FA;;;BA)"
        f"(A;OICIID;FA;;;{owner})"
    )
    ConnectionManager._validate_windows_key_sddl(owner, inherited_base, allow_admin=True)
    untrusted_inherited_base = inherited_base.replace(
        f"(A;OICIID;FA;;;{owner})", "(A;OICIID;FA;;;S-1-1-0)"
    )
    with pytest.raises(ValueError, match="grants access beyond"):
        ConnectionManager._validate_windows_key_sddl(owner, untrusted_inherited_base, allow_admin=True)
    with pytest.raises(ValueError, match="unsupported ACE"):
        ConnectionManager._validate_windows_key_sddl(
            owner, f"O:{owner}D:P(A;;FA;;;{owner})(D;;FA;;;S-1-1-0)"
        )
    for unsupported in (
        f"O:{owner}D:P(XA;;FA;;;{owner};(@User.member_of('S-1-1-0'))) ",
        f"O:{owner}D:P(OA;;FA;;;{owner};{{00112233-4455-6677-8899-AABBCCDDEEFF}})",
    ):
        with pytest.raises(ValueError, match="unsupported ACE"):
            ConnectionManager._validate_windows_key_sddl(owner, unsupported)


@pytest.mark.skipif(os.name != "nt", reason="Windows reparse-point validation")
def test_dpapi_key_acl_rejects_file_reparse_points(tmp_path):
    target = tmp_path / "target.dpapi"
    target.write_bytes(b"fixture")
    link = tmp_path / "link.dpapi"
    try:
        link.symlink_to(target)
    except OSError as exc:
        pytest.skip(f"file symlink creation is unavailable: {type(exc).__name__}")
    with pytest.raises(ValueError, match="reparse point"):
        ConnectionManager._windows_key_acl(link)


@pytest.mark.skipif(os.name != "nt", reason="Windows readback database reparse validation")
@pytest.mark.parametrize("location", ["database", "wal"])
@pytest.mark.parametrize("target_exists", [False, True])
def test_profile_key_establishment_rejects_database_reparse_without_bootstrap(
    monkeypatch, tmp_path, location, target_exists
):
    import sqlite3
    from contextlib import nullcontext

    manager = ConnectionManager(tmp_path, env=None)
    database = tmp_path / "mffu-lifecycle-readback.sqlite3"
    if location == "wal":
        with sqlite3.connect(database) as db:
            db.execute("CREATE TABLE receipts (scope TEXT, event_id TEXT, payload TEXT, received_at REAL)")
            db.execute("INSERT INTO receipts VALUES ('scope', 'legacy-event', '{}', 1000)")
        db.close()
        manager._windows_key_acl(database, set_restrictive=True)
    target_root = tmp_path.parent / f"{tmp_path.name}-outside-{location}-{int(target_exists)}"
    target_root.mkdir()
    target = target_root / "sentinel"
    sentinel = b"preserve-readback-sentinel-bytes"
    if target_exists:
        target.write_bytes(sentinel)
    link = database if location == "database" else Path(str(database) + "-wal")
    try:
        link.symlink_to(target)
    except OSError as exc:
        target.unlink(missing_ok=True)
        target_root.rmdir()
        pytest.skip(f"file symlink creation is unavailable: {type(exc).__name__}")

    try:
        monkeypatch.setattr(manager, "_windows_key_file_lock", lambda _: nullcontext())
        key_path = manager.root / "connection-store.key.dpapi"
        with pytest.raises(ValueError, match="reparse point"):
            manager._windows_dpapi_key()
        assert not key_path.exists()
        assert all(not marker.exists() for marker in manager._dpapi_key_provision_markers())
        if target_exists:
            assert target.read_bytes() == sentinel
        else:
            assert not target.exists()
    finally:
        link.unlink(missing_ok=True)
        target.unlink(missing_ok=True)
        target_root.rmdir()


@pytest.mark.skipif(os.name != "nt", reason="Windows directory junction validation")
def test_dpapi_key_acl_rejects_reparse_point_in_ancestor_directory(tmp_path):
    import subprocess
    real_root = tmp_path / "real-root"
    real_root.mkdir()
    (real_root / "key.dpapi").write_bytes(b"fixture")
    junction = tmp_path / "junction-root"
    result = subprocess.run(
        ["cmd.exe", "/d", "/c", "mklink", "/J", str(junction), str(real_root)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        pytest.skip("Windows directory junction creation is unavailable")
    with pytest.raises(ValueError, match="reparse point"):
        ConnectionManager._windows_key_acl(junction / "key.dpapi")


@pytest.mark.skipif(os.name != "nt", reason="Windows account-store ancestor reparse validation")
def test_account_store_does_not_create_under_junction_target(tmp_path):
    import subprocess
    real_root = tmp_path.parent / f"{tmp_path.name}-outside-store-target"
    real_root.mkdir()
    junction = tmp_path / "store-base-junction"
    result = subprocess.run(
        ["cmd.exe", "/d", "/c", "mklink", "/J", str(junction), str(real_root)],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        real_root.rmdir()
        pytest.skip("Windows directory junction creation is unavailable")
    try:
        with pytest.raises(ValueError, match="reparse point"):
            ConnectionManager(junction, env=None)
        assert not (real_root / ".account_connections").exists()
        assert list(real_root.iterdir()) == []
    finally:
        junction.rmdir()
        real_root.rmdir()


@pytest.mark.skipif(os.name != "nt", reason="Windows current-user DPAPI")
def test_current_user_dpapi_key_survives_manager_restart(tmp_path):
    import hashlib
    first = ConnectionManager(tmp_path, env=None)._windows_dpapi_key()
    restarted = ConnectionManager(tmp_path, env=None)._windows_dpapi_key()
    assert len(first) == 32
    assert restarted == first
    assert hashlib.sha256(first).digest() == hashlib.sha256(restarted).digest()


@pytest.mark.skipif(os.name != "nt", reason="Windows current-user DPAPI multiprocess lock")
def test_multiprocess_first_use_publishes_one_dpapi_key_without_partial_reads(tmp_path):
    import subprocess
    import sys
    script = r'''
import hashlib, os, sys, time
from pathlib import Path
root = Path(sys.argv[1])
(root / ("ready-" + str(os.getpid()))).touch()
deadline = time.monotonic() + 10
while len(list(root.glob("ready-*"))) < 2 and time.monotonic() < deadline:
    time.sleep(0.01)
from icarus_engine.account_connections import ConnectionManager
print(hashlib.sha256(ConnectionManager(sys.argv[1],env=None)._windows_dpapi_key()).hexdigest())
'''
    workers = [
        subprocess.Popen([sys.executable, "-c", script, str(tmp_path)],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        for _ in range(2)
    ]
    results = [worker.communicate(timeout=30) + (worker.returncode,) for worker in workers]
    assert all(code == 0 for _, _, code in results), [stderr for _, stderr, _ in results]
    fingerprints = [stdout.strip() for stdout, _, _ in results]
    assert len(set(fingerprints)) == 1
    assert len(fingerprints[0]) == 64
    manager = ConnectionManager(tmp_path, env=None)
    manager._windows_key_acl(manager.root, allow_admin=True)
    manager._windows_key_acl(manager.root / "connection-store.key.dpapi")


def test_first_use_mkdir_race_revalidates_the_winning_account_store(tmp_path, monkeypatch):
    manager_root = tmp_path / ".account_connections"
    original_mkdir = Path.mkdir
    raced = False

    def competing_mkdir(path, *args, **kwargs):
        nonlocal raced
        if path == manager_root and not raced:
            raced = True
            original_mkdir(path, *args, **kwargs)
            raise FileExistsError("simulated simultaneous first-use winner")
        return original_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", competing_mkdir)
    manager = ConnectionManager(tmp_path, env={})
    assert raced
    assert manager.root.is_dir()
    assert not manager.root.is_symlink()
    assert manager.snapshot()["connections"] == []


@pytest.mark.skipif(os.name != "posix", reason="POSIX mode bits on a competing mkdir")
def test_first_use_mkdir_race_rejects_permissive_winning_directory(tmp_path, monkeypatch):
    manager_root = tmp_path / ".account_connections"
    original_mkdir = Path.mkdir
    raced = False

    def competing_mkdir(path, *args, **kwargs):
        nonlocal raced
        if path == manager_root and not raced:
            raced = True
            original_mkdir(path, *args, **kwargs)
            path.chmod(0o755)
            raise FileExistsError("simulated permissive simultaneous first-use winner")
        return original_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", competing_mkdir)
    with pytest.raises(ValueError, match="not private"):
        ConnectionManager(tmp_path, env={})
    assert raced


def test_nested_private_store_corruption_never_enters_public_account_status(tmp_path):
    manager = ConnectionManager(tmp_path, env={})
    manager.upsert(record())
    path = manager.root / "connections.json"
    rows = json.loads(path.read_text())
    rows["paper_one"]["readback"] = {"api_key": "PRIVATE_NESTED_MARKER"}
    path.write_text(json.dumps(rows))
    with pytest.raises(ValueError, match="account store unavailable"):
        manager.snapshot()


def test_stored_credential_references_cannot_be_rebound_to_other_secrets(tmp_path):
    manager = ConnectionManager(tmp_path, env={"OTHER_PRIVATE_SECRET": "PRIVATE_MARKER"})
    manager.upsert(record())
    path = manager.root / "connections.json"
    rows = json.loads(path.read_text())
    rows["paper_one"]["credential_refs"]["api_key"] = "OTHER_PRIVATE_SECRET"
    path.write_text(json.dumps(rows))
    with pytest.raises(ValueError, match="account store unavailable"):
        manager.snapshot()


def test_failed_configuration_save_preserves_previously_encrypted_credentials(tmp_path, monkeypatch):
    import base64
    calls = []
    def fetch(method, url, headers, payload):
        calls.append(headers)
        return {"id": "fixture-account", "status": "ACTIVE", "currency": "USD", "equity": "100", "cash": "100"}
    manager = ConnectionManager(tmp_path, env={"ICARUS_CONNECTION_STORE_KEY": base64.b64encode(b"x" * 32).decode()}, transport=fetch)
    body = record()
    body["credential_refs"] = {}
    body["credentials"] = {"api_key": "ORIGINAL_FIXTURE_KEY", "secret_key": "ORIGINAL_FIXTURE_SECRET"}
    manager.upsert(body)
    replacement = {**body, "credentials": {"api_key": "REPLACEMENT_FIXTURE_KEY", "secret_key": "REPLACEMENT_FIXTURE_SECRET"}}
    with monkeypatch.context() as patch:
        patch.setattr(manager, "_save", lambda: (_ for _ in ()).throw(OSError("fixture save failure")))
        with pytest.raises(OSError):
            manager.upsert(replacement)
    assert manager.connect("paper_one")["status"] == "CONNECTED_READ_ONLY"
    assert calls[0]["APCA-API-KEY-ID"] == "ORIGINAL_FIXTURE_KEY"


def test_failed_initial_configuration_save_leaves_no_orphan_secret(tmp_path, monkeypatch):
    import base64
    manager = ConnectionManager(tmp_path, env={"ICARUS_CONNECTION_STORE_KEY": base64.b64encode(b"x" * 32).decode()})
    body = record()
    body["credential_refs"] = {}
    body["credentials"] = {"api_key": "FIXTURE_KEY", "secret_key": "FIXTURE_SECRET"}
    monkeypatch.setattr(manager, "_save", lambda: (_ for _ in ()).throw(OSError("fixture save failure")))
    with pytest.raises(OSError):
        manager.upsert(body)
    assert not list(manager.root.glob("*.enc"))
    assert manager.snapshot()["connections"] == []


def test_interrupted_secret_rotation_preserves_committed_credentials_after_restart(tmp_path, monkeypatch):
    import base64
    env = {"ICARUS_CONNECTION_STORE_KEY": base64.b64encode(b"x" * 32).decode()}
    seen = []
    def fetch(method, url, headers, payload):
        seen.append(headers["APCA-API-KEY-ID"])
        return dict(id="one", status="ACTIVE", equity="10", cash="10", currency="USD")
    manager = ConnectionManager(tmp_path, env=env)
    body = dict(record(), credential_refs={}, credentials={"api_key": "COMMITTED", "secret_key": "ORIGINAL"})
    manager.upsert(body)
    with monkeypatch.context() as patch:
        patch.setattr(manager, "_save", lambda: (_ for _ in ()).throw(KeyboardInterrupt()))
        with pytest.raises(KeyboardInterrupt):
            manager.upsert(dict(body, credentials={"api_key": "UNCOMMITTED", "secret_key": "NEW"}))
    restarted = ConnectionManager(tmp_path, env=env, transport=fetch)
    assert restarted.connect("paper_one")["status"] == "CONNECTED_READ_ONLY"
    assert seen == ["COMMITTED"]
    assert "secret_ref" not in restarted.snapshot()["connections"][0]


@pytest.mark.parametrize("changes", [
    {"status": "CONNECTED_READ_ONLY", "last_read_at": 1000},
    {"environment": "funded"},
])
def test_inconsistent_stored_connection_state_is_rejected(tmp_path, changes):
    manager = ConnectionManager(tmp_path)
    manager.upsert(record())
    path = manager.root / "connections.json"
    rows = json.loads(path.read_text())
    rows["paper_one"].update(changes)
    path.write_text(json.dumps(rows))
    with pytest.raises(ValueError): manager.snapshot()


@pytest.mark.parametrize("quantity,positions", [(0.25, {}), (1, {"MNQ": 0.5})])
def test_fractional_contract_quantities_never_pass_preflight(quantity, positions):
    result = evaluate_rules(policy(), dict(state(), positions=positions),
        {"connection_id": "paper_one", "symbol": "MNQ", "quantity": quantity}, now=1000)
    assert result["new_intent_allowed"] is False


def record(**changes):
    return dict(id="paper_one", alias="Paper one", platform="alpaca_paper",
                environment="paper", firm="independent", program="paper",
                credential_refs={"api_key": "ALPACA_API_KEY", "secret_key": "ALPACA_SECRET_KEY"}, **changes)


def projectx_record():
    import hashlib
    return dict(id="topstep_one", alias="Topstep evaluation", platform="projectx_topstep",
        environment="evaluation", firm="Topstep", program="unverified-program",
        account_selector=hashlib.sha256(b"projectx_topstep:123").hexdigest(),
        credential_refs={"api_key": "PROJECTX_API_KEY", "username": "PROJECTX_USERNAME"})


def test_projectx_login_and_explicit_account_readback_never_submit_orders(tmp_path):
    calls = []
    def transport(method, url, headers, payload):
        calls.append((method, url, headers, payload))
        if url.endswith("/Auth/loginKey"):
            return {"success": True, "errorCode": 0, "token": "PRIVATE_SESSION"}
        return {"success": True, "errorCode": 0, "accounts": [
            {"id": 999, "name": "DO_NOT_PICK_FIRST", "balance": 9999, "canTrade": True, "isVisible": True},
            {"id": 123, "name": "PRIVATE_ACCOUNT_NAME", "balance": 123.45, "canTrade": False, "isVisible": True}]}
    manager = ConnectionManager(tmp_path, env={"PROJECTX_API_KEY": "API_PRIVATE", "PROJECTX_USERNAME": "USER_PRIVATE"}, transport=transport, clock=lambda: 1000)
    manager.upsert(projectx_record())
    result = manager.connect("topstep_one")
    assert result["status"] == "CONNECTED_READ_ONLY"
    assert result["readback"]["balance"] == 123.45
    assert result["readback"]["currency"] is None
    assert result["readback"]["trading_blocked"] is True
    assert result["execution_authorized"] is False and result["new_intents_blocked"] is True
    assert [row[0:2] for row in calls] == [("POST", "https://api.topstepx.com/api/Auth/loginKey"), ("POST", "https://api.topstepx.com/api/Account/search")]
    assert calls[0][3] == {"userName": "USER_PRIVATE", "apiKey": "API_PRIVATE"}
    assert calls[1][3] == {"onlyActiveAccounts": True}
    assert calls[1][2]["Authorization"] == "Bearer PRIVATE_SESSION"
    manager.connect("topstep_one")
    assert len(calls) == 3  # Session token reused; only account search repeated.
    public = json.dumps(manager.snapshot())
    assert all(value not in public for value in ("API_PRIVATE", "USER_PRIVATE", "PRIVATE_SESSION", "PRIVATE_ACCOUNT_NAME", "DO_NOT_PICK_FIRST"))
    assert all(b"PRIVATE_SESSION" not in p.read_bytes() for p in manager.root.rglob("*") if p.is_file())


@pytest.mark.parametrize("code,status", [(9, "SUBSCRIPTION_REQUIRED"), (7, "AGREEMENTS_REQUIRED"), (3, "AUTHENTICATION_FAILED"), (10, "API_ACCESS_DISABLED")])
def test_projectx_http_success_does_not_override_denial_or_buy_access(tmp_path, code, status):
    calls = []
    def transport(*args):
        calls.append(args)
        return {"success": False, "errorCode": code, "errorMessage": "PRIVATE_DETAIL"}
    manager = ConnectionManager(tmp_path, env={"PROJECTX_API_KEY": "key", "PROJECTX_USERNAME": "user"}, transport=transport)
    manager.upsert(projectx_record())
    result = manager.connect("topstep_one")
    assert result["status"] == status and result["readback"] is None
    assert len(calls) == 1 and "PRIVATE_DETAIL" not in json.dumps(result)


@pytest.mark.parametrize("change", [{"account_selector": None}, {"account_selector": "123"}, {"environment": "funded"}, {"firm": "another-firm"}])
def test_projectx_requires_exact_account_and_supported_firm_environment(tmp_path, change):
    manager = ConnectionManager(tmp_path, env={}, transport=lambda *a: pytest.fail("no transport"))
    with pytest.raises(ValueError): manager.upsert(dict(projectx_record(), **change))


def test_projectx_never_selects_an_unmatched_or_invisible_account(tmp_path):
    def transport(method, url, headers, payload):
        if url.endswith("loginKey"): return {"success": True, "errorCode": 0, "token": "token"}
        return {"success": True, "errorCode": 0, "accounts": [{"id": 456, "balance": 1, "isVisible": True, "canTrade": True}]}
    manager = ConnectionManager(tmp_path, env={"PROJECTX_API_KEY": "key", "PROJECTX_USERNAME": "user"}, transport=transport)
    manager.upsert(projectx_record())
    assert manager.connect("topstep_one")["status"] == "READBACK_FAILED"


@pytest.mark.parametrize("change", [{"isVisible": False}, {"canTrade": "true"}, {"balance": "nan"}, {"id": True}])
def test_projectx_invalid_selected_account_cannot_establish_readback(tmp_path, change):
    account = dict(id=123, balance=100, isVisible=True, canTrade=True)
    account.update(change)
    def transport(method, url, headers, payload):
        if url.endswith("loginKey"): return {"success": True, "errorCode": 0, "token": "token"}
        return {"success": True, "errorCode": 0, "accounts": [account]}
    manager = ConnectionManager(tmp_path, env={"PROJECTX_API_KEY": "key", "PROJECTX_USERNAME": "user"}, transport=transport)
    manager.upsert(projectx_record())
    assert manager.connect("topstep_one")["status"] == "READBACK_FAILED"


def test_projectx_session_expiry_reauthenticates_without_persisting_token(tmp_path):
    now, methods = [1000], []
    def transport(method, url, headers, payload):
        methods.append(url)
        if url.endswith("loginKey"): return {"success": True, "errorCode": 0, "token": "token"}
        return {"success": True, "errorCode": 0, "accounts": [dict(id=123, balance=100, isVisible=True, canTrade=True)]}
    manager = ConnectionManager(tmp_path, env={"PROJECTX_API_KEY": "key", "PROJECTX_USERNAME": "user"}, transport=transport, clock=lambda: now[0])
    manager.upsert(projectx_record())
    manager.connect("topstep_one")
    now[0] += 86400
    assert manager.connect("topstep_one")["status"] == "CONNECTED_READ_ONLY"
    assert sum(url.endswith("loginKey") for url in methods) == 2


def test_projectx_order_and_enrollment_operations_are_not_transport_capabilities():
    from icarus_engine.account_connections import _transport
    for path in ("/api/Order/place", "/api/Order/cancel", "/api/Position/closeContract", "/api/Subscription/create"):
        with pytest.raises(ValueError): _transport("POST", "https://api.topstepx.com" + path, {}, {})


def test_projectx_missing_keys_do_not_trigger_login_or_subscription(tmp_path):
    manager = ConnectionManager(tmp_path, env={}, transport=lambda *a: pytest.fail("no account keys"))
    manager.upsert(projectx_record())
    assert manager.connect("topstep_one")["status"] == "MISSING_CREDENTIALS"


def test_configuration_is_not_connection_and_secrets_never_enter_metadata(tmp_path):
    env = {"ALPACA_API_KEY": "PRIVATE_KEY", "ALPACA_SECRET_KEY": "PRIVATE_SECRET"}
    m = ConnectionManager(tmp_path, env=env, transport=lambda *a: pytest.fail("no implicit request"))
    first = m.upsert(record())
    assert first["status"] == "CONFIGURED"
    assert first["execution_authorized"] is False
    assert m.upsert(record())["revision"] == first["revision"]
    public = json.dumps(m.snapshot())
    assert "PRIVATE_KEY" not in public and "PRIVATE_SECRET" not in public
    assert not any("PRIVATE_" in p.read_text() for p in tmp_path.rglob("*.json"))


def test_actual_readback_is_required_and_account_identifiers_are_masked(tmp_path):
    calls = []
    def fetch(method, url, headers, payload):
        calls.append((method, url, headers, payload))
        return {"id": "FULL_ACCOUNT_IDENTIFIER", "status": "ACTIVE", "currency": "USD",
                "equity": "101.25", "cash": "98", "trading_blocked": False}
    m = ConnectionManager(tmp_path, env={"ALPACA_API_KEY": "key", "ALPACA_SECRET_KEY": "secret"}, transport=fetch, clock=lambda: 1000)
    m.upsert(record())
    result = m.connect("paper_one")
    assert result["status"] == "CONNECTED_READ_ONLY"
    assert result["readback"]["equity"] == 101.25
    assert result["execution_authorized"] is False
    assert "FULL_ACCOUNT_IDENTIFIER" not in json.dumps(result)
    assert calls[0][0:2] == ("GET", "https://paper-api.alpaca.markets/v2/account")
    assert calls[0][3] is None
    assert "FULL_ACCOUNT_IDENTIFIER" not in "".join(p.read_text() for p in tmp_path.rglob("*.json"))


def test_missing_credentials_and_unsupported_platform_make_no_requests(tmp_path):
    m = ConnectionManager(tmp_path, env={}, transport=lambda *a: pytest.fail("must not request"))
    m.upsert(record())
    assert m.connect("paper_one")["status"] == "MISSING_CREDENTIALS"
    m.upsert(dict(record(), id="other", platform="rithmic", credential_refs={}))
    assert m.connect("other")["status"] == "UNSUPPORTED"


@pytest.mark.parametrize("changes", [{"url": "https://attacker.example"}, {"environment": "live"},
    {"id": "../secret"}, {"credential_refs": {"api_key": "PATH"}},
    {"credential_refs": {"api_key": "ALPACA_SECRET_KEY"}}, {"alias": "x" * 201}])
def test_invalid_configuration_cannot_change_hosts_or_secret_sources(tmp_path, changes):
    m = ConnectionManager(tmp_path)
    with pytest.raises(ValueError):
        m.upsert(dict(record(), **changes))


def test_errors_never_echo_transport_tokens_or_old_balances(tmp_path):
    def fail(*args): raise RuntimeError("PRIVATE_PROVIDER_TOKEN")
    m = ConnectionManager(tmp_path, env={"ALPACA_API_KEY": "key", "ALPACA_SECRET_KEY": "secret"}, transport=fail)
    m.upsert(record())
    result = m.connect("paper_one")
    assert result["status"] == "READBACK_FAILED"
    assert result["readback"] is None
    assert "PRIVATE_PROVIDER_TOKEN" not in json.dumps(result)


def test_connection_state_is_account_scoped_and_expires(tmp_path):
    now = [1000]
    m = ConnectionManager(tmp_path, env={"ALPACA_API_KEY": "key", "ALPACA_SECRET_KEY": "secret"},
        clock=lambda: now[0], transport=lambda *a: {"id": "one", "status": "ACTIVE", "equity": "10", "cash": "10", "currency": "USD"})
    m.upsert(record())
    m.upsert(dict(record(), id="paper_two"))
    m.connect("paper_one")
    rows = {r["id"]: r for r in m.snapshot()["connections"]}
    assert rows["paper_two"]["status"] == "CONFIGURED"
    now[0] += 61
    assert m.snapshot()["connections"][0]["status"] == "STALE_READBACK"


def test_switching_external_account_rejects_rebinding(tmp_path):
    accounts = iter(("one", "two"))
    m = ConnectionManager(tmp_path, env={"ALPACA_API_KEY": "key", "ALPACA_SECRET_KEY": "secret"},
        transport=lambda *a: {"id": next(accounts), "status": "ACTIVE", "equity": "10", "cash": "10", "currency": "USD"})
    m.upsert(record())
    assert m.connect("paper_one")["status"] == "CONNECTED_READ_ONLY"
    assert m.connect("paper_one")["status"] == "ACCOUNT_IDENTITY_MISMATCH"


def test_duplicate_external_account_cannot_be_connected_twice(tmp_path):
    m = ConnectionManager(tmp_path, env={"ALPACA_API_KEY": "key", "ALPACA_SECRET_KEY": "secret"},
        transport=lambda *a: {"id": "same-account", "status": "ACTIVE", "equity": "10", "cash": "10", "currency": "USD"})
    m.upsert(record())
    m.upsert(dict(record(), id="paper_two"))
    assert m.connect("paper_one")["status"] == "CONNECTED_READ_ONLY"
    duplicate = m.connect("paper_two")
    assert duplicate["status"] == "DUPLICATE_ACCOUNT"
    assert duplicate["readback"] is None


def test_tampered_local_metadata_never_becomes_a_secret_status_response(tmp_path):
    m = ConnectionManager(tmp_path)
    m.upsert(record())
    path = tmp_path / ".account_connections" / "connections.json"
    saved = json.loads(path.read_text())
    saved["paper_one"]["credentials"] = {"secret": "LEAK_MARKER"}
    path.write_text(json.dumps(saved))
    with pytest.raises(ValueError): m.snapshot()


@pytest.mark.parametrize("field,value", [("equity", "nan"), ("cash", True), ("currency", "SECRET_DATA"), ("id", "")])
def test_invalid_account_response_never_establishes_connection(tmp_path, field, value):
    response = dict(id="one", status="ACTIVE", equity="10", cash="10", currency="USD")
    response[field] = value
    m = ConnectionManager(tmp_path, env={"ALPACA_API_KEY": "key", "ALPACA_SECRET_KEY": "secret"}, transport=lambda *a: response)
    m.upsert(record())
    assert m.connect("paper_one")["status"] == "READBACK_FAILED"


def test_direct_transport_has_no_order_or_host_override_surface():
    from icarus_engine.account_connections import _transport
    for method, url in [("POST", "https://paper-api.alpaca.markets/v2/orders"), ("GET", "https://attacker.example/v2/account")]:
        with pytest.raises(ValueError): _transport(method, url, {}, None)


def test_stale_readback_survives_reload_as_stale_not_new_connection(tmp_path):
    m = ConnectionManager(tmp_path, env={"ALPACA_API_KEY": "key", "ALPACA_SECRET_KEY": "secret"}, clock=lambda: 1000,
        transport=lambda *a: dict(id="one", status="ACTIVE", equity="10", cash="10", currency="USD"))
    m.upsert(record())
    m.connect("paper_one")
    assert ConnectionManager(tmp_path, clock=lambda: 1061).snapshot()["connections"][0]["status"] == "STALE_READBACK"


def test_ui_uses_ephemeral_bearer_for_authenticated_gets():
    from pathlib import Path
    script = Path(__file__).parents[1] / "icarus_engine" / "connections-ui.js"
    text = script.read_text()
    assert "innerHTML" not in text and "localStorage" not in text and "sessionStorage" not in text
    assert "request('/api/account-connections', {headers: auth()})" in text


def test_plaintext_owner_credentials_require_secure_key_and_never_persist(tmp_path):
    m = ConnectionManager(tmp_path, env={})
    body = dict(record(), credential_refs={}, credentials={"api_key": "OWNER_PRIVATE", "secret_key": "OWNER_SECRET"})
    with pytest.raises(ValueError): m.upsert(body)
    assert not list(tmp_path.rglob("*.enc"))
    assert "OWNER_PRIVATE" not in json.dumps(m.snapshot())


def test_encrypted_owner_credentials_roundtrip_without_plaintext_files(tmp_path):
    pytest.importorskip("cryptography")
    import base64
    env = {"ICARUS_CONNECTION_STORE_KEY": base64.b64encode(b"k" * 32).decode()}
    seen = []
    def fetch(method, url, headers, payload):
        seen.append(headers["APCA-API-KEY-ID"])
        return {"id": "one", "status": "ACTIVE", "equity": "10", "cash": "10", "currency": "USD"}
    m = ConnectionManager(tmp_path, env=env, transport=fetch)
    m.upsert(dict(record(), credential_refs={}, credentials={"api_key": "OWNER_PRIVATE", "secret_key": "OWNER_SECRET"}))
    assert m.connect("paper_one")["status"] == "CONNECTED_READ_ONLY"
    assert seen == ["OWNER_PRIVATE"]
    assert all(b"OWNER_PRIVATE" not in p.read_bytes() for p in tmp_path.rglob("*") if p.is_file())
    # Windows mode bits do not attest file ACLs; keep encryption and redaction
    # coverage above active on every platform. ACL privacy is not claimed here.
    import os
    if os.name == "posix":
        assert all(p.stat().st_mode & 0o077 == 0 for p in tmp_path.rglob("*") if p.is_file())


def policy():
    return {"status": "VERIFIED", "verified_at": 900, "expires_at": 2000,
        "sources": ["https://official.example/faq"], "unsupported_clauses": [], "unknown_clauses": [],
        "connection_id": "paper_one", "quantity_basis": "weighted_contracts",
        "daily_loss_limit": 100, "drawdown_limit": 200, "max_contracts": 5,
        "allowed_assets": ["MNQ"], "contract_weights": {"MNQ": 1},
        "session_timezone": "UTC", "session_weekdays": [3], "session_start": "00:00", "session_end": "23:59",
        "news_before_seconds": 60, "news_after_seconds": 60, "consistency_max_ratio": .5,
        "faq_coverage_complete": True, "loss_basis": "realized_plus_unrealized_after_fees",
        "drawdown_basis": "intraday_high_water_equity"}


def state():
    return {"connection_id": "paper_one", "observed_at": 1000, "daily_realized": 0, "unrealized": 0,
        "fees": 0, "equity": 1000, "high_water_equity": 1000, "positions": {},
        "news_coverage_from": 900, "news_coverage_until": 1100, "news_events": [],
        "best_day_profit": 0, "total_profit": 0}


def test_unknown_bundled_firm_rules_block_all_new_intents(tmp_path):
    m = ConnectionManager(tmp_path)
    assert m.snapshot()["rules"]
    assert all(r["status"] == "UNVERIFIED" for r in m.snapshot()["rules"])
    for r in m.snapshot()["rules"]:
        assert evaluate_rules(r, {}, {}, now=1000)["new_intent_allowed"] is False


def test_complete_fresh_policy_allows_only_a_paper_preflight():
    result = evaluate_rules(policy(), state(), {"connection_id": "paper_one", "symbol": "MNQ", "quantity": 5}, now=1000)
    assert result["new_intent_allowed"] is True
    assert result["execution_authorized"] is False


@pytest.mark.parametrize("update,reason", [({"daily_realized": -100}, "DAILY_LOSS_LIMIT"),
    ({"equity": 800}, "DRAWDOWN_LIMIT"), ({"observed_at": 939}, "STALE_ACCOUNT_STATE"),
    ({"fees": float("nan")}, "INVALID_ACCOUNT_STATE"), ({"connection_id": "other"}, "ACCOUNT_SCOPE_MISMATCH"),
    ({"news_events": [1000]}, "NEWS_RESTRICTION"), ({"news_coverage_until": 1001}, "UNKNOWN_NEWS_COVERAGE"),
    ({"best_day_profit": 60, "total_profit": 100}, "CONSISTENCY_LIMIT")])
def test_policy_boundaries_fail_closed(update, reason):
    result = evaluate_rules(policy(), dict(state(), **update), {"connection_id": "paper_one", "symbol": "MNQ", "quantity": 1}, now=1000)
    assert result["new_intent_allowed"] is False and reason in result["blockers"]


@pytest.mark.parametrize("update", [{"status": "UNVERIFIED"}, {"expires_at": 999}, {"verified_at": 1001},
    {"unknown_clauses": ["payout"]}, {"unsupported_clauses": ["overnight"]}, {"faq_coverage_complete": False},
    {"drawdown_basis": "guessed"}, {"max_contracts": True}, {"sources": []}])
def test_missing_stale_or_unsupported_policy_never_grants_a_pass(update):
    assert evaluate_rules(dict(policy(), **update), state(), {"connection_id": "paper_one", "symbol": "MNQ", "quantity": 1}, now=1000)["new_intent_allowed"] is False


def test_projectx_rotating_resolved_credentials_cannot_reuse_previous_users_session(tmp_path):
    env = {'PROJECTX_API_KEY': 'OLD_FIXTURE_KEY', 'PROJECTX_USERNAME': 'old-user'}
    calls = []
    def transport(method, url, headers, payload):
        calls.append((url, headers, payload))
        if url.endswith('loginKey'):
            if payload['userName'] != 'old-user':
                return dict(success=False, errorCode=3)
            return dict(success=True, errorCode=0, token='OLD_FIXTURE_SESSION')
        return dict(success=True, errorCode=0, accounts=[dict(id=123, balance=100, isVisible=True, canTrade=False)])
    manager = ConnectionManager(tmp_path, env=env, transport=transport, clock=lambda: 1000)
    manager.upsert(projectx_record())
    assert manager.connect('topstep_one')['status'] == 'CONNECTED_READ_ONLY'
    env.update(PROJECTX_API_KEY='NEW_FIXTURE_KEY', PROJECTX_USERNAME='new-user')
    result = manager.connect('topstep_one')
    assert result['status'] == 'AUTHENTICATION_FAILED'
    assert result['readback'] is None
    assert sum(url.endswith('loginKey') for url, _, _ in calls) == 2
    assert len(calls) == 3  # Failed replacement authentication must not search accounts.
    assert manager._tokens == {}


def test_projectx_missing_credentials_clear_session_before_restoring_same_pair(tmp_path):
    env = {'PROJECTX_API_KEY': 'FIXTURE_KEY', 'PROJECTX_USERNAME': 'fixture-user'}
    calls = []
    def transport(method, url, headers, payload):
        calls.append(url)
        if url.endswith('loginKey'):
            return dict(success=True, errorCode=0, token='FIXTURE_SESSION')
        return dict(success=True, errorCode=0, accounts=[dict(id=123, balance=100, isVisible=True, canTrade=False)])
    manager = ConnectionManager(tmp_path, env=env, transport=transport, clock=lambda: 1000)
    manager.upsert(projectx_record())
    manager.connect('topstep_one')
    env.pop('PROJECTX_API_KEY')
    assert manager.connect('topstep_one')['status'] == 'MISSING_CREDENTIALS'
    assert manager._tokens == {}
    env['PROJECTX_API_KEY'] = 'FIXTURE_KEY'
    assert manager.connect('topstep_one')['status'] == 'CONNECTED_READ_ONLY'
    assert sum(url.endswith('loginKey') for url in calls) == 2


def test_projectx_successful_configuration_revision_invalidates_session_immediately(tmp_path):
    def transport(method, url, headers, payload):
        if url.endswith('loginKey'):
            return dict(success=True, errorCode=0, token='FIXTURE_SESSION')
        return dict(success=True, errorCode=0, accounts=[dict(id=123, balance=100, isVisible=True, canTrade=False)])
    manager = ConnectionManager(tmp_path, env={'PROJECTX_API_KEY': 'key', 'PROJECTX_USERNAME': 'user'}, transport=transport)
    manager.upsert(projectx_record())
    manager.connect('topstep_one')
    assert manager._tokens
    manager.upsert(dict(projectx_record(), alias='Updated display label'))
    assert manager._tokens == {}


def test_projectx_credential_digest_is_ephemeral_and_each_key_change_reauthenticates(tmp_path):
    import hashlib
    from icarus_engine.account_connections import _json
    env = {'PROJECTX_API_KEY': 'PRIVATE_FIXTURE_KEY', 'PROJECTX_USERNAME': 'private-fixture-user'}
    calls = []
    def transport(method, url, headers, payload):
        calls.append((url, payload))
        if url.endswith('loginKey'):
            return dict(success=True, errorCode=0, token='PRIVATE_FIXTURE_SESSION')
        return dict(success=True, errorCode=0, accounts=[dict(id=123, balance=100, isVisible=True, canTrade=False)])
    manager = ConnectionManager(tmp_path, env=env, transport=transport)
    manager.upsert(projectx_record())
    manager.connect('topstep_one')
    digest = hashlib.sha256(_json({'api_key': env['PROJECTX_API_KEY'], 'username': env['PROJECTX_USERNAME']})).hexdigest()
    env['PROJECTX_API_KEY'] = 'ROTATED_PRIVATE_FIXTURE_KEY'
    assert manager.connect('topstep_one')['status'] == 'CONNECTED_READ_ONLY'
    assert sum(url.endswith('loginKey') for url, _ in calls) == 2
    current_digest = hashlib.sha256(_json({'api_key': env['PROJECTX_API_KEY'], 'username': env['PROJECTX_USERNAME']})).hexdigest()
    public = json.dumps(manager.snapshot())
    persisted = b''.join(path.read_bytes() for path in manager.root.rglob('*') if path.is_file())
    for value in (digest, current_digest, 'PRIVATE_FIXTURE_KEY', 'private-fixture-user', 'PRIVATE_FIXTURE_SESSION'):
        assert value not in public and value.encode() not in persisted


def test_eight_prop_firms_have_free_local_inventory_all_documented_types_and_no_execution(tmp_path):
    manager = ConnectionManager(tmp_path, env={}, transport=lambda *args: pytest.fail('No remote calls for local records'))
    snapshot = manager.snapshot()
    assert len(snapshot['firms']) == 8
    assert {firm['id'] for firm in snapshot['firms']} == {'apex','lucid','myfundedfutures','goat','tradeify','takeprofittrader','earn2trade','bulenox'}
    for firm in snapshot['firms']:
        assert firm['local_integration_cost_usd'] == 0
        assert firm['free_account_or_api_verified'] is False
        assert firm['execution_authorized'] is False
        assert firm['account_types'] and firm['source_review']
        for program in firm['account_types']:
            assert program['stages'] and program['source_refs']
    for i, firm in enumerate(snapshot['firms']):
        program = firm['account_types'][0]
        record = manager.upsert(dict(id=f'firm_{i}', alias=firm['name'], platform='manual_inventory',
            environment='evaluation', firm=firm['name'], program=program['name'], credential_refs={}))
        assert record['status'] == 'INVENTORY_ONLY'
        assert manager.connect(record['id'])['status'] == 'INVENTORY_ONLY'
        assert record['readback'] is None and record['new_intents_blocked'] is True
    assert all(row['readback'] is None for row in ConnectionManager(tmp_path, env={}).snapshot()['connections'])
    assert next(p for p in snapshot['platforms'] if p['id'] == 'projectx_topstep')['configuration_phase'] == 'LATER'


def test_projectx_rejected_cached_session_is_evicted_before_retry(tmp_path):
    calls = []
    reject = [False]
    def transport(method, url, headers, payload):
        calls.append(url)
        if url.endswith('loginKey'):
            return dict(success=True,errorCode=0,token='FIXTURE_TOKEN')
        if reject[0]:
            return dict(success=False,errorCode=3)
        return dict(success=True,errorCode=0,accounts=[dict(id=123,balance=100,isVisible=True,canTrade=False)])
    manager = ConnectionManager(tmp_path,env={'PROJECTX_API_KEY':'key','PROJECTX_USERNAME':'user'},transport=transport)
    manager.upsert(projectx_record())
    manager.connect('topstep_one')
    reject[0] = True
    assert manager.connect('topstep_one')['status'] == 'AUTHENTICATION_FAILED'
    assert manager._tokens == {}
    reject[0] = False
    assert manager.connect('topstep_one')['status'] == 'CONNECTED_READ_ONLY'
    assert sum(url.endswith('loginKey') for url in calls) == 2


@pytest.mark.skipif(os.name != "posix", reason="POSIX account-store ownership validation")
def test_existing_account_store_must_be_owned_by_current_user(tmp_path, monkeypatch):
    root = tmp_path / ".account_connections"
    root.mkdir(mode=0o700)
    original_stat = Path.stat

    def wrong_store_owner(path, *args, **kwargs):
        info = original_stat(path, *args, **kwargs)
        if path != root:
            return info
        fields = list(info)
        fields[4] = info.st_uid + 1
        return os.stat_result(fields)

    monkeypatch.setattr(Path, "stat", wrong_store_owner)
    with pytest.raises(ValueError, match="account store directory is not private"):
        ConnectionManager(tmp_path, env={})


@pytest.mark.parametrize("kind", ["regular", "dangling"])
def test_orphaned_readback_sidecar_blocks_key_recreation(monkeypatch, tmp_path, kind):
    from contextlib import nullcontext

    manager = ConnectionManager(tmp_path, env={})
    database = tmp_path / "mffu-lifecycle-readback.sqlite3"
    sidecar = Path(str(database) + "-wal")
    outside = tmp_path.parent / f"{tmp_path.name}-orphan-target"
    sentinel = b"preserve-orphan-sidecar"
    if kind == "regular":
        sidecar.write_bytes(sentinel)
        sidecar.chmod(0o600)
    else:
        try:
            sidecar.symlink_to(outside)
        except OSError as exc:
            pytest.skip(f"dangling symlink creation is unavailable: {type(exc).__name__}")

    key_path = manager.root / "connection-store.key.dpapi"
    markers = manager._dpapi_key_provision_markers()
    called = []
    monkeypatch.setattr(manager, "_windows_key_file_lock", lambda _: nullcontext())
    monkeypatch.setattr(manager, "_windows_key_acl", lambda *args, **kwargs: None)
    monkeypatch.setattr(manager, "_windows_dpapi_key_locked", lambda _: called.append(True))
    with pytest.raises(ValueError, match="orphaned"):
        manager._windows_dpapi_key()
    assert called == []
    assert not key_path.exists()
    assert all(not marker.exists() for marker in markers)
    if kind == "regular":
        assert sidecar.read_bytes() == sentinel
    else:
        assert sidecar.is_symlink()
        assert not outside.exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX account-store base-path validation")
def test_posix_account_store_rejects_symlinked_base_before_redirected_creation(tmp_path):
    target = tmp_path / "outside-account-store-target"
    target.mkdir()
    base = tmp_path / "account-base-link"
    try:
        base.symlink_to(target, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"directory symlink creation is unavailable: {type(exc).__name__}")
    with pytest.raises(ValueError, match="reparse path"):
        ConnectionManager(base, env={})
    assert list(target.iterdir()) == []
    assert not (target / ".account_connections").exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX account-store parent permissions")
def test_posix_account_store_rejects_group_world_writable_parent_before_creation(tmp_path):
    parent = tmp_path / "unsafe-store-parent"
    base = parent / "base"
    parent.mkdir(mode=0o700)
    base.mkdir(mode=0o700)
    parent.chmod(0o777)
    try:
        with pytest.raises(ValueError, match="parent is writable"):
            ConnectionManager(base, env={})
        assert not (base / ".account_connections").exists()
    finally:
        parent.chmod(0o700)


@pytest.mark.skipif(os.name != "posix", reason="POSIX account-store parent ownership")
def test_posix_account_store_rejects_wrong_owner_base_before_store_creation(tmp_path, monkeypatch):
    base = tmp_path / "wrong-owner-account-base"
    base.mkdir(mode=0o700)
    owner = base.stat().st_uid
    monkeypatch.setattr(os, "geteuid", lambda: owner + 1)
    with pytest.raises(ValueError, match="base directory is not privately owned"):
        ConnectionManager(base, env={})
    assert not (base / ".account_connections").exists()
