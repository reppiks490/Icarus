"""Durable fail-closed receipts for MFFU commands and readback events.

This module records protocol state only. It does not authorize or dispatch orders.
ATTEMPTED commands remain non-replayable until explicit reconciliation resolves them.
"""
from __future__ import annotations

import json
import hashlib
import os
import sqlite3
import threading
from pathlib import Path


class MffuCommandJournal:
    """SQLite-backed command receipts scoped to one account session."""

    _ALLOWED = {
        "CREATED": {"DELIVERED", "REJECTED"},
        "DELIVERED": {"PREPARED", "REJECTED"},
        "PREPARED": {"ATTEMPTED", "REJECTED"},
        "ATTEMPTED": {"OBSERVED", "REJECTED", "OUTCOME_UNKNOWN"},
        "OUTCOME_UNKNOWN": {"OBSERVED", "REJECTED"},
        "OBSERVED": set(),
        "REJECTED": set(),
    }

    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("MFFU command journal requires durable file-backed storage")
        parent = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(parent, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.path, isolation_level=None, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=FULL")
        self._db.executescript("""
            CREATE TABLE IF NOT EXISTS mffu_commands (
                account_session TEXT NOT NULL,
                command_id TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                state TEXT NOT NULL,
                revision INTEGER NOT NULL,
                PRIMARY KEY (account_session, command_id)
            );
            CREATE TABLE IF NOT EXISTS mffu_command_transitions (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                account_session TEXT NOT NULL,
                command_id TEXT NOT NULL,
                revision INTEGER NOT NULL,
                state TEXT NOT NULL,
                detail TEXT
            );
            CREATE TABLE IF NOT EXISTS mffu_observations (
                account_session TEXT NOT NULL,
                kind TEXT NOT NULL,
                external_id TEXT NOT NULL,
                payload_sha256 TEXT NOT NULL,
                PRIMARY KEY (account_session, kind, external_id)
            );
        """)
        # Do not infer a process restart from opening the database: another live
        # process may own an ATTEMPTED row. ATTEMPTED is already non-replayable;
        # owner-backed reconciliation can later resolve it to OBSERVED/REJECTED.

    @staticmethod
    def _label(value: str, field: str) -> str:
        if not isinstance(value, str) or not value.strip() or len(value) > 256 or any(ord(c) < 32 for c in value):
            raise ValueError(f"invalid {field}")
        return value.strip()

    @staticmethod
    def _json(value) -> str:
        try:
            return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("command data must be finite JSON data") from exc

    def create(self, account_session: str, command_id: str, payload: dict) -> dict:
        account_session = self._label(account_session, "account session")
        command_id = self._label(command_id, "command id")
        if not isinstance(payload, dict):
            raise ValueError("command payload must be an object")
        payload_json = self._json(payload)
        if len(payload_json.encode("utf-8")) > 16384:
            raise ValueError("command payload exceeds size limit")
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                row = self._db.execute(
                    "SELECT payload_json FROM mffu_commands WHERE account_session=? AND command_id=?",
                    (account_session, command_id),
                ).fetchone()
                if row is not None:
                    if row["payload_json"] != payload_json:
                        raise ValueError("command id was reused with different data")
                else:
                    self._db.execute(
                        "INSERT INTO mffu_commands VALUES (?, ?, ?, 'CREATED', 0)",
                        (account_session, command_id, payload_json),
                    )
                    self._db.execute(
                        "INSERT INTO mffu_command_transitions(account_session,command_id,revision,state,detail) "
                        "VALUES (?, ?, 0, 'CREATED', NULL)", (account_session, command_id),
                    )
                self._db.execute("COMMIT")
            except Exception:
                self._db.execute("ROLLBACK")
                raise
        return self.get(account_session, command_id)

    def _transition_locked(self, account_session: str, command_id: str, state: str, detail: str | None):
        row = self._db.execute(
            "SELECT state, revision FROM mffu_commands WHERE account_session=? AND command_id=?",
            (account_session, command_id),
        ).fetchone()
        if row is None:
            raise KeyError("unknown MFFU command")
        if state not in self._ALLOWED[row["state"]]:
            raise ValueError(f"invalid command transition {row['state']} -> {state}")
        revision = row["revision"] + 1
        self._db.execute(
            "UPDATE mffu_commands SET state=?, revision=? WHERE account_session=? AND command_id=?",
            (state, revision, account_session, command_id),
        )
        self._db.execute(
            "INSERT INTO mffu_command_transitions(account_session,command_id,revision,state,detail) VALUES (?, ?, ?, ?, ?)",
            (account_session, command_id, revision, state, detail),
        )

    def transition(self, account_session: str, command_id: str, state: str, detail: str | None = None) -> dict:
        account_session = self._label(account_session, "account session")
        command_id = self._label(command_id, "command id")
        if state not in self._ALLOWED:
            raise ValueError("invalid command state")
        if detail is not None:
            detail = self._label(detail, "transition detail")
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                self._transition_locked(account_session, command_id, state, detail)
                self._db.execute("COMMIT")
            except Exception:
                self._db.execute("ROLLBACK")
                raise
        return self.get(account_session, command_id)

    def get(self, account_session: str, command_id: str) -> dict:
        with self._lock:
            row = self._db.execute(
                "SELECT payload_json, state, revision FROM mffu_commands WHERE account_session=? AND command_id=?",
                (account_session, command_id),
            ).fetchone()
            if row is None:
                raise KeyError("unknown MFFU command")
            return {"account_session": account_session, "command_id": command_id,
                    "payload": json.loads(row["payload_json"]), "state": row["state"],
                    "revision": row["revision"], "automatic_replay_allowed": False,
                    "durable_storage": True}

    def transitions(self, account_session: str, command_id: str) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT revision, state, detail FROM mffu_command_transitions "
                "WHERE account_session=? AND command_id=? ORDER BY revision",
                (account_session, command_id),
            ).fetchall()
        return [dict(row) for row in rows]

    def record_observation(self, account_session: str, kind: str, external_id: str, payload: dict) -> str:
        """Persist an idempotent readback receipt; return NEW, DUPLICATE, or CONFLICT."""
        account_session = self._label(account_session, "account session")
        kind = self._label(kind, "observation kind")
        external_id = self._label(external_id, "external id")
        if not isinstance(payload, dict):
            raise ValueError("observation payload must be an object")
        payload_json = self._json(payload)
        if len(payload_json.encode("utf-8")) > 16384:
            raise ValueError("observation payload exceeds size limit")
        payload_sha256 = hashlib.sha256(payload_json.encode("utf-8")).hexdigest()
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                row = self._db.execute(
                    "SELECT payload_sha256 FROM mffu_observations WHERE account_session=? AND kind=? AND external_id=?",
                    (account_session, kind, external_id),
                ).fetchone()
                if row is None:
                    self._db.execute(
                        "INSERT INTO mffu_observations VALUES (?, ?, ?, ?)",
                        (account_session, kind, external_id, payload_sha256),
                    )
                    result = "NEW"
                else:
                    result = "DUPLICATE" if row["payload_sha256"] == payload_sha256 else "CONFLICT"
                self._db.execute("COMMIT")
                return result
            except Exception:
                self._db.execute("ROLLBACK")
                raise

    def observation_count(self, account_session: str, kind: str | None = None) -> int:
        account_session = self._label(account_session, "account session")
        with self._lock:
            if kind is None:
                row = self._db.execute(
                    "SELECT COUNT(*) FROM mffu_observations WHERE account_session=?", (account_session,)
                ).fetchone()
            else:
                kind = self._label(kind, "observation kind")
                row = self._db.execute(
                    "SELECT COUNT(*) FROM mffu_observations WHERE account_session=? AND kind=?",
                    (account_session, kind),
                ).fetchone()
        return int(row[0])

    def close(self):
        with self._lock:
            self._db.close()
