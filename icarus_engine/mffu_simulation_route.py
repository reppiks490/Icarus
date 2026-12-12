"""Disabled-by-default Simulation command producer and broker receipt correlation.

This is not account qualification or a broker transport. The caller must independently
verify current account terms, identity, connectivity, risk and reconciliation, and
provide fresh admission for each exact intent. Public rules and synthetic evidence
cannot supply that admission. Dispatch remains the transport owner's responsibility;
creation here does not permit a later bulk journal claim without fresh admission.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import math
from typing import Any

from .mffu_command_journal import MffuCommandJournal


def _digest(value: dict) -> str:
    return hashlib.sha256(json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")).hexdigest()


def _label(value, field, maximum=128) -> str:
    if (type(value) is not str or not value or value != value.strip()
            or len(value) > maximum or any(ord(char) < 32 for char in value)):
        raise ValueError(f"invalid {field}")
    return value


def _flat_object(value, field):
    if (type(value) is not dict or any(type(key) is not str for key in value)
            or any(type(item) not in (str, int, float, type(None)) for item in value.values())):
        raise ValueError(f"{field} must contain only flat scalar fields")


def _canonical_fact(event_id, fact) -> dict[str, Any]:
    """Match the journal's persisted fact shape, including omitted-field defaults."""
    _flat_object(fact, "broker fact")
    labels = {
        "fact_type", "instrument", "order_id", "command_id", "name_tag", "execution_id",
        "operation", "order_state", "action", "order_type", "observed_at_utc",
    }
    numbers = {"price", "average_fill_price", "limit_price", "stop_price"}
    allowed = labels | numbers | {"quantity", "filled", "execution_quantity", "account_session"}
    if set(fact) - allowed:
        raise ValueError("unsupported broker fact fields")
    normalized = {key: fact.get(key) for key in labels | numbers | {"quantity", "filled"}}
    normalized["event_id"] = event_id
    for key in labels:
        if normalized[key] is not None:
            normalized[key] = _label(normalized[key], key, 256)
    if type(normalized["fact_type"]) is not str:
        raise ValueError("invalid fact_type")
    normalized["fact_type"] = normalized["fact_type"].upper()
    for key in numbers:
        value = normalized[key]
        if value is not None:
            if type(value) not in (int, float) or not -1e15 < value < 1e15:
                raise ValueError(f"invalid {key}")
            normalized[key] = float(value)
    if normalized["fact_type"] == "EXECUTION":
        normalized["execution_quantity"] = fact.get("execution_quantity")
    elif fact.get("execution_quantity") is not None:
        raise ValueError("order outcome facts cannot carry execution fields")
    return normalized


class MffuSimulationRoute:
    """Persist exact intents; never send, arm, or synthesize strategy fills.

    ``admission(request)`` is a trusted caller integration, not a JSON toggle. It
    must verify current external evidence and return exact request bindings with
    ``admitted=True``, ``qualification_revision`` and ``preflight_id``. Its receipt
    is valid only for this producer call; a dispatcher must check again at dispatch.
    """

    def __init__(self, journal: MffuCommandJournal, *, admission=None,
                 enabled=False, scope=None):
        if type(enabled) is not bool:
            raise ValueError("enabled must be a boolean")
        if admission is not None and not callable(admission):
            raise TypeError("admission must be callable or None")
        self.journal = journal
        self.admission = admission
        self.enabled = enabled
        self.scope = scope

    @staticmethod
    def _intent(intent):
        _flat_object(intent, "intent")
        common = {"intent_id", "source", "account_session", "scope", "instrument", "operation"}
        fields = {
            "submit": {"action", "order_type", "quantity", "limit_price", "stop_price"},
            "cancel": {"order_id"},
            "change": {"order_id", "quantity", "limit_price", "stop_price"},
            "flatten": set(),
        }
        operation = intent.get("operation")
        if not isinstance(operation, str) or operation not in fields:
            raise ValueError("unsupported Simulation operation")
        if set(intent) != common | fields[operation]:
            raise ValueError("invalid Simulation intent fields")
        clean = dict(intent)
        for key in ("intent_id", "source", "account_session", "instrument"):
            _label(clean[key], key)
        if clean["scope"] != "Simulation":
            raise ValueError("explicit Simulation scope required")
        command_id = "sim-" + _digest({key: clean[key] for key in (
            "source", "account_session", "intent_id",
        )})[:32]
        payload = {key: clean[key] for key in {"operation", "instrument"} | fields[operation]}
        for key in ("limit_price", "stop_price"):
            if key in payload:
                value = payload[key]
                if type(value) not in (int, float) or not 0 <= value < 1e15:
                    raise ValueError(f"invalid {key}")
                clean[key] = payload[key] = float(value)
        MffuCommandJournal._validate_dispatch_payload(command_id, payload)
        if operation == "submit":
            prices = {
                "Market": (False, False), "Limit": (True, False),
                "StopMarket": (False, True), "StopLimit": (True, True),
            }
            if payload["order_type"] not in prices:
                raise ValueError("unsupported Simulation submit order type")
            for key, required in zip(("limit_price", "stop_price"), prices[payload["order_type"]]):
                if (payload[key] > 0) is not required:
                    raise ValueError(f"{key} does not match order type")
        return clean, command_id, payload

    def produce(self, intent: dict) -> dict:
        """Create one durable candidate; repeated IDs never create a second order.

        No CREATED, ATTEMPTED, unknown, or terminal receipt is automatically replayed.
        A source-intent conflict stays blocked even across a process restart.
        """
        clean, command_id, payload = self._intent(intent)
        if not self.enabled or self.scope != "Simulation" or self.admission is None:
            raise PermissionError("Simulation route is disabled or admission is unavailable")
        request = {
            "scope": "Simulation", "account_session": clean["account_session"],
            "instrument": clean["instrument"], "intent_id": clean["intent_id"],
            "command_id": command_id, "payload_sha256": _digest(payload),
        }
        # Pass copies: a callback cannot alter what is subsequently journaled.
        receipt = self.admission({**request, "intent": deepcopy(clean), "payload": deepcopy(payload)})
        if (not isinstance(receipt, dict) or receipt.get("admitted") is not True
                or any(receipt.get(key) != value for key, value in request.items())):
            raise PermissionError("admission did not affirm the exact Simulation intent")
        for key in ("qualification_revision", "preflight_id"):
            try:
                _label(receipt.get(key), key, 256)
            except ValueError as exc:
                raise PermissionError("current qualification and preflight receipts required") from exc
        status = self.journal.record_route_intent(clean["account_session"], command_id, clean)
        if status == "CONFLICT":
            raise ValueError("source intent was reused with different terms")
        row = self.journal.create(clean["account_session"], command_id, payload)
        return {**row, "candidate_command_id": command_id, "intent_status": status,
                "dispatch_required": True, "execution_authorized": False,
                "operation_acknowledgement_required": payload["operation"] != "submit",
                "ledger_reconciled": False, "baseline_reconciled": False}

    def reconcile(self, intent: dict, event_id: str, fact: dict, *, ledger_sink=None) -> dict:
        """Record a correlated submit fact, separately from ICARUS strategy accounting.

        Other operations require an operation acknowledgement protocol that the
        current NinjaTrader callback transport does not provide.

        ``ledger_sink(request)`` must commit idempotently using ``idempotency_key``
        and return that key, ``fact_sha256`` and ``committed=True``. A commit receipt
        refers only to this event; it never establishes account baseline completeness.
        """
        clean, command_id, payload = self._intent(intent)
        _label(event_id, "event_id")
        _flat_object(fact, "broker fact")
        account_session = clean["account_session"]
        original = self.journal.route_intent(account_session, command_id)
        if original is None or original != clean:
            raise ValueError("broker fact source intent has no matching durable original")
        row = self.journal.get(account_session, command_id)
        if row["payload"] != payload:
            raise ValueError("broker fact source intent does not match command")
        # NT order callbacks retain the original submit's name for cancel/change/
        # flatten. No operation command acknowledgement protocol exists yet.
        if payload["operation"] != "submit":
            return {
                "status": "BLOCKED", "candidate_command_id": command_id,
                "reason": "UNSUPPORTED_OPERATION_ACKNOWLEDGEMENT_REQUIRED",
                "operation_acknowledgement_required": True, "reconciliation_state": "UNKNOWN",
                "execution_authorized": False, "ledger_reconciled": False,
                "strategy_ledger_event_committed": False, "baseline_reconciled": False,
            }
        normalized = _canonical_fact(event_id, fact)
        if (fact.get("account_session") != account_session or fact.get("command_id") != command_id
                or fact.get("instrument") != payload["instrument"]):
            raise ValueError("broker fact account, command or instrument mismatch")
        if normalized["name_tag"] not in (None, "ICARUS-CMD-" + command_id):
            raise ValueError("broker fact order name tag does not match submit command")
        _label(fact.get("order_id"), "order_id")
        _label(fact.get("observed_at_utc"), "observed_at_utc", 64)
        for key in ("action", "order_type", "quantity"):
            if fact.get(key) != payload[key]:
                raise ValueError(f"broker fact {key} mismatch")
        if (fact.get("order_state") == "Filled"
                and (type(fact.get("quantity")) is not int
                     or fact.get("filled") != fact["quantity"])):
            raise ValueError("Filled broker state requires matching cumulative quantity")
        if row["state"] not in {"ATTEMPTED", "OUTCOME_UNKNOWN", "OBSERVED"}:
            raise ValueError("broker fact cannot acknowledge an unattempted or rejected command")
        if normalized.get("fact_type") == "EXECUTION" and normalized.get("operation") != "Remove":
            price = normalized.get("price")
            if not isinstance(price, (int, float)) or not math.isfinite(price) or price <= 0:
                raise ValueError("execution requires a positive finite price")
        # Pin identities conservatively before recording a potentially actionable
        # fact. A later malformed event may leave a pin, but can never rebind it.
        identity = {"order_id": normalized["order_id"], "instrument": normalized["instrument"]}
        if self.journal.record_observation(
            account_session, "simulation_command_order", command_id, identity,
        ) == "CONFLICT":
            raise ValueError("broker order identity changed for this command")
        if normalized.get("fact_type") == "EXECUTION":
            _label(normalized.get("execution_id"), "execution_id")
            identity = {"command_id": command_id, "order_id": normalized["order_id"],
                        "instrument": normalized["instrument"]}
            if self.journal.record_observation(
                account_session, "simulation_execution_binding", normalized["execution_id"], identity,
            ) == "CONFLICT":
                raise ValueError("execution identity belongs to another command or order")
        result = self.journal.record_broker_fact(
            account_session, event_id, **{key: value for key, value in normalized.items() if key != "event_id"},
        )
        if result["status"] != "CONFLICT":
            stored_fact = self.journal.broker_fact(account_session, event_id)
            if stored_fact is None:
                raise ValueError("broker event has no canonical durable receipt")
            normalized = stored_fact
        if (result["status"] == "CONFLICT"
                or result["correlation_status"] != "MATCHED_TO_COMMAND"
                or result["projection_status"] in {"CONFLICT", "UNMATCHED"}):
            state = "UNKNOWN"
        elif normalized.get("fact_type") == "EXECUTION":
            state = (
                "EXECUTION_OBSERVED"
                if result["correlation_status"] == "MATCHED_TO_COMMAND"
                and result["projection_status"] == "PROJECTED"
                else "UNKNOWN"
            )
        elif normalized.get("order_state") in {"Filled", "Cancelled", "Rejected"}:
            state = "TERMINAL"
        elif normalized.get("order_state") in {
            "Initialized", "Submitted", "Accepted", "Working", "PartFilled", "CancelPending",
            "CancelSubmitted", "ChangePending", "ChangeSubmitted", "TriggerPending",
        }:
            state = "PENDING"
        else:
            state = "UNKNOWN"
        committed = False
        if (ledger_sink is not None and state == "EXECUTION_OBSERVED"
                and result["correlation_status"] == "MATCHED_TO_COMMAND"):
            if not callable(ledger_sink):
                raise TypeError("ledger_sink must be callable")
            key = "mffu-event-" + _digest({"account_session": account_session, "event_id": event_id})
            digest = _digest(normalized)
            receipt = ledger_sink({
                "idempotency_key": key, "fact_sha256": digest, "event_id": event_id,
                "intent": deepcopy(clean), "command_id": command_id, "fact": deepcopy(normalized),
            })
            if (isinstance(receipt, dict) and receipt.get("committed") is True
                    and receipt.get("idempotency_key") == key and receipt.get("fact_sha256") == digest):
                committed = self.journal.record_observation(
                    account_session, "simulation_ledger_commit", event_id,
                    {"idempotency_key": key, "fact_sha256": digest},
                ) != "CONFLICT"
        return {**result, "candidate_command_id": command_id, "reconciliation_state": state,
                "ledger_reconciled": committed, "strategy_ledger_event_committed": committed,
                "baseline_reconciled": False, "execution_authorized": False}

    def reconcile_by_command(self, account_session: str, command_id: str, event_id: str,
                             fact: dict, *, ledger_sink=None) -> dict:
        """Recover the exact original intent after restart before correlating a fact."""
        _label(account_session, "account_session")
        _label(command_id, "command_id")
        original = self.journal.route_intent(account_session, command_id)
        if original is None:
            raise ValueError("command has no durable original Simulation intent")
        _, expected_id, _ = self._intent(original)
        if expected_id != command_id:
            raise ValueError("durable original Simulation intent command mismatch")
        return self.reconcile(original, event_id, fact, ledger_sink=ledger_sink)
