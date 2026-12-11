"""Durable fail-closed receipts for MFFU commands and readback events.

This module records protocol state only. It does not authorize or dispatch orders.
ATTEMPTED commands remain non-replayable until explicit reconciliation resolves them.
"""
from __future__ import annotations

import json
import hashlib
import math
import os
import sqlite3
import threading
from pathlib import Path
from datetime import datetime, timezone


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

    def __init__(self, path: str | Path, *, max_records: int = 100_000):
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("MFFU command journal requires durable file-backed storage")
        if type(max_records) is not int or max_records < 1:
            raise ValueError("max_records must be a positive integer")
        self.max_records = max_records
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
        self._hash_legacy_session_keys()
        # Do not infer a process restart from opening the database: another live
        # process may own an ATTEMPTED row. ATTEMPTED is already non-replayable;
        # owner-backed reconciliation can later resolve it to OBSERVED/REJECTED.

    @staticmethod
    def _account_key(account_session: str) -> str:
        raw = MffuCommandJournal._label(account_session, "account session")
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _hash_legacy_session_keys(self):
        """Migrate pre-v1 raw account session labels to opaque hashes once."""
        marker = self._db.execute("SELECT value FROM mffu_meta WHERE key='account_session_hash_v1'").fetchone()
        if marker:
            return
        tables = (
            "mffu_commands", "mffu_command_transitions", "mffu_observations",
            "mffu_proposals", "mffu_broker_facts", "mffu_execution_projection",
        )
        self._db.execute("BEGIN IMMEDIATE")
        try:
            for table in tables:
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
        for table in ("mffu_commands", "mffu_command_transitions", "mffu_observations", "mffu_proposals", "mffu_proposal_terms", "mffu_broker_facts"):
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
        account_key = self._account_key(account_session)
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
        account_key = self._account_key(account_session)
        command_id = self._label(command_id, "command id")
        if state not in self._ALLOWED:
            raise ValueError("invalid command state")
        if detail is not None:
            detail = self._label(detail, "transition detail")
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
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
        account_session = self._account_key(account_session)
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
            side={1: "long", -1: "short"}.get(direction), quantity=terms.get("qty"),
            digest=self._observation_digest(intent), terms_json=self._json(terms),
        )

    def record_proposal(self, account_session, proposal_id, **fields):
        """Record a minimized proposal independently of a strategy observation."""
        return self._record_proposal(account_session, proposal_id, digest=None, terms_json=None, **fields)

    def _record_proposal(self, account_session: str, proposal_id: str, *, digest, terms_json, sequence: int, bar_index: int,
                        bar_ts: int | None, source: str, asset: str, method: str,
                        side: str | None = None, quantity: int | None = None,
                        command_id: str | None = None, name_tag: str | None = None) -> dict:
        account_key = self._account_key(account_session)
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

    def _correlation_status_locked(self, account_key: str, command_id: str | None, name_tag: str | None) -> str:
        if command_id and self._db.execute(
            "SELECT 1 FROM mffu_commands WHERE account_session=? AND command_id=?",
            (account_key, command_id),
        ).fetchone():
            return "MATCHED_TO_COMMAND"
        if command_id and self._db.execute(
            "SELECT 1 FROM mffu_proposals WHERE account_session=? AND "
            "(proposal_id=? OR command_id=? OR name_tag=?) LIMIT 1",
            (account_key, command_id, command_id, command_id),
        ).fetchone():
            return "MATCHED_TO_PROPOSAL"
        if name_tag and self._db.execute(
            "SELECT 1 FROM mffu_proposals WHERE account_session=? AND "
            "(proposal_id=? OR command_id=? OR name_tag=?) LIMIT 1",
            (account_key, name_tag, name_tag, name_tag),
        ).fetchone():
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
        account_key = self._account_key(account_session)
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
        if quantity is not None and filled is not None and filled > quantity:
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
                    correlation_status = self._correlation_status_locked(account_key, command_id, name_tag)
                    projection_status = self._execution_projection_status_locked(account_key, fact) if fact_type == "EXECUTION" else "NOT_APPLICABLE"
                    self._ensure_capacity_locked()
                    self._db.execute(
                        "INSERT INTO mffu_broker_facts(account_session,event_id,fact_type,fact_json,correlation_status,projection_status) "
                        "VALUES (?,?,?,?,?,?)",
                        (account_key, event_id, fact_type, fact_json, correlation_status, projection_status),
                    )
                    status = "CONFLICT" if projection_status == "CONFLICT" else "NEW"
                    if fact_type == "EXECUTION" and projection_status != "CONFLICT":
                        self._apply_execution_fact_locked(account_key, fact, fact_json, correlation_status)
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

    def broker_facts(self, account_session: str) -> list[dict]:
        account_key = self._account_key(account_session)
        with self._lock:
            rows = self._db.execute(
                "SELECT event_id,fact_type,fact_json,correlation_status,projection_status FROM mffu_broker_facts "
                "WHERE account_session=? ORDER BY sequence", (account_key,),
            ).fetchall()
        return [{"event_id": row["event_id"], "fact_type": row["fact_type"],
                 "fact": json.loads(row["fact_json"]),
                 "correlation_status": row["correlation_status"],
                 "projection_status": row["projection_status"], "ledger_reconciled": False}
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
