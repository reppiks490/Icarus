"""Private, bounded MFFU account lifecycle receipts; not a trading ledger.

Only validated readback events are written. Never store pairing/session tokens
or restore account freshness, position state, or execution authority.
"""
from __future__ import annotations

from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3


class ReadbackStorageError(RuntimeError):
    """Receipt could not be committed; never acknowledge the event."""


class ReadbackJournal:
    def __init__(self, root, *, max_records=100000):
        if type(max_records) is not int or max_records < 1:
            raise ValueError("invalid readback capacity")
        self.path = Path(root) / "mffu-lifecycle-readback.sqlite3"
        self.max_records = max_records

    def record(self, account_name, event, received_at):
        # The exact case-sensitive NinjaTrader account name is part of scope.
        # Keep program/stage and connection labels out of the key: changing a
        # display profile must not make an old lifecycle ID new again.
        scope = hashlib.sha256(
            ("MFFU|NinjaTrader|Simulation|" + account_name).encode("utf-8")
        ).hexdigest()
        payload = json.dumps(event, sort_keys=True, separators=(",", ":"), allow_nan=False)
        if len(payload.encode("utf-8")) > 8192:
            raise ValueError("readback event exceeds receipt bounds")
        try:
            with closing(sqlite3.connect(str(self.path), timeout=0.5)) as db:
                db.execute("PRAGMA synchronous=FULL")
                db.execute("BEGIN IMMEDIATE")
                db.execute("""CREATE TABLE IF NOT EXISTS receipts (
                    scope TEXT NOT NULL, event_id TEXT NOT NULL,
                    payload TEXT NOT NULL, received_at REAL NOT NULL,
                    PRIMARY KEY(scope,event_id)
                ) WITHOUT ROWID""")
                row = db.execute(
                    "SELECT payload FROM receipts WHERE scope=? AND event_id=?",
                    (scope, event["event_id"]),
                ).fetchone()
                if row is not None:
                    if row[0] != payload:
                        raise ValueError("lifecycle event ID conflict")
                    db.commit()
                    return "DUPLICATE"
                count = db.execute("SELECT COUNT(*) FROM receipts").fetchone()[0]
                if count >= self.max_records:
                    raise ReadbackStorageError("readback receipt capacity reached; no eviction")
                db.execute("INSERT INTO receipts VALUES (?,?,?,?)",
                           (scope, event["event_id"], payload, received_at))
                db.commit()
                return "RECORDED"
        except (sqlite3.Error, OSError) as exc:
            raise ReadbackStorageError("private lifecycle receipt storage unavailable") from exc
