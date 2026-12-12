"""Private, bounded MFFU account lifecycle receipts; not a trading ledger.

Only validated readback events are written. Never store pairing/session tokens
or restore account freshness, position state, or execution authority.
"""
from __future__ import annotations

from contextlib import ExitStack, closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import threading
import weakref


_posix_locks = weakref.WeakValueDictionary()
_posix_locks_guard = threading.Lock()


class ReadbackStorageError(RuntimeError):
    """Receipt could not be committed; never acknowledge the event."""


class ReadbackJournal:
    def __init__(self, root, *, max_records=100000):
        if type(max_records) is not int or max_records < 1:
            raise ValueError("invalid readback capacity")
        self.path = Path(root) / "mffu-lifecycle-readback.sqlite3"
        self.max_records = max_records
        if os.name == "posix":
            with _posix_locks_guard:
                self._secure_path_lock = _posix_locks.setdefault(os.path.abspath(self.path), threading.RLock())
        else:
            self._secure_path_lock = threading.RLock()

    def _validate_posix_parent(self):
        root = self.path.parent.absolute()
        components = [root, *root.parents]
        for component in reversed(components):
            try:
                info = component.lstat()
            except OSError as exc:
                raise ReadbackStorageError("readback journal parent is unavailable") from exc
            if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
                raise ReadbackStorageError("readback journal parent contains a reparse path")
        root_info = root.lstat()
        if root_info.st_uid != os.geteuid() or root_info.st_mode & 0o022:
            raise ReadbackStorageError("readback journal parent is not privately owned")
        # sqlite3 opens databases by path and does not accept an anchored
        # directory handle. This rejects existing reparse ancestors and
        # rechecks before writes, but cannot prevent a same-user concurrent
        # ancestor rename between validation and SQLite's pathname open.

    @staticmethod
    def _secure_posix_file(path):
        # Closing even an unrelated descriptor can drop this process's SQLite
        # locks on the inode. Inspect existing files without opening them.
        path = Path(path)
        try:
            info = path.lstat()
        except OSError as exc:
            raise ReadbackStorageError("readback journal file is unavailable") from exc
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
            raise ReadbackStorageError("readback journal file is not a regular file")
        if info.st_uid != os.geteuid():
            raise ReadbackStorageError("readback journal file owner is not the current user")
        if info.st_nlink != 1:
            raise ReadbackStorageError("readback journal file must have a single link")
        if info.st_mode & 0o077:
            raise ReadbackStorageError("readback journal file is not private")

    @staticmethod
    def _create_posix_database(path):
        flags = os.O_RDWR | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
        if not hasattr(os, "O_NOFOLLOW"):
            raise ReadbackStorageError("readback journal no-follow file creation is unavailable")
        try:
            fd = os.open(path, flags | os.O_NOFOLLOW, 0o600)
            try:
                info = os.fstat(fd)
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.geteuid():
                    raise ReadbackStorageError("readback journal file is not privately owned")
                os.fchmod(fd, 0o600)
            finally:
                os.close(fd)
        except FileExistsError:
            ReadbackJournal._secure_posix_file(path)
        except OSError as exc:
            raise ReadbackStorageError("readback journal database cannot be created safely") from exc

    @contextmanager
    def _windows_secure_paths(self):
        if os.name != "nt":
            with self._secure_path_lock:
                self._validate_posix_parent()
                if os.path.lexists(self.path):
                    self._secure_posix_file(self.path)
                else:
                    self._create_posix_database(self.path)
                sidecars = {}
                for suffix in ("-wal", "-shm", "-journal"):
                    sidecar = Path(str(self.path) + suffix)
                    sidecars[sidecar] = os.path.lexists(sidecar)
                    if sidecars[sidecar]:
                        self._secure_posix_file(sidecar)
                yield sidecars
            return
        with self._secure_path_lock:
            from .account_connections import ConnectionManager
            root = self.path.parent.absolute()
            lock_path = self.path.with_name(self.path.name + ".secure.lock")
            try:
                ConnectionManager._windows_key_acl(root, allow_admin=True)
                if not root.is_dir():
                    raise ReadbackStorageError("readback journal parent directory is unavailable")
                if os.path.lexists(lock_path):
                    ConnectionManager._windows_key_acl(lock_path)
            except ValueError as exc:
                raise ReadbackStorageError("readback journal parent security is unavailable") from exc
            with ExitStack() as stack:
                try:
                    stack.enter_context(ConnectionManager._windows_key_file_lock(lock_path))
                except ValueError as exc:
                    raise ReadbackStorageError("readback journal security lock is unavailable") from exc
                try:
                    ConnectionManager._windows_key_acl(root, allow_admin=True)
                except ValueError as exc:
                    raise ReadbackStorageError("readback journal parent security is unavailable") from exc
                if os.path.lexists(self.path):
                    try:
                        ConnectionManager._windows_key_acl(self.path)
                    except ValueError as exc:
                        raise ReadbackStorageError("readback journal security is unavailable") from exc
                else:
                    fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
                    os.close(fd)
                    try:
                        try:
                            ConnectionManager._windows_key_acl(self.path, set_restrictive=True)
                        except ValueError as exc:
                            raise ReadbackStorageError("readback journal security is unavailable") from exc
                    except Exception:
                        self.path.unlink(missing_ok=True)
                        raise
                sidecars = {}
                for suffix in ("-wal", "-shm", "-journal"):
                    sidecar = Path(str(self.path) + suffix)
                    sidecars[sidecar] = os.path.lexists(sidecar)
                    if sidecars[sidecar]:
                        try:
                            ConnectionManager._windows_key_acl(sidecar)
                        except ValueError as exc:
                            raise ReadbackStorageError("readback journal sidecar security is unavailable") from exc
                yield sidecars

    def _secure_write_sidecars(self, prior_sidecars):
        if os.name == "nt":
            from .account_connections import ConnectionManager
            for path, existed in prior_sidecars.items():
                if os.path.lexists(path):
                    try:
                        ConnectionManager._windows_key_acl(path, set_restrictive=not existed)
                    except ValueError as exc:
                        raise ReadbackStorageError("readback journal sidecar security is unavailable") from exc
            return
        self._validate_posix_parent()
        # SQLite inherits the private database mode. Refuse any unexpected
        # broad sidecar rather than changing permissions through a pathname.
        for path in prior_sidecars:
            if os.path.lexists(path):
                self._secure_posix_file(path)

    def _begin(self, db, prior_sidecars):
        if os.name != "nt":
            self._secure_write_sidecars(prior_sidecars)
            self._secure_posix_file(self.path)
            db.execute("BEGIN IMMEDIATE")
            return
        from .account_connections import ConnectionManager
        # Validate paths created or replaced after SQLite opened the database
        # before the transaction can write through a reparse-point sidecar.
        for path, existed in prior_sidecars.items():
            if os.path.lexists(path):
                try:
                    ConnectionManager._windows_key_acl(path, set_restrictive=not existed)
                except ValueError as exc:
                    raise ReadbackStorageError("readback journal sidecar security is unavailable") from exc
        db.execute("BEGIN IMMEDIATE")

    def ensure_profile_key(self, key_fingerprint):
        """Pin the current DPAPI-derived profile key before issuing a pair token."""
        if not isinstance(key_fingerprint, str) or not re.fullmatch(r"[0-9a-f]{64}", key_fingerprint):
            raise ReadbackStorageError("MFFU profile key identity is unavailable")
        try:
            with self._windows_secure_paths() as prior_sidecars:
                with closing(sqlite3.connect(str(self.path), timeout=0.5)) as db:
                    db.execute("PRAGMA synchronous=FULL")
                    self._begin(db, prior_sidecars)
                    db.execute("CREATE TABLE IF NOT EXISTS profile_key_state (singleton INTEGER PRIMARY KEY CHECK(singleton=1), key_fingerprint TEXT NOT NULL)")
                    row = db.execute("SELECT key_fingerprint FROM profile_key_state WHERE singleton=1").fetchone()
                    if row is None:
                        db.execute("INSERT INTO profile_key_state(singleton,key_fingerprint) VALUES (1,?)", (key_fingerprint,))
                    elif row[0] != key_fingerprint:
                        raise ReadbackStorageError("MFFU profile identity key changed; pairing is blocked")
                    self._secure_write_sidecars(prior_sidecars)
                    db.commit()
        except ReadbackStorageError:
            raise
        except (sqlite3.Error, OSError) as exc:
            raise ReadbackStorageError("MFFU profile identity key state is unavailable") from exc

    def record(self, account_name, event, received_at, *, profile_binding=None):
        # The exact case-sensitive NinjaTrader account name is part of scope.
        # Keep program/stage and connection labels out of the key: changing a
        # display profile must not make an old lifecycle ID new again.
        scope = hashlib.sha256(
            ("MFFU|NinjaTrader|Simulation|" + account_name).encode("utf-8")
        ).hexdigest()
        payload = json.dumps(event, sort_keys=True, separators=(",", ":"), allow_nan=False)
        if len(payload.encode("utf-8")) > 8192:
            raise ValueError("readback event exceeds receipt bounds")
        if profile_binding is not None and (
            not isinstance(profile_binding, str)
            or not re.fullmatch(r"mffu-profile-v2:[0-9a-f]{64}", profile_binding)
        ):
            raise ReadbackStorageError("MFFU profile binding is unavailable")
        try:
            with self._windows_secure_paths() as prior_sidecars:
                with closing(sqlite3.connect(str(self.path), timeout=0.5)) as db:
                    db.execute("PRAGMA synchronous=FULL")
                    self._begin(db, prior_sidecars)
                    db.execute("""CREATE TABLE IF NOT EXISTS receipts (
                    scope TEXT NOT NULL, event_id TEXT NOT NULL,
                    payload TEXT NOT NULL, received_at REAL NOT NULL,
                    PRIMARY KEY(scope,event_id)
                ) WITHOUT ROWID""")
                    db.execute("""CREATE TABLE IF NOT EXISTS receipt_profiles (
                    scope TEXT NOT NULL, event_id TEXT NOT NULL,
                    profile_binding TEXT NOT NULL,
                    PRIMARY KEY(scope,event_id)
                ) WITHOUT ROWID""")
                    row = db.execute(
                    "SELECT payload FROM receipts WHERE scope=? AND event_id=?",
                    (scope, event["event_id"]),
                    ).fetchone()
                    if row is not None:
                        if row[0] != payload:
                            raise ValueError("lifecycle event ID conflict")
                        if profile_binding is not None:
                            bound = db.execute(
                            "SELECT profile_binding FROM receipt_profiles WHERE scope=? AND event_id=?",
                            (scope, event["event_id"]),
                            ).fetchone()
                            if bound is None:
                                self._secure_write_sidecars(prior_sidecars)
                                db.commit()
                                return "PROFILE_BINDING_UNAVAILABLE"
                            if bound[0] != profile_binding:
                                self._secure_write_sidecars(prior_sidecars)
                                db.commit()
                                return "PROFILE_BINDING_MISMATCH"
                        self._secure_write_sidecars(prior_sidecars)
                        db.commit()
                        return "DUPLICATE"
                    count = db.execute("SELECT COUNT(*) FROM receipts").fetchone()[0]
                    if count >= self.max_records:
                        raise ReadbackStorageError("readback receipt capacity reached; no eviction")
                    db.execute("INSERT INTO receipts VALUES (?,?,?,?)",
                               (scope, event["event_id"], payload, received_at))
                    if profile_binding is not None:
                        db.execute("INSERT INTO receipt_profiles VALUES (?,?,?)",
                                   (scope, event["event_id"], profile_binding))
                    self._secure_write_sidecars(prior_sidecars)
                    db.commit()
                    return "RECORDED"
        except (sqlite3.Error, OSError) as exc:
            raise ReadbackStorageError("private lifecycle receipt storage unavailable") from exc
