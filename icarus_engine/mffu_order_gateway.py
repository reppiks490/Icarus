"""Fail-closed durable MFFU order command and broker-event ledger contract.

This module deliberately does not connect to NinjaTrader or submit orders. It
provides a durable contract for a separately qualified AddOn/server transport.
Every instance starts disarmed; observed events do not become authoritative
strategy state without an explicit reconciliation receipt.
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator


class GatewayError(RuntimeError):
    """Base exception for rejected or inconsistent gateway operations."""


class GatewayDisabled(GatewayError):
    """Raised when a caller attempts a command while execution is disabled."""


class IdentityConflict(GatewayError):
    """Raised when a durable identity is reused with different content."""


class InvalidTransition(GatewayError):
    """Raised when a command or broker event violates its lifecycle."""


_COMMANDS = {"SUBMIT", "CANCEL", "CHANGE", "FLATTEN"}
_COMMAND_STATES = {
    "QUEUED", "SENT", "ACKNOWLEDGED", "ACCEPTED", "WORKING", "PART_FILLED", "FILLED",
    "CANCEL_PENDING", "CHANGE_PENDING", "RECONCILIATION_REQUIRED", "REJECTED", "CANCELLED", "COMPLETE",
}
_EVENTS = {"ORDER_ACK", "ORDER_REJECT", "ORDER_UPDATE", "EXECUTION_ADD", "EXECUTION_UPDATE", "EXECUTION_REMOVE"}
_LIMITS = {"commands": 25_000, "broker_events": 100_000, "executions": 100_000,
           "reconciliation_receipts": 10_000, "strategy_intents": 100_000}
_ORDER_TYPES = {"MARKET", "LIMIT", "STOP_MARKET", "STOP_LIMIT"}
_MAX_JSON_BYTES = 16_384


def _canonical(value: Any) -> str:
    try:
        encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("payload must be finite JSON data") from exc
    if len(encoded.encode("utf-8")) > _MAX_JSON_BYTES:
        raise ValueError("payload exceeds the durable gateway size limit")
    return encoded


def _required_text(value: Any, field: str, max_length: int = 128) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > max_length:
        raise ValueError(f"{field} is invalid")
    return value.strip()


def _positive_int(value: Any, field: str) -> int:
    if type(value) is not int or value <= 0:
        raise ValueError(f"{field} must be a positive integer")
    return value


def sanitize_strategy_intent_args(method: str, args: dict[str, Any]) -> dict[str, Any]:
    """Retain only order-relevant strategy fields; discard comments/unknown keys."""
    allowed = {
        "entry": {"id", "direction", "qty", "limit"},
        "exit": {"id", "from_entry", "qty", "profit", "loss", "limit", "stop"},
        "close": {"entry_id"},
        "cancel": {"id"},
        "cancel_pending_entries": {"entry_ids"},
    }
    if method not in allowed or not isinstance(args, dict):
        raise ValueError("unsupported strategy intent arguments")
    safe = {key: args[key] for key in allowed[method] if key in args}
    for key in ("id", "from_entry", "entry_id"):
        if key in safe:
            _required_text(safe[key], key, 128)
            if any(ord(char) < 32 for char in safe[key]):
                raise ValueError(f"strategy {key} contains a control character")
    if "direction" in safe and (type(safe["direction"]) is not int or safe["direction"] not in {-1, 1}):
        raise ValueError("strategy direction must be -1 or 1")
    if "qty" in safe and safe["qty"] is not None:
        _positive_int(safe["qty"], "qty")
    for key in ("limit", "stop", "profit", "loss"):
        if key in safe and safe[key] is not None:
            value = safe[key]
            if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"strategy {key} must be finite and positive")
    if "entry_ids" in safe:
        ids = safe["entry_ids"]
        if (not isinstance(ids, list) or len(ids) > 256
                or any(not isinstance(item, str) or not item.strip() or len(item) > 128
                       or any(ord(char) < 32 for char in item) for item in ids)):
            raise ValueError("strategy entry_ids are invalid")
        safe["entry_ids"] = sorted(set(item.strip() for item in ids))
    return safe


class MffuOrderGateway:
    """Durable command/outcome store; no broker I/O is performed here.

    `queue_enabled` is an explicit constructor gate and defaults to False.
    Enabling it only permits the caller to persist a Simulation command; a
    transport must be separately implemented and qualified.
    """

    def __init__(self, path: str | Path, *, queue_enabled: bool = False, qualification_verifier=None,
                 command_policy_verifier=None, order_resolver=None):
        self.path = str(path)
        self.queue_enabled = queue_enabled is True
        self.qualification_verifier = qualification_verifier if callable(qualification_verifier) else None
        self.command_policy_verifier = command_policy_verifier if callable(command_policy_verifier) else None
        self.order_resolver = order_resolver if callable(order_resolver) else None
        if self.path == ":memory:":
            raise ValueError("use a durable file path; per-operation connections cannot retain :memory: state")
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS commands (
                    command_id TEXT PRIMARY KEY,
                    idempotency_key TEXT NOT NULL UNIQUE,
                    account_name TEXT NOT NULL,
                    account_mode TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    payload_sha256 TEXT NOT NULL,
                    qualification_json TEXT NOT NULL,
                    qualification_sha256 TEXT NOT NULL,
                    policy_json TEXT NOT NULL,
                    policy_sha256 TEXT NOT NULL,
                    state TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS broker_events (
                    event_id TEXT PRIMARY KEY,
                    command_id TEXT NOT NULL REFERENCES commands(command_id),
                    event_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    payload_sha256 TEXT NOT NULL,
                    received_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS executions (
                    execution_id TEXT PRIMARY KEY,
                    command_id TEXT NOT NULL REFERENCES commands(command_id),
                    account_name TEXT NOT NULL,
                    instrument TEXT NOT NULL,
                    side TEXT NOT NULL,
                    quantity INTEGER NOT NULL,
                    price REAL NOT NULL,
                    state TEXT NOT NULL,
                    last_event_id TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS reconciliation_receipts (
                    receipt_id TEXT PRIMARY KEY,
                    account_name TEXT NOT NULL,
                    source_revision TEXT NOT NULL,
                    baseline_sha256 TEXT NOT NULL,
                    ledger_sha256 TEXT NOT NULL,
                    reconciled_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS strategy_intents (
                    intent_id TEXT PRIMARY KEY,
                    account_name TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    payload_sha256 TEXT NOT NULL,
                    received_at REAL NOT NULL
                );
                """
            )

    @contextmanager
    def _connect(self, *, timeout: float = 10.0) -> Iterator[sqlite3.Connection]:
        if type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("SQLite timeout must be finite and positive")
        db = sqlite3.connect(self.path, timeout=timeout, isolation_level="IMMEDIATE")
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute(f"PRAGMA busy_timeout={int(timeout * 1000)}")
        try:
            yield db
            if db.in_transaction:
                db.commit()
        except Exception:
            if db.in_transaction:
                db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def _ensure_capacity(db: sqlite3.Connection, table: str) -> None:
        limit = _LIMITS[table]
        count = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        if count >= limit:
            raise GatewayDisabled(f"durable {table} capacity reached; refusing to discard evidence")

    def _qualified_simulation(self, account_name: Any, account_mode: Any, qualification: Any) -> tuple[str, dict[str, Any]]:
        account = _required_text(account_name, "account_name")
        if account_mode != "Simulation":
            raise GatewayDisabled("only a NinjaTrader Simulation account is eligible")
        if self.qualification_verifier is None:
            raise GatewayDisabled("server-owned qualification verifier is not configured")
        try:
            verified = self.qualification_verifier(account, qualification)
        except Exception as exc:
            raise GatewayDisabled("qualification receipt verification failed") from exc
        if not isinstance(verified, dict) or verified.get("verified") is not True:
            raise GatewayDisabled("a server-verified qualification receipt is required")
        required = {
            "account_name": account,
            "account_mode": "Simulation",
            "rules_qualified": True,
            "risk_inputs_qualified": True,
            "products_qualified": True,
            "news_controls_qualified": True,
            "flatten_controls_qualified": True,
            "sdk_qualified": True,
            "owner_simulation_e2e": True,
        }
        if any(verified.get(key) != value for key, value in required.items()):
            raise GatewayDisabled("qualification receipt is incomplete or mismatched")
        _required_text(verified.get("source_revision"), "source_revision", 64)
        _required_text(verified.get("receipt_id"), "receipt_id", 128)
        issued, expires = verified.get("issued_at"), verified.get("expires_at")
        now = time.time()
        if (type(issued) not in (int, float) or type(expires) not in (int, float)
                or not math.isfinite(issued) or not math.isfinite(expires)
                or issued > now or expires < now or expires <= issued or expires - issued > 300):
            raise GatewayDisabled("qualification receipt is expired or outside the allowed validity window")
        eligible = verified.get("eligible_instruments")
        max_by_instrument = verified.get("max_contracts_by_instrument")
        if (not isinstance(eligible, list) or not eligible
                or not isinstance(max_by_instrument, dict)
                or any(not isinstance(item, str) or not item for item in eligible)
                or any(type(value) is not int or value <= 0 for value in max_by_instrument.values())):
            raise GatewayDisabled("qualified instrument and size limits are missing")
        receipt_fields = set(required) | {
            "verified", "receipt_id", "source_revision", "issued_at", "expires_at",
            "eligible_instruments", "max_contracts_by_instrument",
        }
        sanitized = {key: verified[key] for key in receipt_fields if key in verified}
        return account, sanitized

    @staticmethod
    def _validate_command(kind: str, payload: dict[str, Any], account: str) -> None:
        schemas = {
            "SUBMIT": {"account_name", "instrument", "side", "quantity", "order_type", "limit_price", "stop_price"},
            "CANCEL": {"account_name", "target_order_id"},
            "CHANGE": {"account_name", "target_order_id", "quantity", "limit_price", "stop_price"},
            "FLATTEN": {"account_name", "scope", "instrument"},
        }
        if set(payload) - schemas[kind]:
            raise ValueError("command payload contains unsupported fields")
        if payload.get("account_name") != account:
            raise ValueError("command payload must be scoped to the qualified account")
        if kind == "SUBMIT":
            _required_text(payload.get("instrument"), "instrument", 32)
            if payload.get("side") not in {"BUY", "SELL"}:
                raise ValueError("submit side must be BUY or SELL")
            _positive_int(payload.get("quantity"), "quantity")
            order_type = payload.get("order_type")
            if order_type not in _ORDER_TYPES:
                raise ValueError("unsupported order_type")
            if order_type == "MARKET" and ({"limit_price", "stop_price"} & set(payload)):
                raise ValueError("MARKET orders cannot carry price fields")
            if order_type == "LIMIT" and "stop_price" in payload:
                raise ValueError("LIMIT orders cannot carry stop_price")
            if order_type == "STOP_MARKET" and "limit_price" in payload:
                raise ValueError("STOP_MARKET orders cannot carry limit_price")
            if order_type == "STOP_LIMIT" and not {"limit_price", "stop_price"}.issubset(payload):
                raise ValueError("STOP_LIMIT requires both limit_price and stop_price")
            if order_type in {"LIMIT", "STOP_LIMIT"}:
                price = payload.get("limit_price")
                if type(price) not in (int, float) or not math.isfinite(price) or price <= 0:
                    raise ValueError("limit_price must be finite and positive")
            if order_type in {"STOP_MARKET", "STOP_LIMIT"}:
                price = payload.get("stop_price")
                if type(price) not in (int, float) or not math.isfinite(price) or price <= 0:
                    raise ValueError("stop_price must be finite and positive")
        elif kind in {"CANCEL", "CHANGE"}:
            _required_text(payload.get("target_order_id"), "target_order_id")
            if kind == "CHANGE":
                changes = {key for key in ("quantity", "limit_price", "stop_price") if key in payload}
                if not changes:
                    raise ValueError("change requires at least one supported replacement field")
                if "quantity" in payload:
                    _positive_int(payload["quantity"], "quantity")
                for field in ("limit_price", "stop_price"):
                    if field in payload and (type(payload[field]) not in (int, float)
                                             or not math.isfinite(payload[field]) or payload[field] <= 0):
                        raise ValueError(f"{field} must be finite and positive")
        elif kind == "FLATTEN":
            scope = payload.get("scope")
            if scope not in {"ACCOUNT", "INSTRUMENT"}:
                raise ValueError("flatten scope must be ACCOUNT or INSTRUMENT")
            if scope == "INSTRUMENT":
                _required_text(payload.get("instrument"), "instrument", 32)

    def enqueue(
        self,
        *,
        command_id: str,
        idempotency_key: str,
        account_name: str,
        account_mode: str,
        kind: str,
        payload: dict[str, Any],
        qualification: dict[str, Any] | None = None,
        now: float | None = None,
    ) -> dict[str, Any]:
        """Persist a Simulation command only when every explicit gate is met."""
        if not self.queue_enabled:
            raise GatewayDisabled("order command queue is disabled")
        account, verified = self._qualified_simulation(account_name, account_mode, qualification)
        command_id = _required_text(command_id, "command_id")
        idempotency_key = _required_text(idempotency_key, "idempotency_key")
        if kind not in _COMMANDS:
            raise ValueError("unsupported command kind")
        if not isinstance(payload, dict):
            raise ValueError("command payload must be an object")
        self._validate_command(kind, payload, account)
        if kind == "SUBMIT":
            eligible = verified["eligible_instruments"]
            max_size = verified["max_contracts_by_instrument"].get(payload["instrument"])
            if payload["instrument"] not in eligible or max_size is None:
                raise GatewayDisabled("instrument is not qualified for this account")
            if payload["quantity"] > max_size:
                raise GatewayDisabled("quantity exceeds the qualified account limit")
        elif kind in {"CANCEL", "CHANGE"}:
            if self.order_resolver is None:
                raise GatewayDisabled("server-owned account order resolver is not configured")
            try:
                target = self.order_resolver(account, payload["target_order_id"])
            except Exception as exc:
                raise GatewayDisabled("account order resolution failed") from exc
            if (not isinstance(target, dict) or target.get("account_name") != account
                    or target.get("broker_order_id") != payload["target_order_id"]
                    or target.get("state") not in {"ACCEPTED", "WORKING", "PART_FILLED"}
                    or type(target.get("filled_quantity")) is not int
                    or type(target.get("remaining_quantity")) is not int
                    or target["filled_quantity"] < 0 or target["remaining_quantity"] <= 0):
                raise GatewayDisabled("target order is not an active order for this account")
            if kind == "CHANGE" and "quantity" in payload:
                max_size = verified["max_contracts_by_instrument"].get(target.get("instrument"))
                if (target.get("instrument") not in verified["eligible_instruments"]
                        or type(max_size) is not int
                        or payload["quantity"] <= target["filled_quantity"]
                        or payload["quantity"] > max_size):
                    raise GatewayDisabled("replacement quantity exceeds qualified remaining size")
        if self.command_policy_verifier is None:
            raise GatewayDisabled("server-owned command policy verifier is not configured")
        try:
            policy = self.command_policy_verifier(account, kind, payload, verified)
        except Exception as exc:
            raise GatewayDisabled("command policy verification failed") from exc
        if not isinstance(policy, dict) or policy.get("approved") is not True:
            raise GatewayDisabled("command is not approved by the current account policy")
        policy_revision = _required_text(policy.get("policy_revision"), "policy_revision", 64)
        policy_receipt = {"approved": True, "policy_revision": policy_revision}
        policy_encoded = _canonical(policy_receipt)
        policy_digest = hashlib.sha256(policy_encoded.encode("utf-8")).hexdigest()
        encoded = _canonical(payload)
        digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
        qualification_encoded = _canonical(verified)
        qualification_identity = {
            key: value for key, value in verified.items()
            if key not in {"issued_at", "expires_at"}
        }
        qualification_digest = hashlib.sha256(_canonical(qualification_identity).encode("utf-8")).hexdigest()
        created = time.time() if now is None else now
        if not isinstance(created, (int, float)) or not math.isfinite(created):
            raise ValueError("invalid command timestamp")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute(
                "SELECT * FROM commands WHERE idempotency_key=? OR command_id=?",
                (idempotency_key, command_id),
            ).fetchone()
            if prior:
                if (prior["command_id"] != command_id or prior["idempotency_key"] != idempotency_key
                        or prior["account_name"] != account or prior["account_mode"] != account_mode
                        or prior["kind"] != kind or prior["payload_sha256"] != digest
                or prior["qualification_sha256"] != qualification_digest
                        or prior["policy_sha256"] != policy_digest):
                    raise IdentityConflict("command identity was reused with different content")
                return self._command_row(prior)
            self._ensure_capacity(db, "commands")
            db.execute(
                """INSERT INTO commands(command_id,idempotency_key,account_name,account_mode,kind,
                   payload_json,payload_sha256,qualification_json,qualification_sha256,policy_json,policy_sha256,
                   state,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (command_id, idempotency_key, account, account_mode, kind, encoded, digest,
                 qualification_encoded, qualification_digest, policy_encoded, policy_digest,
                 "QUEUED", float(created), float(created)),
            )
            return self._command_row(db.execute("SELECT * FROM commands WHERE command_id=?", (command_id,)).fetchone())

    @staticmethod
    def _command_row(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "command_id": row["command_id"], "idempotency_key": row["idempotency_key"],
            "account_name": row["account_name"], "account_mode": row["account_mode"],
            "kind": row["kind"], "payload": json.loads(row["payload_json"]),
            "qualification": json.loads(row["qualification_json"]),
            "policy_receipt": json.loads(row["policy_json"]),
            "state": row["state"], "created_at": row["created_at"],
            "updated_at": row["updated_at"], "transport_implemented": False,
        }

    def record_event(
        self,
        *,
        event_id: str,
        command_id: str,
        event_type: str,
        payload: dict[str, Any],
        now: float | None = None,
    ) -> dict[str, Any]:
        """Record a broker/AddOn event idempotently; never asserts authority."""
        event_id = _required_text(event_id, "event_id")
        command_id = _required_text(command_id, "command_id")
        if event_type not in _EVENTS or not isinstance(payload, dict):
            raise ValueError("invalid broker event")
        encoded = _canonical(payload)
        digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
        received = time.time() if now is None else now
        if not isinstance(received, (int, float)) or not math.isfinite(received):
            raise ValueError("invalid event timestamp")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute("SELECT * FROM broker_events WHERE event_id=?", (event_id,)).fetchone()
            if prior:
                if (prior["command_id"] != command_id or prior["event_type"] != event_type
                        or prior["payload_sha256"] != digest):
                    raise IdentityConflict("event ID replayed with conflicting content")
                return {"event_id": event_id, "duplicate": True, "authoritative": False}
            command = db.execute("SELECT * FROM commands WHERE command_id=?", (command_id,)).fetchone()
            if command is None:
                raise InvalidTransition("event references an unknown command")
            if payload.get("account_name") != command["account_name"]:
                raise InvalidTransition("event account does not match command account")
            if event_type in {"ORDER_ACK", "ORDER_UPDATE"}:
                broker_order_id = _required_text(payload.get("broker_order_id"), "broker_order_id")
                previous = db.execute(
                    "SELECT payload_json FROM broker_events WHERE command_id=? AND event_type IN ('ORDER_ACK','ORDER_UPDATE','EXECUTION_ADD','EXECUTION_UPDATE') ORDER BY received_at DESC LIMIT 1",
                    (command_id,),
                ).fetchone()
                if previous and json.loads(previous["payload_json"]).get("broker_order_id") != broker_order_id:
                    raise IdentityConflict("broker order ID changed for one command")
            self._ensure_capacity(db, "broker_events")
            db.execute(
                "INSERT INTO broker_events VALUES(?,?,?,?,?,?)",
                (event_id, command_id, event_type, encoded, digest, float(received)),
            )
            if event_type in {"ORDER_ACK", "ORDER_UPDATE"}:
                _required_text(payload.get("broker_order_id"), "broker_order_id")
                state = payload.get("state")
                if state not in _COMMAND_STATES:
                    raise InvalidTransition("order event has invalid state")
                try:
                    self._transition(db, command, state, float(received))
                except InvalidTransition:
                    # Keep the broker callback as evidence even when it arrives
                    # out of order or contradicts a terminal state.
                    db.execute(
                        "UPDATE commands SET state='RECONCILIATION_REQUIRED',updated_at=? WHERE command_id=?",
                        (float(received), command_id),
                    )
            elif event_type == "ORDER_REJECT":
                try:
                    self._transition(db, command, "REJECTED", float(received))
                except InvalidTransition:
                    db.execute(
                        "UPDATE commands SET state='RECONCILIATION_REQUIRED',updated_at=? WHERE command_id=?",
                        (float(received), command_id),
                    )
            elif event_type.startswith("EXECUTION_"):
                broker_order_id = _required_text(payload.get("broker_order_id"), "broker_order_id")
                previous = db.execute(
                    "SELECT payload_json FROM broker_events WHERE command_id=? AND event_type IN ('ORDER_ACK','ORDER_UPDATE','EXECUTION_ADD','EXECUTION_UPDATE') ORDER BY received_at DESC LIMIT 1",
                    (command_id,),
                ).fetchone()
                if previous and json.loads(previous["payload_json"]).get("broker_order_id") != broker_order_id:
                    raise IdentityConflict("execution broker order ID does not match its command")
                if command["kind"] == "SUBMIT":
                    order = json.loads(command["payload_json"])
                    if payload.get("instrument") != order["instrument"] or payload.get("side") != order["side"]:
                        raise InvalidTransition("execution instrument or side does not match submitted command")
                elif command["kind"] == "FLATTEN":
                    order = json.loads(command["payload_json"])
                    if order.get("scope") == "INSTRUMENT" and payload.get("instrument") != order.get("instrument"):
                        raise InvalidTransition("execution instrument does not match flatten command")
                else:
                    raise InvalidTransition("only submit or flatten commands can own execution events")
                if event_type in {"EXECUTION_UPDATE", "EXECUTION_REMOVE"}:
                    execution = db.execute(
                        "SELECT command_id,account_name FROM executions WHERE execution_id=?",
                        (payload.get("execution_id"),),
                    ).fetchone()
                    if execution is None:
                        # A callback without its Add may indicate a restart or
                        # a missing event. Preserve the raw event and halt
                        # authority until an external comparison resolves it.
                        db.execute(
                            "UPDATE commands SET state='RECONCILIATION_REQUIRED',updated_at=? WHERE command_id=?",
                            (float(received), command_id),
                        )
                        return {"event_id": event_id, "duplicate": False,
                                "authoritative": False, "reconciliation_required": True}
                    if (execution["command_id"] != command_id
                            or execution["account_name"] != command["account_name"]):
                        raise IdentityConflict("execution ID belongs to a different command or account")
                self._record_execution(db, command, event_id, event_type, payload, float(received))
                if command["state"] in {"CANCELLED", "REJECTED", "COMPLETE", "RECONCILIATION_REQUIRED"}:
                    db.execute("UPDATE commands SET state='RECONCILIATION_REQUIRED',updated_at=? WHERE command_id=?",
                               (float(received), command_id))
                else:
                    try:
                        self._refresh_fill_state(db, command, float(received))
                    except InvalidTransition:
                        db.execute("UPDATE commands SET state='RECONCILIATION_REQUIRED',updated_at=? WHERE command_id=?",
                                   (float(received), command_id))
                if event_type == "EXECUTION_REMOVE":
                    db.execute("UPDATE commands SET state='RECONCILIATION_REQUIRED',updated_at=? WHERE command_id=?",
                               (float(received), command_id))
            return {"event_id": event_id, "duplicate": False, "authoritative": False}

    @staticmethod
    def _transition(db: sqlite3.Connection, command: sqlite3.Row, state: str, now: float) -> None:
        current = command["state"]
        allowed = {
            "QUEUED": {"SENT", "ACKNOWLEDGED", "ACCEPTED", "WORKING", "PART_FILLED", "FILLED", "REJECTED", "CANCEL_PENDING", "CANCELLED", "COMPLETE"},
            "SENT": {"ACKNOWLEDGED", "ACCEPTED", "WORKING", "PART_FILLED", "FILLED", "REJECTED", "CANCEL_PENDING", "CHANGE_PENDING", "CANCELLED", "COMPLETE"},
            "ACKNOWLEDGED": {"ACCEPTED", "WORKING", "PART_FILLED", "FILLED", "REJECTED", "CANCEL_PENDING", "CHANGE_PENDING", "CANCELLED", "COMPLETE"},
            "ACCEPTED": {"WORKING", "PART_FILLED", "FILLED", "REJECTED", "CANCEL_PENDING", "CHANGE_PENDING", "CANCELLED", "COMPLETE"},
            "WORKING": {"WORKING", "PART_FILLED", "FILLED", "REJECTED", "CANCEL_PENDING", "CHANGE_PENDING", "CANCELLED", "COMPLETE"},
            "PART_FILLED": {"PART_FILLED", "FILLED", "REJECTED", "CANCEL_PENDING", "CHANGE_PENDING", "CANCELLED", "COMPLETE", "RECONCILIATION_REQUIRED"},
            "CANCEL_PENDING": {"CANCEL_PENDING", "PART_FILLED", "FILLED", "CANCELLED", "WORKING", "REJECTED"},
            "CHANGE_PENDING": {"CHANGE_PENDING", "PART_FILLED", "FILLED", "WORKING", "CANCEL_PENDING", "CANCELLED", "REJECTED"},
            "FILLED": {"FILLED", "PART_FILLED", "COMPLETE", "RECONCILIATION_REQUIRED"},
            # Fail closed permanently in this contract. Clearing this state
            # requires a distinct verified reconciliation operation, which is
            # intentionally not implemented here.
            "RECONCILIATION_REQUIRED": {"RECONCILIATION_REQUIRED"},
            "REJECTED": {"REJECTED"}, "CANCELLED": {"CANCELLED"}, "COMPLETE": {"COMPLETE"},
        }
        if state not in allowed.get(current, set()):
            raise InvalidTransition(f"cannot change command from {current} to {state}")
        db.execute("UPDATE commands SET state=?,updated_at=? WHERE command_id=?", (state, now, command["command_id"]))

    @staticmethod
    def _record_execution(
        db: sqlite3.Connection, command: sqlite3.Row, event_id: str, event_type: str,
        payload: dict[str, Any], now: float,
    ) -> None:
        execution_id = _required_text(payload.get("execution_id"), "execution_id")
        instrument = _required_text(payload.get("instrument"), "instrument", 32)
        side = payload.get("side")
        if side not in {"BUY", "SELL"}:
            raise InvalidTransition("execution side must be BUY or SELL")
        quantity = _positive_int(payload.get("quantity"), "quantity")
        price = payload.get("price")
        if type(price) not in (int, float) or not math.isfinite(price) or price <= 0:
            raise InvalidTransition("execution price must be finite and positive")
        prior = db.execute("SELECT * FROM executions WHERE execution_id=?", (execution_id,)).fetchone()
        state = "REMOVED" if event_type == "EXECUTION_REMOVE" else "ACTIVE"
        identity = (command["command_id"], command["account_name"], instrument, side, quantity, float(price))
        if prior and event_type == "EXECUTION_ADD":
            raise IdentityConflict("execution ID added twice; use update/remove events")
        if prior and (prior["command_id"] != command["command_id"]
                      or prior["account_name"] != command["account_name"]):
            raise IdentityConflict("execution ID belongs to a different command or account")
        if prior and prior["state"] == "REMOVED":
            raise InvalidTransition("removed execution cannot be updated or removed again")
        if prior and (prior["instrument"] != instrument or prior["side"] != side):
            raise IdentityConflict("execution instrument or side changed for an existing execution ID")
        if (prior and event_type == "EXECUTION_REMOVE"
                and (prior["quantity"] != quantity or prior["price"] != float(price))):
            raise IdentityConflict("execution removal does not match the stored active execution")
        if prior and event_type == "EXECUTION_UPDATE":
            db.execute(
                "UPDATE executions SET instrument=?,side=?,quantity=?,price=?,state=?,last_event_id=?,updated_at=? WHERE execution_id=?",
                (instrument, side, quantity, float(price), state, event_id, now, execution_id),
            )
        elif prior and event_type == "EXECUTION_REMOVE":
            db.execute("UPDATE executions SET state='REMOVED',last_event_id=?,updated_at=? WHERE execution_id=?", (event_id, now, execution_id))
        elif prior:
            raise InvalidTransition("execution update/remove references an unknown execution")
        elif event_type == "EXECUTION_ADD":
            MffuOrderGateway._ensure_capacity(db, "executions")
            db.execute(
                "INSERT INTO executions VALUES(?,?,?,?,?,?,?,?,?,?)",
                (execution_id, *identity, state, event_id, now),
            )
        else:
            raise InvalidTransition("execution update/remove references an unknown execution")

    @staticmethod
    def _refresh_fill_state(db: sqlite3.Connection, command: sqlite3.Row, now: float) -> None:
        if command["kind"] != "SUBMIT":
            return
        submitted = json.loads(command["payload_json"])["quantity"]
        filled = db.execute(
            "SELECT COALESCE(SUM(quantity),0) FROM executions WHERE command_id=? AND account_name=? AND state='ACTIVE'",
            (command["command_id"], command["account_name"]),
        ).fetchone()[0]
        if filled > submitted:
            raise InvalidTransition("cumulative active executions exceed submitted quantity")
        if filled:
            state = "FILLED" if filled == submitted else "PART_FILLED"
            MffuOrderGateway._transition(db, command, state, now)

    def snapshot(self) -> dict[str, Any]:
        """Return durable records with authority and transport always explicit."""
        with self._connect() as db:
            commands = [self._command_row(row) for row in db.execute("SELECT * FROM commands ORDER BY created_at,command_id")]
            executions = [dict(row) for row in db.execute("SELECT * FROM executions ORDER BY updated_at,execution_id")]
            return {
                "commands": commands,
                "executions": executions,
                "command_queue_enabled": self.queue_enabled,
                "delivery_enabled": False,
                "transport_implemented": False,
                "strategy_ledger_authoritative": False,
                "execution_authorized": False,
            }

    def record_strategy_intent(
        self, *, intent_id: str, account_name: str, proposal: dict[str, Any],
        now: float | None = None,
    ) -> dict[str, Any]:
        """Durably record an account-scoped proposal as blocked evidence only."""
        intent = _required_text(intent_id, "intent_id", 256)
        account = _required_text(account_name, "account_name")
        proposal_fields = {
            "schema_version", "intent_id", "sequence", "source", "asset", "bar_index",
            "bar_ts", "method", "args", "status", "execution_authorized",
        }
        if (not isinstance(proposal, dict) or set(proposal) != proposal_fields
                or proposal.get("schema_version") != "icarus.strategy-order-intent/1"
                or proposal.get("intent_id") != intent
                or type(proposal.get("sequence")) is not int or proposal["sequence"] < 1
                or proposal.get("source") not in {"PulseStrategy", "ICARUS_ADMIN"}
                or proposal.get("method") not in {"entry", "exit", "close", "cancel", "cancel_pending_entries"}
                or not isinstance(proposal.get("asset"), str)
                or not proposal["asset"].strip() or len(proposal["asset"]) > 64
                or any(ord(char) < 32 for char in proposal["asset"])
                or proposal["asset"] != proposal["asset"].upper()
                or type(proposal.get("bar_index")) is not int or proposal["bar_index"] < -1
                or (proposal.get("bar_ts") is not None
                    and (type(proposal["bar_ts"]) is not int or proposal["bar_ts"] <= 0))
                or not isinstance(proposal.get("args"), dict) or len(proposal["args"]) > 32
                or any(not isinstance(key, str) or len(key) > 64 for key in proposal["args"])):
            raise ValueError("strategy proposal identity is invalid")
        if proposal.get("execution_authorized") is not False or proposal.get("status") != "OBSERVED_ONLY_BLOCKED":
            raise GatewayDisabled("strategy proposals must remain blocked and unauthorized")
        incoming_args = _canonical(proposal["args"])
        if len(incoming_args.encode("utf-8")) > 8192:
            raise ValueError("strategy proposal arguments exceed the durable size limit")
        sanitized = dict(proposal, args=sanitize_strategy_intent_args(proposal["method"], proposal["args"]))
        payload = _canonical(sanitized)
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        received = time.time() if now is None else now
        if type(received) not in (int, float) or not math.isfinite(received):
            raise ValueError("invalid strategy proposal timestamp")
        # Strategy observers run synchronously on the portfolio thread. Bound
        # lock wait tightly so a competing SQLite writer cannot stall a bar.
        with self._connect(timeout=0.1) as db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute("SELECT * FROM strategy_intents WHERE intent_id=?", (intent,)).fetchone()
            if prior:
                if prior["account_name"] != account or prior["payload_sha256"] != digest:
                    raise IdentityConflict("strategy intent ID was reused with different account or content")
                return {"intent_id": intent, "duplicate": True, "authoritative": False}
            self._ensure_capacity(db, "strategy_intents")
            db.execute(
                "INSERT INTO strategy_intents VALUES(?,?,?,?,?)",
                (intent, account, payload, digest, float(received)),
            )
        return {"intent_id": intent, "duplicate": False, "authoritative": False}

    def record_comparison_receipt(
        self, *, receipt_id: str, account_name: str, source_revision: str,
        baseline: dict[str, Any], ledger: dict[str, Any], now: float | None = None,
    ) -> dict[str, Any]:
        """Persist a non-authoritative, account-bound position comparison.

        The receipt remains evidence only; this method does not promote the
        strategy ledger to broker authority or enable order delivery.
        """
        receipt_id = _required_text(receipt_id, "receipt_id")
        account = _required_text(account_name, "account_name")
        revision = _required_text(source_revision, "source_revision", 64)
        self._validate_position_snapshot(baseline, account)
        self._validate_position_snapshot(ledger, account)
        base_json, ledger_json = _canonical(baseline), _canonical(ledger)
        base_hash = hashlib.sha256(base_json.encode("utf-8")).hexdigest()
        ledger_hash = hashlib.sha256(ledger_json.encode("utf-8")).hexdigest()
        if base_hash != ledger_hash:
            raise InvalidTransition("account baseline and strategy ledger differ")
        timestamp = time.time() if now is None else now
        if not isinstance(timestamp, (int, float)) or not math.isfinite(timestamp):
            raise ValueError("invalid reconciliation timestamp")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM reconciliation_receipts WHERE receipt_id=?", (receipt_id,)).fetchone()
            if row:
                if (row["account_name"], row["source_revision"], row["baseline_sha256"], row["ledger_sha256"]) != (account, revision, base_hash, ledger_hash):
                    raise IdentityConflict("reconciliation receipt ID reused with different content")
                return {"receipt_id": receipt_id, "duplicate": True, "authoritative": False}
            self._ensure_capacity(db, "reconciliation_receipts")
            db.execute(
                "INSERT INTO reconciliation_receipts VALUES(?,?,?,?,?,?)",
                (receipt_id, account, revision, base_hash, ledger_hash, float(timestamp)),
            )
        return {"receipt_id": receipt_id, "duplicate": False, "authoritative": False}

    @staticmethod
    def _validate_position_snapshot(value: Any, account: str) -> None:
        if not isinstance(value, dict) or set(value) != {"account_name", "positions"}:
            raise ValueError("position comparison must contain only account_name and positions")
        if value.get("account_name") != account or not isinstance(value.get("positions"), dict):
            raise ValueError("position comparison account or positions are invalid")
        for instrument, quantity in value["positions"].items():
            _required_text(instrument, "instrument", 32)
            if type(quantity) is not int:
                raise ValueError("position quantities must be signed integers")
