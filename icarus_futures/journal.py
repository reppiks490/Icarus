# CL (Claude, Anthropic) — 2026-10-04 — icarus_futures.journal: crash-safe append-only hash-chained execution journal
"""Every intent, venue event and decision is appended as one JSON line carrying the
SHA-256 of the previous line, then flushed and fsynced. On restart the journal is
replayed: a torn final line (process died mid-write) is reported and ignored; a broken
chain anywhere else is corruption and replay refuses (fail closed). A torn
write or uncertain append blocks further writes until explicit recovery."""
from __future__ import annotations

import hashlib
import json
import os

GENESIS = "0" * 64


class JournalCorrupt(RuntimeError):
    pass


class Journal:
    def __init__(self, path: str):
        self.path = path
        self.last_hash = GENESIS
        self.torn_tail = False
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        if os.path.exists(path):
            for rec in self.replay():
                self.last_hash = rec["hash"]

    def append(self, kind: str, payload: dict) -> dict:
        if self.torn_tail:
            raise JournalCorrupt("journal has an uncommitted tail; explicit recovery required")
        body = dict(kind=kind, payload=payload, prev=self.last_hash)
        raw = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
        rec = dict(body, hash=hashlib.sha256(raw.encode()).hexdigest())
        line = json.dumps(rec, sort_keys=True, separators=(",", ":"), default=str) + "\n"
        # Until the write, flush, fsync and close succeed, the in-memory head
        # cannot be trusted as the next append's predecessor.
        self.torn_tail = True
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(line)
            f.flush()
            os.fsync(f.fileno())
        self.last_hash = rec["hash"]
        self.torn_tail = False
        return rec

    def replay(self):
        out, prev = [], GENESIS
        # Read bytes so a partial UTF-8 code point at the end cannot prevent
        # recovery of the verified prefix. Only a non-delimited tail may be torn.
        with open(self.path, "rb") as f:
            data = f.read()
        unterminated = bool(data and not data.endswith(b"\n"))
        self.torn_tail = self.torn_tail or unterminated
        lines = data.split(b"\n")
        if lines and lines[-1] == b"":
            lines.pop()
        for i, line in enumerate(lines):
            try:
                rec = json.loads(line.decode("utf-8"))
            except ValueError as exc:
                if unterminated and i == len(lines) - 1:
                    break
                raise JournalCorrupt(f"unparseable record at line {i + 1}") from exc
            if not isinstance(rec, dict) or not {"kind", "payload", "prev", "hash"} <= rec.keys():
                raise JournalCorrupt(f"invalid record shape at line {i + 1}")
            body = {k: rec[k] for k in ("kind", "payload", "prev")}
            raw = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
            if rec.get("prev") != prev or hashlib.sha256(raw.encode()).hexdigest() != rec.get("hash"):
                raise JournalCorrupt(f"hash chain broken at line {i + 1}")
            prev = rec["hash"]
            out.append(rec)
        return out
