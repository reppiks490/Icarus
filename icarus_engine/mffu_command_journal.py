"""Durable fail-closed receipts for MFFU commands and readback events.

This module records protocol state only. It does not authorize or dispatch orders.
ATTEMPTED commands remain non-replayable until explicit reconciliation resolves them.
"""
from __future__ import annotations

import json
import hashlib
import math
import re
import os
import sqlite3
import stat
import threading
from contextlib import nullcontext
from pathlib import Path
from datetime import datetime, timezone

from .account_connections import ConnectionManager
from .mffu_readback_journal import ReadbackJournal, ReadbackStorageError


class MffuCommandJournal:
    """SQLite-backed command receipts scoped to one account session."""

    _PROFILE_HISTORY_META_KEY = "mffu_profile_v2_history_quarantine_v1"
    _PROFILE_HISTORY_CLEAR = "NO_PREEXISTING_SESSION_HISTORY_AT_PROFILE_V2_CUTOVER"
    _PROFILE_HISTORY_QUARANTINED = "UNATTRIBUTED_LEGACY_HISTORY"
    _SESSION_HISTORY_TABLES = (
        "mffu_commands", "mffu_command_transitions", "mffu_observations",
        "mffu_proposals", "mffu_proposal_terms", "mffu_route_intents", "mffu_dispatch_results",
        "mffu_broker_facts", "mffu_execution_projection", "mffu_operation_observations",
        "mffu_strategy_execution_events", "mffu_strategy_positions",
    )
    _ALLOWED = {
        "CREATED": {"DELIVERED", "REJECTED"},
        "DELIVERED": {"PREPARED", "REJECTED"},
        "PREPARED": {"ATTEMPTED", "REJECTED"},
        "ATTEMPTED": {"OBSERVED", "REJECTED", "OUTCOME_UNKNOWN"},
        "OUTCOME_UNKNOWN": {"OBSERVED", "REJECTED"},
        "OBSERVED": set(),
        "REJECTED": set(),
    }

    @staticmethod
    def _validate_parent(parent: Path) -> None:
        """Check existing storage without creating it, including during key recovery."""
        if os.name == "nt":
            ConnectionManager._windows_key_acl(parent, allow_admin=True)
            if not parent.is_dir():
                raise ValueError("MFFU command journal parent is not a directory")
        else:
            ConnectionManager._validate_posix_account_base(parent)
            if parent.lstat().st_mode & 0o077:
                raise ValueError("MFFU command journal parent is not private")

    @staticmethod
    def _sidecars(path: Path) -> tuple[Path, ...]:
        return tuple(Path(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal"))

    @classmethod
    def _validate_storage(cls, path: Path, *, new_sidecars=()) -> None:
        """Validate before SQLite can follow a link or recover a hot journal."""
        cls._validate_parent(path.parent)
        for candidate in (path, *cls._sidecars(path)):
            try:
                info = candidate.lstat()
            except FileNotFoundError:
                if candidate == path:
                    raise
                continue
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("MFFU command journal requires regular files with a single link")
            if os.name == "nt":
                ConnectionManager._windows_key_acl(candidate, set_restrictive=candidate in new_sidecars)
            # Reopening and closing a file here could release another SQLite
            # connection's POSIX locks. lstat checks ownership without doing so.
            elif info.st_uid != os.geteuid() or info.st_mode & 0o077:
                raise ValueError("MFFU command journal file is not private")

    @classmethod
    def prepare_parent(cls, parent: Path) -> None:
        """Create or validate the private audit directory without opening a database."""
        parent = parent.absolute()
        if os.name == "nt":
            if not os.path.lexists(parent):
                existing = next((p for p in parent.parents if os.path.lexists(p)), None)
                if existing is None:
                    raise ValueError("MFFU command journal parent is unavailable")
                ConnectionManager._windows_key_acl(existing, allow_admin=True)
                try:
                    parent.mkdir(mode=0o700, parents=True)
                except FileExistsError as exc:
                    # Never set an ACL on another creator's path. Reject
                    # redirection before the shared parent ACL check below.
                    winner = parent.lstat()
                    if (not stat.S_ISDIR(winner.st_mode)
                            or winner.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                        raise ValueError("unsafe MFFU command journal parent") from exc
                else:
                    ConnectionManager._windows_key_acl(parent, set_restrictive=True)
        else:
            ConnectionManager._validate_posix_account_base(parent, create_missing=True)
        cls._validate_parent(parent)

    def __init__(self, path: str | Path, *, max_records: int = 100_000):
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("MFFU command journal requires durable file-backed storage")
        if type(max_records) is not int or max_records < 1:
            raise ValueError("max_records must be a positive integer")
        self.max_records = max_records
        database = Path(self.path).absolute()
        self.prepare_parent(database.parent)
        self._lock = threading.RLock()
        lock = (ConnectionManager._windows_key_file_lock(Path(str(database) + ".secure.lock"))
                if os.name == "nt" else nullcontext())
        with lock:
            sidecars = self._sidecars(database)
            missing = {p for p in sidecars if not os.path.lexists(p)}
            if not os.path.lexists(database):
                if len(missing) != len(sidecars):
                    raise ValueError("MFFU command journal has orphaned sidecars")
                if os.name == "nt":
                    fd = os.open(database, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                    os.close(fd)
                    ConnectionManager._windows_key_acl(database, set_restrictive=True)
                else:
                    try:
                        ReadbackJournal._create_posix_database(database)
                    except ReadbackStorageError as exc:
                        raise ValueError("MFFU command journal cannot be created safely") from exc
            self._validate_storage(database)
            self._db = sqlite3.connect(database.as_uri() + "?mode=rw", uri=True,
                                       isolation_level=None, check_same_thread=False)
            try:
                self._db.row_factory = sqlite3.Row
                if self._db.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
                    raise ValueError("MFFU command journal requires WAL storage")
                self._db.execute("PRAGMA synchronous=FULL")
                # Materialize WAL and shared memory without committing any data.
                # They remain open for this connection's lifetime.
                self._db.execute("BEGIN IMMEDIATE")
                if not all(os.path.lexists(p) for p in sidecars[:2]):
                    raise ValueError("MFFU command journal WAL storage is unavailable")
                self._validate_storage(database, new_sidecars=missing)
                self._db.execute("ROLLBACK")
                self._initialize_schema()
            except Exception:
                self._db.close()
                raise

    def _initialize_schema(self):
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
            CREATE TABLE IF NOT EXISTS mffu_dispatch_results (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                account_session TEXT NOT NULL,
                event_id TEXT NOT NULL,
                command_id TEXT NOT NULL,
                result_json TEXT NOT NULL,
                digest TEXT NOT NULL,
                UNIQUE (account_session, event_id),
                UNIQUE (account_session, command_id)
            );
            CREATE TABLE IF NOT EXISTS mffu_operation_observations (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                account_session TEXT NOT NULL,
                event_id TEXT NOT NULL,
                command_id TEXT NOT NULL,
                observation_json TEXT NOT NULL,
                UNIQUE (account_session, event_id),
                UNIQUE (account_session, command_id)
            );
            CREATE TABLE IF NOT EXISTS mffu_route_intents (
                account_session TEXT NOT NULL,
                command_id TEXT NOT NULL,
                intent_json TEXT NOT NULL,
                digest TEXT NOT NULL,
                PRIMARY KEY (account_session, command_id)
            );
            CREATE TABLE IF NOT EXISTS mffu_proposals (
                account_session TEXT NOT NULL,
                proposal_id TEXT NOT NULL,
                sequence INTEGER NOT NULL,
                bar_index INTEGER NOT NULL,
                bar_ts INTEGER,
                source TEXT NOT NULL,
                asset TEXT NOT NULL,
                method TEXT NOT NULL,
                side TEXT,
                quantity INTEGER,
                command_id TEXT,
                name_tag TEXT,
                PRIMARY KEY (account_session, proposal_id)
            );
            CREATE TABLE IF NOT EXISTS mffu_proposal_terms (
                account_session TEXT NOT NULL,
                proposal_id TEXT NOT NULL,
                terms_json TEXT NOT NULL,
                PRIMARY KEY (account_session, proposal_id)
            );
            CREATE TABLE IF NOT EXISTS mffu_broker_facts (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                account_session TEXT NOT NULL,
                event_id TEXT NOT NULL,
                fact_type TEXT NOT NULL,
                fact_json TEXT NOT NULL,
                correlation_status TEXT NOT NULL,
                projection_status TEXT NOT NULL DEFAULT 'NOT_APPLICABLE',
                UNIQUE (account_session, event_id)
            );
            CREATE TABLE IF NOT EXISTS mffu_execution_projection (
                account_session TEXT NOT NULL,
                execution_id TEXT NOT NULL,
                latest_event_id TEXT NOT NULL,
                active INTEGER,
                correlation_status TEXT NOT NULL,
                fact_json TEXT NOT NULL,
                PRIMARY KEY (account_session, execution_id)
            );
            CREATE TABLE IF NOT EXISTS mffu_strategy_execution_events (
                account_session TEXT NOT NULL,
                execution_id TEXT NOT NULL,
                event_id TEXT NOT NULL,
                fact_sha256 TEXT NOT NULL,
                instrument TEXT NOT NULL,
                signed_quantity INTEGER NOT NULL,
                PRIMARY KEY (account_session, execution_id),
                UNIQUE (account_session, event_id)
            );
            CREATE TABLE IF NOT EXISTS mffu_strategy_positions (
                account_session TEXT NOT NULL,
                instrument TEXT NOT NULL,
                net_quantity INTEGER NOT NULL,
                last_event_id TEXT NOT NULL,
                PRIMARY KEY (account_session, instrument)
            );
            CREATE TABLE IF NOT EXISTS mffu_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
        """)
        fact_columns = {row[1] for row in self._db.execute("PRAGMA table_info(mffu_broker_facts)")}
        if "projection_status" not in fact_columns:
            self._db.execute(
                "ALTER TABLE mffu_broker_facts ADD COLUMN projection_status TEXT NOT NULL DEFAULT 'NOT_APPLICABLE'"
            )
        self._db.executescript("""
            CREATE INDEX IF NOT EXISTS mffu_proposal_command
                ON mffu_proposals(account_session, command_id);
            CREATE INDEX IF NOT EXISTS mffu_route_source_intent
                ON mffu_route_intents(account_session, json_extract(intent_json,'$.intent_id'),
                                      json_extract(intent_json,'$.source'));
            CREATE INDEX IF NOT EXISTS mffu_fill_command
                ON mffu_broker_facts(account_session, correlation_status, json_extract(fact_json,'$.command_id'))
                WHERE projection_status='PROJECTED';
            CREATE INDEX IF NOT EXISTS mffu_fill_tag
                ON mffu_broker_facts(account_session, correlation_status, json_extract(fact_json,'$.name_tag'))
                WHERE projection_status='PROJECTED';
            CREATE INDEX IF NOT EXISTS mffu_fill_command_all
                ON mffu_broker_facts(account_session, correlation_status, json_extract(fact_json,'$.command_id'));
            CREATE INDEX IF NOT EXISTS mffu_fill_tag_all
                ON mffu_broker_facts(account_session, correlation_status, json_extract(fact_json,'$.name_tag'));
        """)
        self._hash_legacy_session_keys()
        self._initialize_profile_history_quarantine()
        # Do not infer a process restart from opening the database: another live
        # process may own an ATTEMPTED row. ATTEMPTED is already non-replayable;
        # owner-backed reconciliation can later resolve it to OBSERVED/REJECTED.

    def _account_key(self, account_session: str, *, write: bool = False) -> str:
        raw = MffuCommandJournal._label(account_session, "account session")
        if write and not re.fullmatch(r"mffu-profile-v2:[0-9a-f]{64}", raw):
            self._quarantine_profile_history()
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _initialize_profile_history_quarantine(self):
        """Persist whether pre-v2 session rows cannot be mapped to stable profiles."""
        with self._lock:
            marker = self._db.execute(
                "SELECT value FROM mffu_meta WHERE key=?", (self._PROFILE_HISTORY_META_KEY,),
            ).fetchone()
            if marker is not None:
                return
            self._db.execute("BEGIN IMMEDIATE")
            try:
                marker = self._db.execute(
                    "SELECT value FROM mffu_meta WHERE key=?", (self._PROFILE_HISTORY_META_KEY,),
                ).fetchone()
                if marker is None:
                    has_history = any(
                        self._db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
                        for table in self._SESSION_HISTORY_TABLES
                    )
                    value = self._PROFILE_HISTORY_QUARANTINED if has_history else self._PROFILE_HISTORY_CLEAR
                    self._db.execute(
                        "INSERT INTO mffu_meta(key,value) VALUES (?,?)",
                        (self._PROFILE_HISTORY_META_KEY, value),
                    )
                self._db.execute("COMMIT")
            except Exception:
                self._db.execute("ROLLBACK")
                raise

    def _quarantine_profile_history(self):
        with self._lock:
            self._db.execute(
                "INSERT INTO mffu_meta(key,value) VALUES (?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (self._PROFILE_HISTORY_META_KEY, self._PROFILE_HISTORY_QUARANTINED),
            )

    def profile_history_integrity(self) -> dict:
        """Return only the durable attribution state, never opaque session keys."""
        with self._lock:
            marker = self._db.execute(
                "SELECT value FROM mffu_meta WHERE key=?", (self._PROFILE_HISTORY_META_KEY,),
            ).fetchone()
        value = marker[0] if marker is not None else None
        if value == self._PROFILE_HISTORY_CLEAR:
            return {
                "status": value,
                "legacy_session_history_unattributed": False,
                "history_complete": False,
                "baseline_reconciled": False,
                "execution_authorized": False,
            }
        if value == self._PROFILE_HISTORY_QUARANTINED:
            return {
                "status": value,
                "legacy_session_history_unattributed": True,
                "history_complete": False,
                "baseline_reconciled": False,
                "execution_authorized": False,
            }
        return {
            "status": "PROFILE_HISTORY_STATE_UNAVAILABLE",
            "legacy_session_history_unattributed": True,
            "history_complete": False,
            "baseline_reconciled": False,
            "execution_authorized": False,
        }

    def _hash_legacy_session_keys(self):
        """Migrate pre-v1 raw account session labels to opaque hashes once."""
        marker = self._db.execute("SELECT value FROM mffu_meta WHERE key='account_session_hash_v1'").fetchone()
        if marker:
            return
        self._db.execute("BEGIN IMMEDIATE")
        try:
            for table in self._SESSION_HISTORY_TABLES:
                rows = self._db.execute(f"SELECT DISTINCT account_session FROM {table}").fetchall()
                for row in rows:
                    raw = row[0]
                    hashed = hashlib.sha256(raw.encode("utf-8")).hexdigest()
                    self._db.execute(f"UPDATE {table} SET account_session=? WHERE account_session=?", (hashed, raw))
            self._db.execute("INSERT INTO mffu_meta(key,value) VALUES ('account_session_hash_v1','1')")
            self._db.execute("COMMIT")
        except Exception:
            self._db.execute("ROLLBACK")
            raise

    def _ensure_capacity_locked(self, additional: int = 1):
        total = 0
        for table in ("mffu_commands", "mffu_command_transitions", "mffu_observations", "mffu_proposals", "mffu_proposal_terms", "mffu_route_intents", "mffu_dispatch_results", "mffu_broker_facts", "mffu_operation_observations", "mffu_strategy_execution_events", "mffu_strategy_positions"):
            total += self._db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        if total + additional > self.max_records:
            raise OverflowError("MFFU journal capacity reached; no records were evicted")

    @staticmethod
    def _reject_sensitive_keys(value):
        if isinstance(value, dict):
            for key, child in value.items():
                normalized = str(key).lower().replace("-", "_")
                if any(term in normalized for term in ("token", "password", "secret", "credential", "authorization", "api_key")):
                    raise ValueError("credential-like fields cannot be stored in the MFFU journal")
                MffuCommandJournal._reject_sensitive_keys(child)
        elif isinstance(value, list):
            for child in value:
                MffuCommandJournal._reject_sensitive_keys(child)

    @staticmethod
    def _label(value: str, field: str, maximum: int = 256) -> str:
        if not isinstance(value, str) or not value.strip() or len(value) > maximum or any(ord(c) < 32 for c in value):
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
        account_key = self._account_key(account_session, write=True)
        command_id = self._label(command_id, "command id")
        if not isinstance(payload, dict):
            raise ValueError("command payload must be an object")
        self._reject_sensitive_keys(payload)
        payload_json = self._json(payload)
        if len(payload_json.encode("utf-8")) > 16384:
            raise ValueError("command payload exceeds size limit")
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                row = self._db.execute(
                    "SELECT payload_json FROM mffu_commands WHERE account_session=? AND command_id=?",
                    (account_key, command_id),
                ).fetchone()
                if row is not None:
                    if row["payload_json"] != payload_json:
                        raise ValueError("command id was reused with different data")
                else:
                    self._ensure_capacity_locked(2)
                    self._db.execute(
                        "INSERT INTO mffu_commands VALUES (?, ?, ?, 'CREATED', 0)",
                        (account_key, command_id, payload_json),
                    )
                    self._db.execute(
                        "INSERT INTO mffu_command_transitions(account_session,command_id,revision,state,detail) "
                        "VALUES (?, ?, 0, 'CREATED', NULL)", (account_key, command_id),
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
        account_key = self._account_key(account_session, write=True)
        command_id = self._label(command_id, "command id")
        if state not in self._ALLOWED:
            raise ValueError("invalid command state")
        if detail is not None:
            detail = self._label(detail, "transition detail")
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                current = self._db.execute(
                    "SELECT state,payload_json FROM mffu_commands WHERE account_session=? AND command_id=?",
                    (account_key, command_id),
                ).fetchone()
                if current is None:
                    raise KeyError("unknown MFFU command")
                if state == "PREPARED":
                    if current["state"] != "DELIVERED":
                        raise ValueError("only a delivered command can be prepared")
                    self._validate_dispatch_payload(command_id, json.loads(current["payload_json"]))
                    detail = "NinjaTrader command wire shape validated; account risk gates remain separate"
                self._ensure_capacity_locked()
                self._transition_locked(account_key, command_id, state, detail)
                self._db.execute("COMMIT")
            except Exception:
                self._db.execute("ROLLBACK")
                raise
        return self.get(account_session, command_id)

    def get(self, account_session: str, command_id: str) -> dict:
        account_session = self._label(account_session, "account session")
        account_key = self._account_key(account_session)
        with self._lock:
            row = self._db.execute(
                "SELECT payload_json, state, revision FROM mffu_commands WHERE account_session=? AND command_id=?",
                (account_key, command_id),
            ).fetchone()
            if row is None:
                raise KeyError("unknown MFFU command")
            return {"account_session": account_session, "command_id": command_id,
                    "payload": json.loads(row["payload_json"]), "state": row["state"],
                    "revision": row["revision"], "automatic_replay_allowed": False,
                    "durable_storage": True}

    def claim_created(self, account_session: str, *, limit: int = 16) -> list[dict]:
        """Claim newly created commands once; a lost response requires manual reconciliation."""
        account_session = self._label(account_session, "account session")
        account_key = self._account_key(account_session, write=True)
        if type(limit) is not int or not 1 <= limit <= 16:
            raise ValueError("command claim limit must be between 1 and 16")
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                rows = self._db.execute(
                    "SELECT command_id,payload_json FROM mffu_commands "
                    "WHERE account_session=? AND state='CREATED' ORDER BY rowid LIMIT ?",
                    (account_key, limit),
                ).fetchall()
                self._ensure_capacity_locked(len(rows))
                for row in rows:
                    self._transition_locked(account_key, row["command_id"], "DELIVERED", "one-shot delivery claimed")
                self._db.execute("COMMIT")
            except Exception:
                self._db.execute("ROLLBACK")
                raise
        return [{
            "account_session": account_session,
            "command_id": row["command_id"],
            "payload": json.loads(row["payload_json"]),
            "state": "DELIVERED",
            "automatic_replay_allowed": False,
            "durable_storage": True,
        } for row in rows]


    @classmethod
    def _validate_dispatch_payload(cls, command_id: str, payload: dict) -> None:
        """Validate only the NinjaTrader command wire shape, not MFFU risk qualification."""
        if not isinstance(command_id, str) or not command_id or len("ICARUS-CMD-" + command_id) > 50:
            raise ValueError("command id cannot fit the NinjaTrader order-name correlation tag")
        if any(not (char.isascii() and (char.isalnum() or char in "._-")) for char in command_id):
            raise ValueError("command id contains unsupported NinjaTrader order-name characters")
        if not isinstance(payload, dict):
            raise ValueError("dispatch payload must be an object")
        operation = payload.get("operation")
        common = {"operation", "instrument"}
        if operation == "submit":
            required = common | {"action", "order_type", "quantity", "limit_price", "stop_price"}
            allowed = required | {"name"}
            if not required <= set(payload) or set(payload) - allowed:
                raise ValueError("invalid submit command fields")
            if not isinstance(payload["action"], str) or payload["action"] not in {"Buy", "Sell", "SellShort", "BuyToCover"}:
                raise ValueError("unsupported submit action")
            if not isinstance(payload["order_type"], str) or payload["order_type"] not in {
                "Market", "Limit", "StopMarket", "StopLimit",
            }:
                raise ValueError("unsupported submit order type")
            if type(payload["quantity"]) is not int or not 1 <= payload["quantity"] <= 10:
                raise ValueError("submit quantity is outside the NinjaTrader adapter bound")
            required_prices = {
                "Market": (False, False), "Limit": (True, False),
                "StopMarket": (False, True), "StopLimit": (True, True),
            }[payload["order_type"]]
            for key, required_price in zip(("limit_price", "stop_price"), required_prices):
                value = payload[key]
                if type(value) not in (int, float) or not 0 <= value < 1e15:
                    raise ValueError(f"{key} must be a nonnull nonnegative finite price")
                if (value > 0) is not required_price:
                    raise ValueError(f"{key} does not match submit order type")
            if "name" in payload:
                name = payload["name"]
                if name is not None:
                    if not isinstance(name, str):
                        raise ValueError("submit order name must be null or a string up to 50 characters")
                    try:
                        name_length = len(name.encode("utf-16-le")) // 2
                    except UnicodeEncodeError as exc:
                        raise ValueError("submit order name contains invalid Unicode") from exc
                    if name_length > 50:
                        raise ValueError("submit order name exceeds the NinjaTrader UTF-16 length limit")
        elif operation == "cancel":
            required = common | {"order_id"}
            if set(payload) != required:
                raise ValueError("invalid cancel command fields")
            cls._label(payload["order_id"], "order id", 128)
        elif operation == "change":
            required = common | {"order_id", "quantity", "limit_price", "stop_price"}
            if set(payload) != required:
                raise ValueError("invalid change command fields")
            cls._label(payload["order_id"], "order id", 128)
            if type(payload["quantity"]) is not int or not 1 <= payload["quantity"] <= 10:
                raise ValueError("change quantity is outside the NinjaTrader adapter bound")
            for key in ("limit_price", "stop_price"):
                value = payload[key]
                if type(value) not in (int, float) or not 0 <= value < 1e15:
                    raise ValueError(f"{key} must be a nonnull nonnegative finite price")
        elif operation == "flatten":
            if set(payload) != common:
                raise ValueError("invalid flatten command fields")
        else:
            raise ValueError("unsupported NinjaTrader command operation")
        instrument = cls._label(payload["instrument"], "instrument", 128)
        if instrument != payload["instrument"]:
            raise ValueError("instrument must use its canonical unpadded value")
        if operation in {"cancel", "change"}:
            order_id = cls._label(payload["order_id"], "order id", 128)
            if order_id != payload["order_id"]:
                raise ValueError("order id must use its canonical unpadded value")

    def claim_for_dispatch(self, account_session: str, *, limit: int = 16,
                           command_ids: list[str] | tuple[str, ...] | None = None) -> list[dict]:
        """Claim once, optionally restricted to commands admitted by the caller.

        Selecting IDs prevents another producer's CREATED rows from being sent
        by a consumer that has only checked its own commands. Admission and
        current account risk checks remain the caller's responsibility.
        """
        account_session = self._label(account_session, "account session")
        account_key = self._account_key(account_session, write=True)
        if type(limit) is not int or not 1 <= limit <= 16:
            raise ValueError("command dispatch limit must be between 1 and 16")
        selection = None
        if command_ids is not None:
            if type(command_ids) not in (list, tuple) or len(command_ids) > 16:
                raise ValueError("command selection must contain at most 16 exact IDs")
            selection = tuple(self._label(item, "command id") for item in command_ids)
            if selection != tuple(command_ids):
                raise ValueError("command selection must use exact unpadded IDs")
            if len(set(selection)) != len(selection):
                raise ValueError("command selection must contain unique IDs")
            if not selection:
                return []
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                selection_sql = ""
                parameters: list[str | int] = [account_key]
                if selection is not None:
                    selection_sql = " AND command_id IN (" + ",".join("?" for _ in selection) + ")"
                    parameters.extend(selection)
                parameters.append(limit)
                rows = self._db.execute(
                    "SELECT command_id,payload_json FROM mffu_commands "
                    "WHERE account_session=? AND state='CREATED'" + selection_sql + " ORDER BY rowid LIMIT ?",
                    parameters,
                ).fetchall()
                payloads = []
                rejected = []
                for row in rows:
                    payload = json.loads(row["payload_json"])
                    try:
                        self._validate_dispatch_payload(row["command_id"], payload)
                    except (ValueError, TypeError) as exc:
                        rejected.append((row, str(exc)[:96]))
                        continue
                    payloads.append((row, payload))
                self._ensure_capacity_locked(3 * len(payloads) + len(rejected))
                for row, reason in rejected:
                    self._transition_locked(
                        account_key, row["command_id"], "REJECTED",
                        "dispatch wire validation failed: " + reason,
                    )
                for row, payload in payloads:
                    self._transition_locked(account_key, row["command_id"], "DELIVERED", "one-shot dispatch claimed")
                    self._transition_locked(
                        account_key, row["command_id"], "PREPARED",
                        "NinjaTrader command wire shape validated; account risk gates remain separate",
                    )
                    self._transition_locked(
                        account_key, row["command_id"], "ATTEMPTED",
                        "dispatch response may have reached NinjaTrader; never replay",
                    )
                self._db.execute("COMMIT")
            except Exception:
                if self._db.in_transaction:
                    self._db.execute("ROLLBACK")
                raise
        return [{
            "account_session": account_session,
            "command_id": row["command_id"],
            "payload": payload,
            "state": "ATTEMPTED",
            "automatic_replay_allowed": False,
            "durable_storage": True,
        } for row, payload in payloads]

    def mark_attempted(self, account_session: str, command_id: str) -> dict:
        """Persist the no-retry boundary immediately before the broker submit call."""
        account_session = self._label(account_session, "account session")
        account_key = self._account_key(account_session, write=True)
        command_id = self._label(command_id, "command id")
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                row = self._db.execute(
                    "SELECT state,payload_json FROM mffu_commands WHERE account_session=? AND command_id=?",
                    (account_key, command_id),
                ).fetchone()
                if row is None:
                    raise KeyError("unknown MFFU command")
                if row["state"] == "ATTEMPTED":
                    self._db.execute("COMMIT")
                    return self.get(account_session, command_id)
                if row["state"] != "DELIVERED":
                    raise ValueError("only a delivered command can be marked attempted")
                try:
                    self._validate_dispatch_payload(command_id, json.loads(row["payload_json"]))
                except (ValueError, TypeError) as exc:
                    self._ensure_capacity_locked(1)
                    self._transition_locked(account_key, command_id, "REJECTED",
                                            "dispatch wire validation failed: " + str(exc)[:96])
                    self._db.execute("COMMIT")
                    raise ValueError("delivered command failed wire validation") from exc
                self._ensure_capacity_locked(2)
                self._transition_locked(
                    account_key, command_id, "PREPARED",
                    "NinjaTrader command wire shape validated; account risk gates remain separate",
                )
                self._transition_locked(account_key, command_id, "ATTEMPTED", "submit may have reached NinjaTrader; never replay")
                self._db.execute("COMMIT")
            except Exception:
                if self._db.in_transaction:
                    self._db.execute("ROLLBACK")
                raise
        return self.get(account_session, command_id)

    def transitions(self, account_session: str, command_id: str) -> list[dict]:
        account_key = self._account_key(account_session)
        with self._lock:
            rows = self._db.execute(
                "SELECT revision, state, detail FROM mffu_command_transitions "
                "WHERE account_session=? AND command_id=? ORDER BY revision",
                (account_key, command_id),
            ).fetchall()
        return [dict(row) for row in rows]

    def record_observation(self, account_session: str, kind: str, external_id: str, payload: dict) -> str:
        """Persist an idempotent readback receipt; return NEW, DUPLICATE, or CONFLICT."""
        account_session = self._account_key(account_session, write=True)
        kind = self._label(kind, "observation kind")
        external_id = self._label(external_id, "external id")
        payload_sha256 = self._observation_digest(payload)
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                row = self._db.execute(
                    "SELECT payload_sha256 FROM mffu_observations WHERE account_session=? AND kind=? AND external_id=?",
                    (account_session, kind, external_id),
                ).fetchone()
                if row is None:
                    self._ensure_capacity_locked()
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

    @staticmethod
    def _dispatch_timestamp(value) -> str:
        if (not isinstance(value, str) or re.fullmatch(
                r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,18})?Z", value) is None):
            raise ValueError("dispatch result timestamp must be UTC")
        try:
            parsed = datetime.fromisoformat(value[:-1] + "+00:00")
        except ValueError as exc:
            raise ValueError("dispatch result timestamp must be UTC") from exc
        if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(None):
            raise ValueError("dispatch result timestamp must be UTC")
        # Preserve sub-microsecond .NET timestamps when ordering the receipt.
        fraction = value[20:-1] if value[19:20] == "." else ""
        return value[:19] + "." + fraction.ljust(18, "0")

    def record_dispatch_result(self, account_session: str, event_id: str, result: dict) -> dict:
        """Record local invocation provenance; CALL_RETURNED never proves completion."""
        account_key = self._account_key(account_session, write=True)
        event_id = self._label(event_id, "dispatch event id", 128)
        expected = {"command_id", "operation", "instrument", "target_order_ids", "dispatch_status",
                    "dispatch_started_at_utc", "observed_at_utc"}
        if not isinstance(result, dict) or set(result) != expected:
            raise ValueError("invalid dispatch result fields")
        clean = {}
        for key in ("command_id", "operation", "instrument", "dispatch_status"):
            value = result[key]
            clean[key] = self._label(value, key, 128)
            if clean[key] != value:
                raise ValueError(f"dispatch result {key} must be canonical")
        if clean["operation"] not in {"submit", "cancel", "change", "flatten"}:
            raise ValueError("unsupported dispatch result operation")
        if clean["dispatch_status"] not in {"CALL_RETURNED", "OUTCOME_UNKNOWN", "REJECTED_BEFORE_CALL"}:
            raise ValueError("unsupported dispatch result status")
        targets = result["target_order_ids"]
        if not isinstance(targets, list) or len(targets) > 128:
            raise ValueError("invalid dispatch target order ids")
        validated_targets = []
        for target in targets:
            if self._label(target, "target order id", 128) != target:
                raise ValueError("target order id must be canonical")
            validated_targets.append(target)
        if validated_targets != sorted(set(validated_targets)):
            raise ValueError("dispatch target order ids must be unique and sorted")
        clean["target_order_ids"] = validated_targets
        observed = self._dispatch_timestamp(result["observed_at_utc"])
        started_value = result["dispatch_started_at_utc"]
        if clean["dispatch_status"] == "REJECTED_BEFORE_CALL":
            if started_value is not None:
                raise ValueError("rejected-before-call result cannot have a start time")
        elif started_value is None or self._dispatch_timestamp(started_value) > observed:
            raise ValueError("dispatch start time must precede observation")
        clean["dispatch_started_at_utc"] = started_value
        clean["observed_at_utc"] = result["observed_at_utc"]
        encoded = self._json(clean)
        digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
        command_id = clean["command_id"]
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                command = self._db.execute(
                    "SELECT state,payload_json FROM mffu_commands WHERE account_session=? AND command_id=?",
                    (account_key, command_id),
                ).fetchone()
                if command is None:
                    raise KeyError("unknown MFFU dispatch command")
                payload = json.loads(command["payload_json"])
                if any(payload.get(key) != clean[key] for key in ("operation", "instrument")):
                    raise ValueError("dispatch result does not match command operation/instrument")
                if clean["operation"] in {"cancel", "change"}:
                    allowed_targets = [[payload.get("order_id")]]
                    if clean["dispatch_status"] == "REJECTED_BEFORE_CALL":
                        allowed_targets.append([])
                    if validated_targets not in allowed_targets:
                        raise ValueError("dispatch result does not match target order")
                if clean["operation"] == "submit" and len(validated_targets) > 1:
                    raise ValueError("submit result has too many target orders")
                if self._db.execute(
                    "SELECT 1 FROM mffu_operation_observations WHERE account_session=? AND event_id=?",
                    (account_key, event_id),
                ).fetchone():
                    raise ValueError("dispatch event id already identifies an operation observation")
                existing = self._db.execute(
                    "SELECT event_id,command_id,result_json,digest FROM mffu_dispatch_results "
                    "WHERE account_session=? AND (event_id=? OR command_id=?)",
                    (account_key, event_id, command_id),
                ).fetchall()
                state = command["state"]
                if existing:
                    same = (len(existing) == 1 and existing[0]["event_id"] == event_id
                            and existing[0]["command_id"] == command_id
                            and existing[0]["digest"] == digest and existing[0]["result_json"] == encoded)
                    status = "DUPLICATE" if same else "CONFLICT"
                else:
                    attempted = self._db.execute(
                        "SELECT 1 FROM mffu_command_transitions WHERE account_session=? AND command_id=? "
                        "AND state='ATTEMPTED' LIMIT 1", (account_key, command_id),
                    ).fetchone()
                    if attempted is None:
                        raise ValueError("dispatch result requires an attempted command")
                    next_state = None
                    if state == "ATTEMPTED":
                        next_state = {"OUTCOME_UNKNOWN": "OUTCOME_UNKNOWN",
                                      "REJECTED_BEFORE_CALL": "REJECTED"}.get(clean["dispatch_status"])
                    self._ensure_capacity_locked(1 + int(next_state is not None))
                    self._db.execute("INSERT INTO mffu_dispatch_results"
                                     "(account_session,event_id,command_id,result_json,digest) VALUES (?, ?, ?, ?, ?)",
                                     (account_key, event_id, command_id, encoded, digest))
                    if next_state is not None:
                        self._transition_locked(account_key, command_id, next_state, "local dispatch result receipt")
                        state = next_state
                    status = "NEW"
                self._db.execute("COMMIT")
                return {"status": status, "event_id": event_id, "command_id": command_id,
                        "command_state": state, "execution_authorized": False}
            except Exception:
                self._db.execute("ROLLBACK")
                raise

    def dispatch_result(self, account_session: str, command_id: str) -> dict | None:
        account_key = self._account_key(account_session)
        command_id = self._label(command_id, "command id")
        with self._lock:
            row = self._db.execute(
                "SELECT result_json FROM mffu_dispatch_results WHERE account_session=? AND command_id=?",
                (account_key, command_id),
            ).fetchone()
        return None if row is None else json.loads(row["result_json"])

    def dispatch_results(self, account_session: str, *, limit: int = 64) -> list[dict]:
        if type(limit) is not int or not 1 <= limit <= 128:
            raise ValueError("dispatch result limit must be between 1 and 128")
        account_key = self._account_key(account_session)
        with self._lock:
            rows = self._db.execute(
                "SELECT result_json FROM mffu_dispatch_results WHERE account_session=? ORDER BY sequence DESC LIMIT ?",
                (account_key, limit),
            ).fetchall()
        return [json.loads(row["result_json"]) for row in reversed(rows)]

    def record_operation_observation(self, account_session: str, event_id: str, observation: dict) -> str:
        """Append a later native target-state sample. It cannot prove what caused that state.

        The dispatch ID links a sample to one exact invocation even after restart.
        No ordinary order callback, local API return or missing order resolves a command.
        """
        account_key = self._account_key(account_session, write=True)
        required = {"command_id", "dispatch_event_id", "operation", "instrument", "observed_at_utc",
                    "target_order_ids", "target_order_state", "quantity", "limit_price", "stop_price",
                    "open_order_count", "position_count"}
        if type(observation) is not dict or set(observation) != required:
            raise ValueError("invalid operation observation fields")
        if self._label(event_id, "operation event id", 128) != event_id:
            raise ValueError("operation event id must be canonical")
        command_id = observation["command_id"]
        if self._label(command_id, "operation command id", 128) != command_id:
            raise ValueError("operation command id must be canonical")
        observed = self._dispatch_timestamp(observation["observed_at_utc"])
        operation = observation["operation"]
        if operation == "flatten":
            raise ValueError("flatten observations require a contemporaneous broker inventory baseline")
        if operation not in ("cancel", "change"):
            raise ValueError("unsupported operation observation")
        # Copy the list once. It must equal the already validated dispatch targets exactly.
        targets = observation["target_order_ids"]
        if type(targets) is not list or len(targets) > 128 or any(type(t) is not str for t in targets):
            raise ValueError("invalid operation target order ids")
        sample = dict(observation, event_id=event_id, target_order_ids=targets.copy())
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                row = self._db.execute(
                    "SELECT d.event_id,d.result_json,c.payload_json,c.state FROM mffu_dispatch_results d "
                    "JOIN mffu_commands c USING(account_session,command_id) "
                    "WHERE d.account_session=? AND d.command_id=?", (account_key, command_id),
                ).fetchone()
                if row is None or row["event_id"] != sample["dispatch_event_id"]:
                    raise ValueError("operation observation requires the exact dispatch receipt")
                receipt = json.loads(row["result_json"])
                payload = json.loads(row["payload_json"])
                if (receipt["dispatch_status"] != "CALL_RETURNED"
                        or any(receipt[k] != sample[k] for k in ("command_id", "operation", "instrument", "target_order_ids"))
                        or observed <= self._dispatch_timestamp(receipt["observed_at_utc"])):
                    raise ValueError("operation observation does not follow its exact returned call")
                self._validate_dispatch_payload(command_id, payload)
                if (payload["operation"] != operation or payload["instrument"] != sample["instrument"]
                        or sample["target_order_ids"] != [payload["order_id"]]):
                    raise ValueError("operation observation does not match its command")
                expected_state = "Working" if operation == "change" else "Cancelled"
                if sample["target_order_state"] != expected_state:
                    raise ValueError("operation target state is unconfirmed")
                for key in ("quantity", "limit_price", "stop_price"):
                    value = sample[key]
                    if operation == "change":
                        if (type(value) not in (int, float) or (key == "quantity" and type(value) is not int)
                                or value != payload[key]):
                            raise ValueError("observed order terms differ from requested change")
                    elif value is not None:
                        raise ValueError("unexpected order terms for operation")
                for key in ("open_order_count", "position_count"):
                    value = sample[key]
                    if value is not None:
                        raise ValueError("invalid instrument inventory observation")
                encoded = self._json(sample)
                existing = self._db.execute(
                    "SELECT observation_json FROM mffu_operation_observations "
                    "WHERE account_session=? AND (event_id=? OR command_id=?)",
                    (account_key, event_id, command_id),
                ).fetchall()
                if existing:
                    status = "DUPLICATE" if len(existing) == 1 and existing[0][0] == encoded else "CONFLICT"
                elif row["state"] != "ATTEMPTED":
                    raise ValueError("operation observation requires an unresolved attempt")
                elif self._db.execute(
                    "SELECT 1 FROM mffu_dispatch_results WHERE account_session=? AND event_id=? "
                    "UNION ALL SELECT 1 FROM mffu_broker_facts WHERE account_session=? AND event_id=?",
                    (account_key, event_id, account_key, event_id),
                ).fetchone():
                    raise ValueError("operation event id is already in use")
                else:
                    self._ensure_capacity_locked()
                    self._db.execute(
                        "INSERT INTO mffu_operation_observations(account_session,event_id,command_id,observation_json) "
                        "VALUES (?,?,?,?)", (account_key, event_id, command_id, encoded),
                    )
                    status = "NEW"
                self._db.execute("COMMIT")
                return status
            except Exception:
                self._db.execute("ROLLBACK")
                raise

    def operation_observations(self, account_session: str, *, limit: int = 64) -> list[dict]:
        if type(limit) is not int or not 1 <= limit <= 128:
            raise ValueError("operation observation limit must be between 1 and 128")
        with self._lock:
            rows = self._db.execute(
                "SELECT observation_json FROM mffu_operation_observations "
                "WHERE account_session=? ORDER BY sequence DESC LIMIT ?", (self._account_key(account_session), limit),
            ).fetchall()
        return [json.loads(row[0]) for row in reversed(rows)]

    def record_route_intent(self, account_session: str, command_id: str, normalized_intent: dict) -> str:
        """Persist the immutable exact Simulation source intent without its raw session."""
        account_session = self._label(account_session, "account session")
        account_key = self._account_key(account_session, write=True)
        command_id = self._label(command_id, "command id")
        if not isinstance(normalized_intent, dict):
            raise ValueError("route intent must be an object")
        common = {"intent_id", "source", "account_session", "scope", "instrument", "operation"}
        fields = {
            "submit": {"action", "order_type", "quantity", "limit_price", "stop_price"},
            "cancel": {"order_id"},
            "change": {"order_id", "quantity", "limit_price", "stop_price"},
            "flatten": set(),
        }
        operation = normalized_intent.get("operation")
        if not isinstance(operation, str) or operation not in fields:
            raise ValueError("unsupported route intent operation")
        if set(normalized_intent) != common | fields[operation]:
            raise ValueError("invalid route intent fields")
        if any(type(value) not in (str, int, float) for value in normalized_intent.values()):
            raise ValueError("route intent fields must be flat scalar data")
        if normalized_intent["account_session"] != account_session or normalized_intent["scope"] != "Simulation":
            raise ValueError("route intent must bind the exact Simulation account session")
        for key in ("intent_id", "source", "account_session"):
            value = normalized_intent[key]
            if self._label(value, key, 128) != value:
                raise ValueError(f"route intent {key} must be canonical")
        payload = {key: normalized_intent[key] for key in {"operation", "instrument"} | fields[operation]}
        self._validate_dispatch_payload(command_id, payload)
        stored = {key: value for key, value in normalized_intent.items() if key != "account_session"}
        intent_json = self._json(stored)
        if len(intent_json.encode("utf-8")) > 16384:
            raise ValueError("route intent exceeds size limit")
        digest = hashlib.sha256(intent_json.encode("utf-8")).hexdigest()
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                row = self._db.execute(
                    "SELECT intent_json,digest FROM mffu_route_intents WHERE account_session=? AND command_id=?",
                    (account_key, command_id),
                ).fetchone()
                if row is None:
                    self._ensure_capacity_locked()
                    self._db.execute("INSERT INTO mffu_route_intents VALUES (?, ?, ?, ?)",
                                     (account_key, command_id, intent_json, digest))
                    result = "NEW"
                else:
                    result = "DUPLICATE" if row["digest"] == digest and row["intent_json"] == intent_json else "CONFLICT"
                self._db.execute("COMMIT")
                return result
            except Exception:
                self._db.execute("ROLLBACK")
                raise

    def route_intent(self, account_session: str, command_id: str) -> dict | None:
        """Retrieve the original Simulation intent, restoring only the caller's session."""
        account_session = self._label(account_session, "account session")
        account_key = self._account_key(account_session)
        command_id = self._label(command_id, "command id")
        with self._lock:
            row = self._db.execute(
                "SELECT intent_json,digest FROM mffu_route_intents WHERE account_session=? AND command_id=?",
                (account_key, command_id),
            ).fetchone()
        if row is None:
            return None
        if hashlib.sha256(row["intent_json"].encode("utf-8")).hexdigest() != row["digest"]:
            raise ValueError("stored route intent digest mismatch")
        return {**json.loads(row["intent_json"]), "account_session": account_session}

    @classmethod
    def _observation_digest(cls, payload):
        if not isinstance(payload, dict):
            raise ValueError("observation payload must be an object")
        encoded = cls._json(payload).encode("utf-8")
        if len(encoded) > 16384:
            raise ValueError("observation payload exceeds size limit")
        return hashlib.sha256(encoded).hexdigest()

    @classmethod
    def _strategy_terms(cls, method, args):
        """Keep only typed fields emitted by the emulator; exclude comments and alert text."""
        fields = {
            "entry": ("id", "direction", "qty", "limit"),
            "exit": ("id", "from_entry", "qty", "profit", "loss", "limit", "stop"),
            "close": ("entry_id",),
            "cancel": ("id",),
            "cancel_pending_entries": ("entry_ids",),
        }
        required = {
            "entry": ("id", "direction", "qty"),
            "exit": ("id", "from_entry"),
            "close": ("entry_id",),
            "cancel": ("id",),
            "cancel_pending_entries": ("entry_ids",),
        }
        if method not in fields or not isinstance(args, dict) or not all(k in args for k in required[method]):
            raise ValueError("incomplete strategy order terms")
        terms = {key: args[key] for key in fields[method] if key in args}
        for key, value in terms.items():
            if key in {"id", "from_entry", "entry_id"}:
                cls._label(value, key, 128)
            elif key == "entry_ids":
                if not isinstance(value, list) or not 1 <= len(value) <= 256:
                    raise ValueError("invalid pending entry IDs")
                for item in value:
                    cls._label(item, "entry ID", 128)
            elif key == "direction":
                if type(value) is not int or value not in (-1, 1):
                    raise ValueError("invalid entry direction")
            elif key == "qty":
                if not (value is None and method == "exit") and (type(value) is not int or value < 1):
                    raise ValueError("invalid order quantity")
            elif value is not None:
                cls._finite_number(value, key)
        return terms

    def record_strategy_proposal(self, account_session: str, intent: dict) -> dict:
        """Store a validated bridge intent, its terms and exact receipt as one transaction."""
        if (intent.get("schema_version") != "icarus.strategy-order-intent/1"
                or intent.get("execution_authorized") is not False):
            raise ValueError("unsupported strategy proposal envelope")
        terms = self._strategy_terms(intent["method"], intent["args"])
        direction = terms.get("direction")
        return self._record_proposal(
            account_session, intent["intent_id"], sequence=intent["sequence"], bar_index=intent["bar_index"],
            bar_ts=intent["bar_ts"], source=intent["source"], asset=intent["asset"], method=intent["method"],
            side="long" if direction == 1 else "short" if direction == -1 else None, quantity=terms.get("qty"),
            digest=self._observation_digest(intent), terms_json=self._json(terms),
        )

    def record_proposal(self, account_session, proposal_id, **fields):
        """Record a minimized proposal independently of a strategy observation."""
        return self._record_proposal(account_session, proposal_id, digest=None, terms_json=None, **fields)

    def _record_proposal(self, account_session: str, proposal_id: str, *, digest, terms_json, sequence: int, bar_index: int,
                        bar_ts: int | None, source: str, asset: str, method: str,
                        side: str | None = None, quantity: int | None = None,
                        command_id: str | None = None, name_tag: str | None = None) -> dict:
        account_key = self._account_key(account_session, write=True)
        proposal_id = self._label(proposal_id, "proposal id")
        source = self._label(source, "proposal source")
        asset = self._label(asset, "proposal asset").upper()
        method = self._label(method, "proposal method")
        side = None if side is None else self._label(side, "proposal side").lower()
        command_id = None if command_id is None else self._label(command_id, "command id")
        name_tag = None if name_tag is None else self._label(name_tag, "order name tag")
        if type(sequence) is not int or sequence < 1:
            raise ValueError("proposal sequence must be a positive integer")
        if type(bar_index) is not int or bar_index < -1:
            raise ValueError("proposal bar_index must be an integer >= -1")
        if bar_ts is not None and (type(bar_ts) is not int or bar_ts <= 0):
            raise ValueError("proposal bar_ts must be a positive integer or None")
        if side not in {None, "long", "short", "buy", "sell"}:
            raise ValueError("unsupported proposal side")
        if quantity is not None and (type(quantity) is not int or quantity < 1):
            raise ValueError("proposal quantity must be a positive integer or None")
        record = {
            "sequence": sequence, "bar_index": bar_index, "bar_ts": bar_ts,
            "source": source, "asset": asset, "method": method, "side": side,
            "quantity": quantity, "command_id": command_id, "name_tag": name_tag,
        }
        encoded = self._json(record)
        if len(encoded.encode("utf-8")) > 4096:
            raise ValueError("normalized proposal exceeds size limit")
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                row = self._db.execute(
                    "SELECT sequence,bar_index,bar_ts,source,asset,method,side,quantity,command_id,name_tag "
                    "FROM mffu_proposals WHERE account_session=? AND proposal_id=?",
                    (account_key, proposal_id),
                ).fetchone()
                if row is not None:
                    prior = {key: row[key] for key in record}
                    status = "DUPLICATE" if prior == record else "CONFLICT"
                else:
                    status = "NEW"
                if digest is not None and status != "CONFLICT":
                    status = self._record_strategy_terms_locked(account_key, proposal_id, status, digest, terms_json)
                if row is None and status != "CONFLICT":
                    self._ensure_capacity_locked()
                    self._db.execute(
                        "INSERT INTO mffu_proposals VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (account_key, proposal_id, sequence, bar_index, bar_ts, source, asset, method,
                         side, quantity, command_id, name_tag),
                    )
                self._db.execute("COMMIT")
            except Exception:
                self._db.execute("ROLLBACK")
                raise
        return {"status": status, "proposal_id": proposal_id,
                "account_session": account_session, "execution_authorized": False}

    def _record_strategy_terms_locked(self, account_key, proposal_id, status, digest, terms_json):
        key = (account_key, proposal_id)
        receipt = self._db.execute(
            "SELECT payload_sha256 FROM mffu_observations WHERE account_session=? AND kind='strategy_intent' AND external_id=?",
            key,
        ).fetchone()
        terms = self._db.execute(
            "SELECT terms_json FROM mffu_proposal_terms WHERE account_session=? AND proposal_id=?", key,
        ).fetchone()
        if (receipt and receipt[0] != digest) or (terms and terms[0] != terms_json):
            return "CONFLICT"
        # A legacy proposal with no receipt cannot establish the original pricing or targets.
        if receipt is None and (status == "DUPLICATE" or terms is not None):
            return "CONFLICT"
        if receipt is None:
            self._ensure_capacity_locked()
            self._db.execute("INSERT INTO mffu_observations VALUES (?,'strategy_intent',?,?)", (*key, digest))
        if terms is None:
            self._ensure_capacity_locked()
            self._db.execute("INSERT INTO mffu_proposal_terms VALUES (?,?,?)", (*key, terms_json))
        return "DUPLICATE" if receipt is not None else status

    def proposals(self, account_session: str) -> list[dict]:
        account_key = self._account_key(account_session)
        with self._lock:
            rows = self._db.execute(
                "SELECT p.proposal_id,sequence,bar_index,bar_ts,source,asset,method,side,quantity,command_id,name_tag,terms_json "
                "FROM mffu_proposals p LEFT JOIN mffu_proposal_terms USING(account_session,proposal_id) "
                "WHERE p.account_session=? ORDER BY sequence,p.proposal_id",
                (account_key,),
            ).fetchall()
        return [{"proposal_id": row["proposal_id"], "sequence": row["sequence"],
                 "bar_index": row["bar_index"], "bar_ts": row["bar_ts"],
                 "source": row["source"], "asset": row["asset"], "method": row["method"],
                 "side": row["side"], "quantity": row["quantity"],
                 "command_id": row["command_id"], "name_tag": row["name_tag"],
                 "order_terms": json.loads(row["terms_json"]) if row["terms_json"] is not None else None,
                 "execution_authorized": False}
                for row in rows]

    @staticmethod
    def _optional_label(value, field: str, maximum: int = 256):
        return None if value is None else MffuCommandJournal._label(value, field, maximum)

    @staticmethod
    def _finite_number(value, field: str):
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{field} must be finite numeric data or None")
        number = float(value)
        if not math.isfinite(number) or abs(number) >= 1e15:
            raise ValueError(f"{field} must be finite numeric data or None")
        return number

    def _matches_submit_locked(self, account_key, command_id, command, fact):
        payload = json.loads(command["payload_json"])
        if (command["state"] not in {"ATTEMPTED", "OUTCOME_UNKNOWN", "OBSERVED"}
                or payload.get("operation") != "submit" or not fact["order_id"]
                or type(payload.get("quantity")) is not int
                or any(fact.get(key) is None or fact[key] != payload.get(key)
                       for key in ("instrument", "action", "order_type", "quantity"))):
            return False
        dispatch = self._db.execute(
            "SELECT result_json FROM mffu_dispatch_results WHERE account_session=? AND command_id=?",
            (account_key, command_id),
        ).fetchone()
        if dispatch is not None:
            targets = json.loads(dispatch["result_json"])["target_order_ids"]
            if targets and targets != [fact["order_id"]]:
                return False
        pin = self._db.execute(
            "SELECT payload_sha256 FROM mffu_observations WHERE account_session=? "
            "AND kind='simulation_command_order' AND external_id=?", (account_key, command_id),
        ).fetchone()
        return pin is None or pin["payload_sha256"] == self._observation_digest(
            {"order_id": fact["order_id"], "instrument": fact["instrument"]}
        )

    def _proposal_commands_locked(self, account_key, proposal):
        return self._db.execute(
            """SELECT command_id, payload_json, state FROM mffu_commands
               WHERE account_session=? AND command_id=?
               UNION
               SELECT c.command_id, c.payload_json, c.state FROM mffu_route_intents r
               JOIN mffu_commands c USING (account_session, command_id)
               WHERE r.account_session=? AND json_extract(r.intent_json,'$.intent_id')=?
                 AND json_extract(r.intent_json,'$.source')=? LIMIT 2""",
            (account_key, proposal["command_id"], account_key, proposal["proposal_id"], proposal["source"]),
        ).fetchall()

    def _add_fits_locked(self, account_key, fact, *, command_id=None, proposal=None):
        # An explicit command ID or a Simulation source-intent receipt must
        # bind exactly one proposal to one submit before their fills can be combined.
        if proposal is not None:
            commands = self._proposal_commands_locked(account_key, proposal)
            if len(commands) > 1:
                return False
            if commands:
                command_id = commands[0]["command_id"]
                if not self._matches_submit_locked(account_key, command_id, commands[0], fact):
                    return False
        if command_id is not None:
            linked = self._db.execute(
                """SELECT * FROM mffu_proposals WHERE account_session=? AND command_id=?
                   UNION
                   SELECT p.* FROM mffu_route_intents r JOIN mffu_proposals p
                   ON p.account_session=r.account_session AND p.proposal_id=json_extract(r.intent_json,'$.intent_id')
                     AND p.source=json_extract(r.intent_json,'$.source')
                   WHERE r.account_session=? AND r.command_id=? LIMIT 2""",
                (account_key, command_id, account_key, command_id),
            ).fetchall()
            if len(linked) > 1:
                return False
            if linked:
                if (linked[0]["quantity"] != fact["quantity"]
                        or (proposal is None and len(self._proposal_commands_locked(account_key, linked[0])) != 1)):
                    return False
                proposal = linked[0]

        # Count each accepted Add once, even before strategy projection or after
        # a restart. A callback's broker order ID cannot establish a new budget.
        aliases = (None, None, None)
        if proposal is not None:
            aliases = (proposal["proposal_id"], proposal["command_id"], proposal["name_tag"])
        quantities = self._db.execute(
            """WITH matched(sequence) AS (
                SELECT sequence FROM mffu_broker_facts
                WHERE account_session=? AND correlation_status='MATCHED_TO_COMMAND'
                  AND json_extract(fact_json,'$.command_id')=?
                UNION
                SELECT sequence FROM mffu_broker_facts
                WHERE account_session=? AND correlation_status='MATCHED_TO_PROPOSAL'
                  AND json_extract(fact_json,'$.command_id') IN (?,?,?)
                UNION
                SELECT sequence FROM mffu_broker_facts
                WHERE account_session=? AND correlation_status='MATCHED_TO_PROPOSAL'
                  AND json_extract(fact_json,'$.name_tag') IN (?,?,?)
            )
            SELECT json_extract(fact_json,'$.execution_quantity') FROM matched
            JOIN mffu_broker_facts USING (sequence)
            WHERE event_id<>? AND fact_type='EXECUTION' AND json_extract(fact_json,'$.operation')='Add'""",
            (account_key, command_id, account_key, *aliases, account_key, *aliases, fact["event_id"]),
        )
        remaining = fact["quantity"] - fact["execution_quantity"]
        for (quantity,) in quantities:
            # Count migrated/legacy matched receipts regardless of projection
            # status. Missing deltas cannot establish remaining capacity.
            if type(quantity) is not int or not 1 <= quantity <= remaining:
                return False
            remaining -= quantity
        return True

    def _correlation_status_locked(self, account_key: str, fact: dict) -> str:
        command_id = fact["command_id"]
        name_tag = fact["name_tag"]
        if fact["fact_type"] == "EXECUTION" and fact["quantity"] is not None:
            if (fact["execution_quantity"] > fact["quantity"]
                    or (fact["filled"] is not None and fact["filled"] > fact["quantity"])):
                return "UNMATCHED"
        if command_id:
            command = self._db.execute(
                "SELECT payload_json,state FROM mffu_commands WHERE account_session=? AND command_id=?",
                (account_key, command_id),
            ).fetchone()
            if command is not None:
                if name_tag not in (None, "ICARUS-CMD-" + command_id):
                    return "UNMATCHED"
                if not self._matches_submit_locked(account_key, command_id, command, fact):
                    return "UNMATCHED"
                if fact["operation"] == "Add" and not self._add_fits_locked(account_key, fact, command_id=command_id):
                    return "UNMATCHED"
                return "MATCHED_TO_COMMAND"
        proposals = self._db.execute(
            "SELECT proposal_id,source,asset,method,side,quantity,command_id,name_tag FROM mffu_proposals "
            "WHERE account_session=? AND ((? IS NOT NULL AND (proposal_id=? OR command_id=? OR name_tag=?)) "
            "OR (? IS NOT NULL AND (proposal_id=? OR command_id=? OR name_tag=?)))",
            (account_key, command_id, command_id, command_id, command_id,
             name_tag, name_tag, name_tag, name_tag),
        ).fetchall()
        if proposals:
            if fact["fact_type"] == "EXECUTION":
                if len(proposals) != 1:
                    return "UNMATCHED"
                proposal = proposals[0]
                instrument_root = fact["instrument"].split(maxsplit=1)[0].upper()
                action_by_method_and_side = {
                    ("entry", "long"): "Buy", ("entry", "short"): "SellShort",
                    ("entry", "buy"): "Buy", ("entry", "sell"): "Sell",
                    ("exit", "long"): "Sell", ("exit", "short"): "BuyToCover",
                    ("exit", "buy"): "Sell", ("exit", "sell"): "BuyToCover",
                }
                expected_action = action_by_method_and_side.get((proposal["method"].lower(), proposal["side"]))
                if (instrument_root != proposal["asset"] or expected_action != fact["action"]
                        or type(proposal["quantity"]) is not int
                        or fact["quantity"] != proposal["quantity"]
                        or type(fact["execution_quantity"]) is not int
                        or not 1 <= fact["execution_quantity"] <= proposal["quantity"]):
                    return "UNMATCHED"
                if fact["operation"] == "Add" and not self._add_fits_locked(account_key, fact, proposal=proposal):
                    return "UNMATCHED"
            return "MATCHED_TO_PROPOSAL"
        return "UNMATCHED"

    def record_broker_fact(self, account_session: str, event_id: str, *, fact_type: str,
                           instrument: str, order_id: str | None = None,
                           command_id: str | None = None, name_tag: str | None = None,
                           execution_id: str | None = None, operation: str | None = None,
                           order_state: str | None = None, action: str | None = None,
                           order_type: str | None = None, quantity: int | None = None,
                           filled: int | None = None, execution_quantity: int | None = None,
                           price: int | float | None = None,
                           average_fill_price: int | float | None = None,
                           limit_price: int | float | None = None,
                           stop_price: int | float | None = None,
                           observed_at_utc: str | None = None) -> dict:
        """Append one normalized broker fact and update execution projection atomically.

        Order IDs are retained only as account-scoped observations. Event and execution
        identity are always scoped by the hashed account session; no order ID is a key.
        """
        account_key = self._account_key(account_session, write=True)
        event_id = self._label(event_id, "event id")
        fact_type = self._label(fact_type, "fact type").upper()
        if fact_type not in {"ORDER_OUTCOME", "EXECUTION"}:
            raise ValueError("unsupported broker fact type")
        instrument = self._label(instrument, "instrument")
        order_id = self._optional_label(order_id, "order id")
        command_id = self._optional_label(command_id, "command id")
        name_tag = self._optional_label(name_tag, "order name tag")
        execution_id = self._optional_label(execution_id, "execution id")
        order_state = self._optional_label(order_state, "order state", 64)
        action = self._optional_label(action, "order action", 64)
        order_type = self._optional_label(order_type, "order type", 64)
        if quantity is not None and (type(quantity) is not int or quantity < 1):
            raise ValueError("quantity must be a positive integer or None")
        if filled is not None and (type(filled) is not int or filled < 0):
            raise ValueError("filled must be a nonnegative integer or None")
        if (quantity is not None and filled is not None and filled > quantity
                and fact_type != "EXECUTION"):
            # Preserve overfilled execution callbacks as raw evidence;
            # correlation marks them UNMATCHED and blocks position projection.
            raise ValueError("filled cannot exceed quantity")
        price = self._finite_number(price, "price")
        average_fill_price = self._finite_number(average_fill_price, "average_fill_price")
        limit_price = self._finite_number(limit_price, "limit_price")
        stop_price = self._finite_number(stop_price, "stop_price")
        if observed_at_utc is not None:
            observed_at_utc = self._label(observed_at_utc, "observation time", 64)
            try:
                parsed_time = datetime.fromisoformat(observed_at_utc.replace("Z", "+00:00"))
            except ValueError as exc:
                raise ValueError("observed_at_utc must be an ISO-8601 UTC time") from exc
            if parsed_time.tzinfo is None or parsed_time.utcoffset() != timezone.utc.utcoffset(parsed_time):
                raise ValueError("observed_at_utc must be an ISO-8601 UTC time")
        if fact_type == "EXECUTION":
            if not execution_id or operation not in {"Add", "Update", "Remove", "Correction"}:
                raise ValueError("execution facts require execution_id and a known operation")
            if type(execution_quantity) is not int or execution_quantity < 0:
                raise ValueError("execution facts require a nonnegative integer execution_quantity")
            if operation != "Remove" and execution_quantity == 0:
                raise ValueError("zero execution_quantity is allowed only for Remove")
        elif execution_id is not None or operation is not None or execution_quantity is not None:
            raise ValueError("order outcome facts cannot carry execution fields")
        fact = {
            "fact_type": fact_type, "event_id": event_id, "instrument": instrument,
            "order_id": order_id, "command_id": command_id, "name_tag": name_tag,
            "execution_id": execution_id, "operation": operation, "order_state": order_state,
            "action": action, "order_type": order_type,
            "quantity": quantity, "filled": filled,
            "average_fill_price": average_fill_price, "limit_price": limit_price,
            "stop_price": stop_price, "observed_at_utc": observed_at_utc,
        }
        if fact_type == "EXECUTION":
            fact["execution_quantity"] = execution_quantity
        fact["price"] = price
        fact_json = self._json(fact)
        if len(fact_json.encode("utf-8")) > 4096:
            raise ValueError("normalized broker fact exceeds size limit")
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                if self._db.execute(
                    "SELECT 1 FROM mffu_operation_observations WHERE account_session=? AND event_id=?",
                    (account_key, event_id),
                ).fetchone():
                    raise ValueError("broker event id already identifies an operation observation")
                existing = self._db.execute(
                    "SELECT fact_type,fact_json,correlation_status,projection_status FROM mffu_broker_facts "
                    "WHERE account_session=? AND event_id=?", (account_key, event_id),
                ).fetchone()
                if existing:
                    same = existing["fact_type"] == fact_type and existing["fact_json"] == fact_json
                    status = "DUPLICATE" if same else "CONFLICT"
                    correlation_status = existing["correlation_status"]
                    projection_status = existing["projection_status"]
                else:
                    correlation_status = self._correlation_status_locked(account_key, fact)
                    projection_status = self._execution_projection_status_locked(account_key, fact) if fact_type == "EXECUTION" else "NOT_APPLICABLE"
                    additional_records = 1
                    if correlation_status == "MATCHED_TO_COMMAND" and command_id:
                        command_state = self._db.execute(
                            "SELECT state FROM mffu_commands WHERE account_session=? AND command_id=?",
                            (account_key, command_id),
                        ).fetchone()
                        if command_state is not None and command_state["state"] == "ATTEMPTED":
                            additional_records += 1
                    self._ensure_capacity_locked(additional_records)
                    self._db.execute(
                        "INSERT INTO mffu_broker_facts(account_session,event_id,fact_type,fact_json,correlation_status,projection_status) "
                        "VALUES (?,?,?,?,?,?)",
                        (account_key, event_id, fact_type, fact_json, correlation_status, projection_status),
                    )
                    status = "CONFLICT" if projection_status == "CONFLICT" else "NEW"
                    if fact_type == "EXECUTION" and projection_status != "CONFLICT":
                        self._apply_execution_fact_locked(account_key, fact, fact_json, correlation_status)

                if status == "NEW" and correlation_status == "MATCHED_TO_COMMAND" and command_id:
                    command = self._db.execute(
                        "SELECT state FROM mffu_commands WHERE account_session=? AND command_id=?",
                        (account_key, command_id),
                    ).fetchone()
                    if command is not None and command["state"] == "ATTEMPTED":
                        self._transition_locked(
                            account_key, command_id, "OBSERVED", f"broker event {event_id} observed"
                        )
                self._db.execute("COMMIT")
            except Exception:
                self._db.execute("ROLLBACK")
                raise
        return {"status": status, "event_id": event_id,
                "correlation_status": correlation_status,
                "projection_status": projection_status,
                "execution_authorized": False, "ledger_reconciled": False}

    def _execution_projection_status_locked(self, account_key: str, fact: dict) -> str:
        prior = self._db.execute(
            "SELECT active FROM mffu_execution_projection WHERE account_session=? AND execution_id=?",
            (account_key, fact["execution_id"]),
        ).fetchone()
        operation = fact["operation"]
        if operation == "Add":
            return "CONFLICT" if prior is not None else "PROJECTED"
        if prior is None or prior["active"] is None:
            return "UNMATCHED"
        if operation in {"Update", "Correction", "Remove"} and prior["active"] == 1:
            return "PROJECTED"
        return "UNMATCHED"

    def _apply_execution_fact_locked(self, account_key: str, fact: dict, fact_json: str, correlation_status: str):
        execution_id = fact["execution_id"]
        prior = self._db.execute(
            "SELECT active,correlation_status FROM mffu_execution_projection "
            "WHERE account_session=? AND execution_id=?", (account_key, execution_id),
        ).fetchone()
        operation = fact["operation"]
        if operation == "Add":
            if prior is not None:
                return
            projection_status = correlation_status
            active = 1
        elif operation in {"Update", "Correction", "Remove"} and (prior is None or prior["active"] is None):
            projection_status = "UNMATCHED"
            active = None
        elif operation == "Remove" and prior["active"] == 1:
            projection_status = correlation_status
            active = 0
        elif operation in {"Update", "Correction"} and prior["active"] == 1:
            projection_status = correlation_status
            active = 1
        else:
            projection_status = "UNMATCHED"
            active = None
        self._db.execute(
            "INSERT INTO mffu_execution_projection(account_session,execution_id,latest_event_id,active,correlation_status,fact_json) "
            "VALUES (?,?,?,?,?,?) ON CONFLICT(account_session,execution_id) DO UPDATE SET "
            "latest_event_id=excluded.latest_event_id,active=excluded.active, "
            "correlation_status=excluded.correlation_status,fact_json=excluded.fact_json",
            (account_key, execution_id, fact["event_id"], active, projection_status, fact_json),
        )

    def broker_facts(self, account_session: str, *, limit: int = 128) -> list[dict]:
        account_key = self._account_key(account_session)
        if type(limit) is not int or not 1 <= limit <= 512:
            raise ValueError("broker fact window limit must be between 1 and 512")
        with self._lock:
            rows = self._db.execute(
                "SELECT event_id,fact_type,fact_json,correlation_status,projection_status FROM mffu_broker_facts "
                "WHERE account_session=? ORDER BY sequence DESC LIMIT ?", (account_key, limit),
            ).fetchall()
        rows.reverse()
        return [{"event_id": row["event_id"], "fact_type": row["fact_type"],
                 "fact": json.loads(row["fact_json"]),
                 "correlation_status": row["correlation_status"],
                 "projection_status": row["projection_status"], "ledger_reconciled": False}
                for row in rows]

    def broker_fact(self, account_session: str, event_id: str) -> dict | None:
        """Return one canonical stored fact with no cross-session fallback."""
        account_key = self._account_key(account_session)
        event_id = self._label(event_id, "event id")
        with self._lock:
            row = self._db.execute(
                "SELECT fact_json FROM mffu_broker_facts WHERE account_session=? AND event_id=?",
                (account_key, event_id),
            ).fetchone()
        return None if row is None else json.loads(row["fact_json"])

    def broker_fact_count(self, account_session: str) -> int:
        account_key = self._account_key(account_session)
        with self._lock:
            row = self._db.execute(
                "SELECT COUNT(*) FROM mffu_broker_facts WHERE account_session=?", (account_key,),
            ).fetchone()
        return int(row[0])

    def apply_strategy_execution_add(self, account_session: str, event_id: str) -> dict:
        """Apply one correlated Add execution to the isolated MFFU net position.

        Update, Correction, and Remove arithmetic remains blocked pending a
        verified NinjaTrader provider contract. This projection is event evidence,
        not a complete account baseline or a dollar P&L ledger.
        """
        account_key = self._account_key(account_session, write=True)
        event_id = self._label(event_id, "event id")
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                row = self._db.execute(
                    "SELECT fact_type,fact_json,correlation_status,projection_status FROM mffu_broker_facts "
                    "WHERE account_session=? AND event_id=?", (account_key, event_id),
                ).fetchone()
                if row is None:
                    raise KeyError("unknown MFFU broker event")
                if row["fact_type"] != "EXECUTION":
                    raise ValueError("only execution facts can update MFFU position projection")
                fact = json.loads(row["fact_json"])
                if fact["operation"] != "Add":
                    self._db.execute("COMMIT")
                    return {"status": "BLOCKED_UNSUPPORTED_EXECUTION_OPERATION", "execution_authorized": False,
                            "ledger_reconciled": False, "baseline_reconciled": False}
                if row["correlation_status"] not in {"MATCHED_TO_COMMAND", "MATCHED_TO_PROPOSAL"}:
                    self._db.execute("COMMIT")
                    return {"status": "UNMATCHED", "execution_authorized": False,
                            "ledger_reconciled": False, "baseline_reconciled": False}
                action_sign = {"Buy": 1, "BuyToCover": 1, "Sell": -1, "SellShort": -1}.get(fact.get("action"))
                quantity = fact.get("execution_quantity")
                price = fact["price"]
                if (action_sign is None or type(quantity) is not int or not 1 <= quantity <= 100000
                        or type(price) not in (int, float) or not math.isfinite(price) or price <= 0):
                    self._db.execute("COMMIT")
                    return {"status": "BLOCKED_INVALID_EXECUTION", "execution_authorized": False,
                            "ledger_reconciled": False, "baseline_reconciled": False}
                instrument = self._label(fact["instrument"], "instrument")
                semantic_fact = {key: fact[key] for key in (
                    "execution_id", "command_id", "name_tag", "instrument", "order_id", "action",
                    "execution_quantity", "price", "operation",
                )}
                digest = hashlib.sha256(self._json(semantic_fact).encode("utf-8")).hexdigest()
                existing = self._db.execute(
                    "SELECT fact_sha256,instrument,signed_quantity,event_id FROM mffu_strategy_execution_events "
                    "WHERE account_session=? AND execution_id=?", (account_key, fact["execution_id"]),
                ).fetchone()
                if existing is not None:
                    status = "DUPLICATE" if existing["fact_sha256"] == digest else "CONFLICT"
                    position = self._db.execute(
                        "SELECT net_quantity FROM mffu_strategy_positions WHERE account_session=? AND instrument=?",
                        (account_key, existing["instrument"]),
                    ).fetchone()
                    self._db.execute("COMMIT")
                    return {"status": status, "execution_id": fact["execution_id"],
                            "instrument": existing["instrument"], "net_quantity": position[0] if position else 0,
                            "execution_authorized": False, "ledger_reconciled": False,
                            "baseline_reconciled": False}
                # A pending fact may have been admitted under an older quantity rule.
                if (row["projection_status"] != "PROJECTED"
                        or self._correlation_status_locked(account_key, fact) != row["correlation_status"]):
                    self._db.execute("COMMIT")
                    return {"status": "BLOCKED_UNMATCHED_EXECUTION", "execution_authorized": False,
                            "ledger_reconciled": False, "baseline_reconciled": False}
                if self._db.execute(
                    "SELECT 1 FROM mffu_strategy_execution_events WHERE account_session=? AND event_id=?",
                    (account_key, event_id),
                ).fetchone():
                    self._db.execute("COMMIT")
                    return {"status": "CONFLICT", "execution_authorized": False,
                            "ledger_reconciled": False, "baseline_reconciled": False}
                signed_quantity = action_sign * quantity
                position = self._db.execute(
                    "SELECT net_quantity FROM mffu_strategy_positions WHERE account_session=? AND instrument=?",
                    (account_key, instrument),
                ).fetchone()
                net_quantity = (position[0] if position else 0) + signed_quantity
                self._ensure_capacity_locked(1 + int(position is None))
                self._db.execute(
                    "INSERT INTO mffu_strategy_execution_events VALUES (?,?,?,?,?,?)",
                    (account_key, fact["execution_id"], event_id, digest, instrument, signed_quantity),
                )
                self._db.execute(
                    "INSERT INTO mffu_strategy_positions VALUES (?,?,?,?) "
                    "ON CONFLICT(account_session,instrument) DO UPDATE SET "
                    "net_quantity=excluded.net_quantity,last_event_id=excluded.last_event_id",
                    (account_key, instrument, net_quantity, event_id),
                )
                self._db.execute("COMMIT")
                return {"status": "NEW", "execution_id": fact["execution_id"], "instrument": instrument,
                        "signed_quantity": signed_quantity, "net_quantity": net_quantity,
                        "execution_authorized": False, "ledger_reconciled": False,
                        "baseline_reconciled": False}
            except Exception:
                self._db.execute("ROLLBACK")
                raise

    def strategy_positions(self, account_session: str) -> list[dict]:
        """Return the partial event-derived MFFU net quantity view, never P&L."""
        account_key = self._account_key(account_session)
        with self._lock:
            rows = self._db.execute(
                "SELECT instrument,net_quantity,last_event_id FROM mffu_strategy_positions "
                "WHERE account_session=? ORDER BY instrument", (account_key,),
            ).fetchall()
        return [{"instrument": row["instrument"], "net_quantity": row["net_quantity"],
                 "last_event_id": row["last_event_id"], "ledger_reconciled": False,
                 "baseline_reconciled": False, "execution_authorized": False}
                for row in rows]

    def execution_projection(self, account_session: str, execution_id: str) -> dict:
        account_key = self._account_key(account_session)
        execution_id = self._label(execution_id, "execution id")
        with self._lock:
            row = self._db.execute(
                "SELECT latest_event_id,active,correlation_status,fact_json FROM mffu_execution_projection "
                "WHERE account_session=? AND execution_id=?", (account_key, execution_id),
            ).fetchone()
        if row is None:
            raise KeyError("unknown execution projection")
        return {"execution_id": execution_id, "latest_event_id": row["latest_event_id"],
                "active": None if row["active"] is None else bool(row["active"]),
                "correlation_status": row["correlation_status"],
                "fact": json.loads(row["fact_json"]), "ledger_reconciled": False}

    def observation_count(self, account_session: str, kind: str | None = None) -> int:
        account_session = self._account_key(account_session)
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
