# CL (Claude, Anthropic) — 2026-10-04 — icarus_futures.journal: crash-safe append-only hash-chained execution journal
"""Every intent, venue event and decision is appended as one JSON line carrying the
SHA-256 of the previous line, then flushed and fsynced. On restart the journal is
replayed: a torn final line (process died mid-write) is reported and ignored; a broken
chain anywhere else is corruption and replay refuses (fail closed).

Appends are serialized *across processes* by an OS-level lock on a persistent
sidecar ``<journal>.lock`` file (``fcntl.flock`` on POSIX, ``msvcrt.locking`` on
Windows). The in-process ``RLock`` alone cannot stop two engines from reading
the same tail and writing competing successors, which forks the chain. The
sidecar is never unlinked: another process would then lock a different inode for
the same journal. The lock is cooperative, so every writer must come through
this module. ``replay`` takes the same lock, so it never observes a
half-written line; a contended replay fails closed after the lock timeout
rather than returning a torn chain.
"""
from __future__ import annotations

import errno
import hashlib
import json
import os
import stat
import threading
import time

GENESIS = "0" * 64
_LOCK_SUFFIX = ".lock"
_LOCK_TIMEOUT_SECONDS = 30.0
_POLL_START_SECONDS = 0.0005
_POLL_MAX_SECONDS = 0.01
_LOCKS: dict[str, "JournalLock"] = {}
_LOCKS_GUARD = threading.Lock()

if os.name == "nt":  # pragma: no cover - one platform per run
    import msvcrt as _msvcrt

    _fcntl = None
else:  # pragma: no cover - one platform per run
    import fcntl as _fcntl

    _msvcrt = None


class JournalCorrupt(RuntimeError):
    pass


def _try_os_lock(fd: int) -> None:
    """Take the exclusive OS lock on ``fd`` without waiting."""
    os.lseek(fd, 0, os.SEEK_SET)
    if _msvcrt is not None:
        _msvcrt.locking(fd, _msvcrt.LK_NBLCK, 1)
    else:
        _fcntl.flock(fd, _fcntl.LOCK_EX | _fcntl.LOCK_NB)


def _release_os_lock(fd: int) -> None:
    os.lseek(fd, 0, os.SEEK_SET)
    if _msvcrt is not None:
        _msvcrt.locking(fd, _msvcrt.LK_UNLCK, 1)
    else:
        _fcntl.flock(fd, _fcntl.LOCK_UN)


def _is_contention(error: OSError) -> bool:
    if _msvcrt is not None:
        return error.errno == errno.EACCES
    return error.errno in {errno.EAGAIN, errno.EWOULDBLOCK}


def _open_locked_file(path: str) -> int:
    """Open (creating if needed) and exclusively lock the sidecar lock file.

    The sidecar is ours to create, so it must never be a symlink or a hard
    link: following one would hand us a descriptor on somebody else's file and
    the 0o600 hardening below would then change that file's mode. The mode is
    only set after the inode proves to be our own regular file, and its identity
    is re-checked after the open so a swap in between cannot slip through.
    ``O_NOFOLLOW`` closes the symlink race; the explicit checks cover Windows,
    which has no such flag.
    """
    if os.path.islink(path):
        raise ValueError(f"execution journal lock path must not be a symlink: {path}")
    try:
        fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    except OSError as error:
        if error.errno == errno.ELOOP:
            raise ValueError(f"execution journal lock path must not be a symlink: {path}") from error
        raise
    try:
        opened = os.fstat(fd)
        if not stat.S_ISREG(opened.st_mode):
            raise ValueError(f"execution journal lock path must be a regular file: {path}")
        if opened.st_nlink != 1:
            raise ValueError(f"execution journal lock path must not be a hard link: {path}")
        try:
            current = os.lstat(path)
        except FileNotFoundError:
            raise ValueError(f"execution journal lock path changed while opening: {path}") from None
        if stat.S_ISLNK(current.st_mode) or (opened.st_dev, opened.st_ino) != (current.st_dev, current.st_ino):
            raise ValueError(f"execution journal lock path changed while opening: {path}")
        if _msvcrt is None:
            os.fchmod(fd, 0o600)
        deadline = time.monotonic() + _LOCK_TIMEOUT_SECONDS
        delay = _POLL_START_SECONDS
        while True:
            try:
                _try_os_lock(fd)
                return fd
            except OSError as error:
                if not _is_contention(error):
                    raise
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(f"execution journal is busy: {path}") from error
                # Back off from sub-millisecond so a released lock is noticed
                # immediately, but a long wait does not spin the CPU.
                time.sleep(min(delay, remaining))
                delay = min(delay * 2, _POLL_MAX_SECONDS)
    except BaseException:
        os.close(fd)
        raise


def _normalize(path: str) -> str:
    return os.path.normcase(os.path.realpath(os.path.abspath(path)))


def _check_journal_file(path: str) -> None:
    """Refuse a journal that is not one regular file with one name.

    The lock is keyed by normalized path, so a hard-linked alias of the same
    inode gets a second lock and two writers can fork the chain; a symlink can
    be swapped under a live writer. Both are refused here, checked on every
    append and replay rather than only at construction so a link created later
    cannot slip past. A missing file is fine: the next append creates it.
    """
    try:
        current = os.lstat(path)
    except FileNotFoundError:
        return
    if stat.S_ISLNK(current.st_mode):
        raise ValueError(f"execution journal must not be a symlink: {path}")
    if not stat.S_ISREG(current.st_mode):
        raise ValueError(f"execution journal must be a regular file: {path}")
    if current.st_nlink != 1:
        raise ValueError(f"execution journal must not have hard links: {path}")


class JournalLock:
    """One re-entrant lock per journal path, held by threads and by other processes.

    The thread lock orders writers inside this process; the OS lock orders
    writers in every other process. Both are required: the thread lock alone
    lets two processes read the same predecessor hash and append competing
    successors, which forks the chain. Acquisition is counted so ``append`` can
    call ``replay`` while already holding the lock.
    """

    def __init__(self, path: str) -> None:
        self.path = _normalize(path)
        self.lock_path = self.path + _LOCK_SUFFIX
        self._thread = threading.RLock()
        self._fd: int | None = None
        self._depth = 0

    def __enter__(self) -> "JournalLock":
        self._thread.acquire()
        if self._depth:
            self._depth += 1
            return self
        # Claim the depth before the blocking open so an interrupt during the
        # wait unwinds the descriptor and the count together. Counting after
        # the assignment instead would strand a locked descriptor at depth 0
        # and wedge every later acquisition in this process. The residual
        # window (a signal between the OS call returning and the attribute
        # store, where the descriptor number is not yet ours to close) is
        # inherent to a pure-Python lock.
        self._depth = 1
        try:
            self._fd = _open_locked_file(self.lock_path)
            return self
        except BaseException:
            self._depth = 0
            fd, self._fd = self._fd, None
            try:
                if fd is not None:
                    try:
                        _release_os_lock(fd)
                    finally:
                        os.close(fd)
            finally:
                self._thread.release()
            raise

    def __exit__(self, exc_type: object, _exc: object, _tb: object) -> bool:
        self._depth -= 1
        if self._depth:
            self._thread.release()
            return False
        fd, self._fd = self._fd, None
        failure: BaseException | None = None
        try:
            if fd is not None:
                try:
                    _release_os_lock(fd)
                finally:
                    os.close(fd)
        except BaseException as error:
            failure = error
        finally:
            self._thread.release()
        # A release failure must not replace the exception the body raised.
        if failure is not None and exc_type is None:
            raise failure
        return False

    def fileno(self) -> int:
        """Return the descriptor the OS lock is held on while acquired.

        A caller that re-verifies its sidecar needs the exact inode the lock is
        held on, not a fresh descriptor that could point at a replacement. The
        descriptor stays owned by this lock: closing it would release the lock.
        """
        if self._fd is None:
            raise RuntimeError("journal lock is not held")
        return self._fd

    def sidecar_path(self, journal_path: str | os.PathLike[str] | None = None) -> str:
        """Return the sidecar path beside ``journal_path`` (default: this lock).

        The suffix and naming belong to this module: a caller that must check
        its own path before the lock normalizes it can ask for that exact path
        instead of restating the convention.
        """
        base = self.path if journal_path is None else os.path.abspath(os.fspath(journal_path))
        return base + _LOCK_SUFFIX


def journal_lock(path: str) -> JournalLock:
    """Return the re-entrant, cross-process lock for the journal at ``path``.

    ``Journal`` holds it for every replay and append. It is public so a test or
    a maintenance tool can serialize against a live journal rather than trusting
    a bare file handle; the parent directory must already exist (``Journal``
    creates it).
    """
    key = _normalize(path)
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, JournalLock(key))


class Journal:
    def __init__(self, path: str):
        self.path = path
        self.last_hash = GENESIS
        self.torn_tail = False
        self._tail_signature: tuple[int, int] | None = None
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self._lock = journal_lock(path)
        # Keep initialization, tail discovery and signature capture atomic with
        # respect to other Journal instances, in this process and in any other.
        # Otherwise one writer can append between replay and the signature read,
        # leaving this instance with a stale predecessor hash.
        with self._lock:
            if os.path.exists(path):
                for rec in self.replay():
                    self.last_hash = rec["hash"]
                self._tail_signature = self._signature()

    def append(self, kind: str, payload: dict) -> dict:
        with self._lock:
            _check_journal_file(self.path)
            # Synchronize from disk under one shared path lock. A second
            # Journal instance, in this process or another, or a retry after a
            # crash, must extend the actual tail rather than a stale in-memory
            # hash.
            signature = self._signature()
            if not self.torn_tail and signature is not None and signature == self._tail_signature:
                last_hash = self.last_hash
            else:
                records = self.replay() if os.path.exists(self.path) else []
                if self.torn_tail:
                    self._repair_torn_tail()
                    records = self.replay()
                last_hash = records[-1]["hash"] if records else GENESIS
            self._ensure_final_newline()
            body = dict(kind=kind, payload=payload, prev=last_hash)
            raw = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
            rec = dict(body, hash=hashlib.sha256(raw.encode()).hexdigest())
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, sort_keys=True, separators=(",", ":"), default=str) + "\n")
                f.flush()
                os.fsync(f.fileno())
            self.last_hash = rec["hash"]
            self._tail_signature = self._signature()
            return rec

    def _signature(self) -> tuple[int, int] | None:
        try:
            stat = os.stat(self.path)
        except FileNotFoundError:
            return None
        return stat.st_size, stat.st_mtime_ns

    def _ensure_final_newline(self) -> None:
        """A valid but unterminated final record must not be concatenated with the next one."""
        if not os.path.exists(self.path) or os.path.getsize(self.path) == 0:
            return
        with open(self.path, "rb") as f:
            f.seek(-1, os.SEEK_END)
            last = f.read(1)
        if not last or last == b"\n":
            return
        with open(self.path, "ab") as f:
            f.write(b"\n")
            f.flush()
            os.fsync(f.fileno())

    def _repair_torn_tail(self) -> None:
        """Discard an uncommitted partial final line before appending."""
        with open(self.path, "rb") as f:
            data = f.read()
        # Discard the final fragment and any trailing blank lines. A crash can
        # leave a partial record that *does* end in a newline, so stripping
        # newlines alone is not enough: drop the final line, then drop the
        # blank separator lines that remain.
        stripped = data.rstrip(b"\r\n")
        if len(stripped) != len(data):
            candidate = stripped
            if b"\n" in candidate:
                candidate = candidate[: candidate.rfind(b"\n") + 1]
                keep = len(candidate.rstrip(b"\r\n"))
            else:
                # A file ending in a newline can still contain only one
                # partial record. Keep it only when it parses as a complete
                # record; otherwise discard the whole fragment.
                try:
                    json.loads(candidate.decode("utf-8"))
                except (UnicodeDecodeError, ValueError):
                    keep = 0
                else:
                    keep = len(candidate)
        else:
            keep = data.rfind(b"\n") + 1
        with open(self.path, "r+b") as f:
            f.truncate(keep)
            f.flush()
            os.fsync(f.fileno())
        self.torn_tail = False

    def replay(self):
        with self._lock:
            _check_journal_file(self.path)
            out, prev = [], GENESIS
            self.torn_tail = False
            with open(self.path, encoding="utf-8") as f:
                lines = f.read().split("\n")
            if lines and lines[-1] == "":
                lines = lines[:-1]
            for i, line in enumerate(lines):
                try:
                    rec = json.loads(line)
                except ValueError:
                    if i == len(lines) - 1:
                        self.torn_tail = True  # died mid-write: the last record never committed
                        break
                    raise JournalCorrupt(f"unparseable record at line {i + 1}")
                if (not isinstance(rec, dict)
                        or not isinstance(rec.get("kind"), str)
                        or not isinstance(rec.get("payload"), dict)
                        or not isinstance(rec.get("prev"), str)
                        or not isinstance(rec.get("hash"), str)):
                    raise JournalCorrupt(f"malformed record at line {i + 1}")
                body = {k: rec[k] for k in ("kind", "payload", "prev")}
                raw = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
                if rec.get("prev") != prev or hashlib.sha256(raw.encode()).hexdigest() != rec.get("hash"):
                    raise JournalCorrupt(f"hash chain broken at line {i + 1}")
                prev = rec["hash"]
                out.append(rec)
            return out
