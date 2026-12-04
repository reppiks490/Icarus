# CL (Claude, Anthropic) — 2026-10-04 — icarus_futures.journal: crash-safe append-only hash-chained execution journal
"""Every intent, venue event and decision is appended as one JSON line carrying the
SHA-256 of the previous line, then flushed and fsynced. On restart the journal is
replayed: a torn final line (process died mid-write) is reported and ignored; a broken
chain anywhere else is corruption and replay refuses (fail closed)."""
from __future__ import annotations

import hashlib
import json
import os
import threading

GENESIS = "0" * 64
_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


class JournalCorrupt(RuntimeError):
    pass


def _lock_for(path: str) -> threading.RLock:
    key = os.path.abspath(path)
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.RLock())


class Journal:
    def __init__(self, path: str):
        self.path = path
        self._lock = _lock_for(path)
        self.last_hash = GENESIS
        self.torn_tail = False
        self._tail_signature: tuple[int, int] | None = None
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        # Keep initialization, tail discovery and signature capture atomic with
        # respect to other Journal instances in this process. Otherwise one
        # instance can append between replay and the signature read, leaving
        # this instance with a stale predecessor hash.
        with self._lock:
            if os.path.exists(path):
                for rec in self.replay():
                    self.last_hash = rec["hash"]
                self._tail_signature = self._signature()

    def append(self, kind: str, payload: dict) -> dict:
        with self._lock:
            # Synchronize from disk under one shared path lock. A second
            # Journal instance, or a retry after a crash, must extend the
            # actual tail rather than a stale in-memory hash.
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
