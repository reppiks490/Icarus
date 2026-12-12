"""Account-scoped MFFU bridge for the trader's own NinjaTrader Desktop session.

The bridge carries local account telemetry only. Pairing and account snapshots
are ephemeral; restart disconnects and requires a new pair. MFFU credentials are
entered in NinjaTrader as documented by MFFU and are never captured by ICARUS.
Durable event receipts store only account-scoped IDs and payload hashes for
deduplication. Normalized broker facts are also appended to the account-scoped
journal, but they are not treated as complete history or reconciled fills. A
retry after receipt commit is acknowledged only after normalized fact storage
also succeeds; it does not rebuild the in-memory projection. After restart, a
verified lifecycle baseline is still required.
"""
from __future__ import annotations

from .mffu_policy import evaluate_mffu_intent, resolve_mffu_program
from .mffu_command_journal import MffuCommandJournal
from .mffu_simulation_route import MffuSimulationRoute
from .mffu_readback_journal import ReadbackJournal, ReadbackStorageError
from .mffu_readback_reconciliation import compare_readback
from collections import deque
import hashlib
import hmac
import json
from datetime import datetime, timezone
import math
import re
import secrets
import threading
import time
import uuid
from types import MappingProxyType


class _NormalizedStorageError(ReadbackStorageError):
    """A failed normalized write requires a fresh snapshot before retry."""


class MffuBridge:
    """Loopback companion protocol; fail closed on stale, ambiguous, or unverified state."""

    def __init__(self, *, clock=None, journal_path=None, readback_root=None,
                 simulation_route_enabled=False, simulation_admission=None,
                 simulation_instruments=None, profile_binding_key_provider=None,
                 profile_binding_endpoint="http://127.0.0.1:8791"):
        if type(simulation_route_enabled) is not bool:
            raise ValueError("Simulation route enabled must be boolean")
        if simulation_admission is not None and not callable(simulation_admission):
            raise TypeError("Simulation admission must be callable or None")
        if profile_binding_key_provider is not None and not callable(profile_binding_key_provider):
            raise TypeError("Profile binding key provider must be callable or None")
        if (not isinstance(profile_binding_endpoint, str)
                or not re.fullmatch(r"http://(?:127\.0\.0\.1|localhost):[0-9]{1,5}", profile_binding_endpoint)):
            raise ValueError("MFFU profile binding requires an exact loopback endpoint")
        instruments = {} if simulation_instruments is None else simulation_instruments
        if not isinstance(instruments, dict):
            raise ValueError("Simulation instruments must be an explicit asset-to-contract map")
        exact_instruments = {}
        for asset, instrument in instruments.items():
            if (not isinstance(asset, str) or not re.fullmatch(r"[A-Z0-9]{1,8}", asset)
                    or not isinstance(instrument, str)
                    or not re.fullmatch(re.escape(asset) + r" (?:0[1-9]|1[0-2])-[0-9]{2}", instrument)):
                raise ValueError("Simulation instruments require exact matching futures roots and expiry")
            exact_instruments[asset] = instrument
        self._simulation_instruments = MappingProxyType(exact_instruments)
        self._readback_journal = None if readback_root is None else ReadbackJournal(readback_root)
        self._profile_binding_key_provider = profile_binding_key_provider
        self._profile_binding_endpoint = profile_binding_endpoint
        self.clock = time.time if clock is None else clock
        self._journal = MffuCommandJournal(journal_path) if journal_path is not None else None
        self._simulation_route = (MffuSimulationRoute(
            self._journal, admission=simulation_admission,
            enabled=simulation_route_enabled, scope="Simulation",
        ) if self._journal is not None else None)
        self._lock = threading.RLock()
        self._pairing = {}
        self._tokens = {}
        self._profile = None
        self._snapshot = None
        self._commands = deque(maxlen=64)
        self._observed_intents = deque(maxlen=64)
        self._seen_intent_ids = set()
        self._account_events = deque(maxlen=256)
        self._seen_account_event_ids = set()
        self._account_event_fingerprints = {}
        self._lifecycle_orders = {}
        self._lifecycle_executions = {}
        self._lifecycle_projection_issues = set()
        self._lifecycle_last_event_time = None
        self._strategy_intent_observer_attached = False
        self._armed = False
        self._arm_receipt = None

    def _profile_binding(self, profile):
        if not callable(self._profile_binding_key_provider):
            raise ReadbackStorageError("MFFU profile identity key is unavailable")
        resolution = resolve_mffu_program({
            "program": profile.get("program"), "stage": profile.get("stage"),
            "size_usd": profile.get("size_usd"), "variant": profile.get("variant"),
            **({"purchase_cohort": profile["purchase_cohort"]} if "purchase_cohort" in profile else {}),
        })
        limits = resolution.get("limits") if isinstance(resolution, dict) else None
        if not isinstance(limits, dict):
            raise ValueError("MFFU profile identity cannot be resolved")
        canonical = {
            "version": 2,
            "endpoint": self._profile_binding_endpoint,
            "account_name": self._label(profile.get("account_name"), 128),
            "program": limits["program"], "stage": limits["stage"],
            "size_usd": limits["size_usd"], "variant": limits["variant"],
            "purchase_cohort": limits["purchase_cohort"],
        }
        try:
            key = self._profile_binding_key_provider()
        except (OSError, ValueError, TypeError, AttributeError):
            raise ReadbackStorageError("MFFU profile identity key is unavailable") from None
        if not isinstance(key, bytes) or len(key) != 32:
            raise ReadbackStorageError("MFFU profile identity key is unavailable")
        fingerprint = hashlib.sha256(key).hexdigest()
        if self._readback_journal is not None:
            self._readback_journal.ensure_profile_key(fingerprint)
        encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":"), allow_nan=False)
        return hmac.new(key, encoded.encode("utf-8"), hashlib.sha256).hexdigest()

    @staticmethod
    def _account_session(profile):
        binding = profile.get("_mffu_profile_binding") if isinstance(profile, dict) else None
        if isinstance(profile, dict) and profile.get("_mffu_pairing_complete") is True:
            if not isinstance(binding, str) or not re.fullmatch(r"[0-9a-f]{64}", binding):
                raise ValueError("paired MFFU profile binding is unavailable")
            return "mffu-profile-v2:" + binding
        if not isinstance(binding, str) or not re.fullmatch(r"[0-9a-f]{64}", binding):
            # Keep the v1 helper contract for old journal rows and audit tools.
            # New paired sessions always carry the opaque v2 binding.
            return json.dumps([profile["connection_id"], profile["account_name"]], separators=(",", ":"))
        return "mffu-profile-v2:" + binding

    def _commit_simulation_strategy_event(self, request):
        """Durably mirror one correlated Simulation execution with retry-safe identity.

        This records an execution event, not a complete account position baseline
        or a P&L projection. The stable event identity makes a callback retry safe
        if the event row commits but the separate reconciliation receipt does not.
        """
        required = {"idempotency_key", "fact_sha256", "event_id", "intent", "command_id", "fact"}
        if not isinstance(request, dict) or set(request) != required or self._journal is None:
            return {"committed": False}
        key, digest, event_id = request["idempotency_key"], request["fact_sha256"], request["event_id"]
        if not all(isinstance(value, str) and value for value in (key, digest, event_id)):
            return {"committed": False}
        intent = request["intent"]
        command_id = request["command_id"]
        fact = request["fact"]
        if (not isinstance(intent, dict) or not isinstance(fact, dict)
                or not isinstance(command_id, str) or not command_id):
            return {"committed": False}
        account_session = intent.get("account_session")
        if not isinstance(account_session, str) or not account_session:
            return {"committed": False}
        try:
            event_id = self._label(event_id, 128)
            command_id = self._label(command_id, 128)
            account_session = self._label(account_session, 256)
            if (event_id != request["event_id"] or command_id != request["command_id"]
                    or self._profile is None or self._account_session(self._profile) != account_session
                    or intent.get("scope") != "Simulation" or intent.get("operation") != "submit"):
                return {"committed": False}
            original_intent = self._journal.route_intent(account_session, command_id)
            stored_fact = self._journal.broker_fact(account_session, event_id)
            if (original_intent is None or original_intent != intent or stored_fact is None
                    or stored_fact != fact or stored_fact.get("event_id") != event_id
                    or stored_fact.get("command_id") != command_id
                    or stored_fact.get("fact_type") != "EXECUTION"
                    or stored_fact.get("operation") != "Add"
                    or stored_fact.get("instrument") != intent.get("instrument")
                    or stored_fact.get("action") != intent.get("action")
                    or stored_fact.get("order_type") != intent.get("order_type")
                    or stored_fact.get("quantity") != intent.get("quantity")):
                return {"committed": False}
            canonical_json = json.dumps(stored_fact, sort_keys=True, separators=(",", ":"), allow_nan=False)
            expected_digest = hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()
            key_material = json.dumps(
                {"account_session": account_session, "event_id": event_id},
                sort_keys=True, separators=(",", ":"), allow_nan=False,
            )
            expected_key = "mffu-event-" + hashlib.sha256(key_material.encode("utf-8")).hexdigest()
            if digest != expected_digest or key != expected_key:
                return {"committed": False}
        except (ValueError, TypeError, KeyError):
            return {"committed": False}
        projection = self._journal.apply_strategy_execution_add(account_session, event_id)
        committed = projection.get("status") in {"NEW", "DUPLICATE"}
        return {"committed": committed, "idempotency_key": key, "fact_sha256": digest,
                "projection_status": projection.get("status"),
                "net_quantity": projection.get("net_quantity")}

    @staticmethod
    def _label(value, maximum=128):
        if not isinstance(value, str) or not value.strip() or len(value) > maximum or any(ord(c) < 32 for c in value):
            raise ValueError("invalid bridge label")
        return value.strip()

    @staticmethod
    def _num(value):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or abs(value) >= 1e15:
            raise ValueError("invalid bridge number")
        return float(value)

    def pair(self, config):
        if not isinstance(config, dict) or set(config) != {"connection_id", "program", "stage", "size_usd", "variant", "account_name", "owner_attested"}:
            raise ValueError("MFFU pairing requires exact program, stage, size, variant and account-owner attestation")
        connection_id = self._label(config["connection_id"], 64)
        program = self._label(config["program"], 100)
        stage = self._label(config["stage"], 32)
        size = config["size_usd"]
        if type(size) is not int or size <= 0 or config["owner_attested"] is not True:
            raise ValueError("exact account size and account-owner attestation are required")
        variant = self._label(config["variant"], 100)
        if program == "Pro" and variant != "Default / no add-on":
            raise ValueError("MFFU program selection is not pairable: Pro requires its catalog default/no-add-on variant")
        if program == "Pro 50K One Day" and variant != "Default / no add-on":
            raise ValueError("MFFU program selection is not pairable: Pro One Day requires the catalog default/no-add-on variant")
        account_name = self._label(config["account_name"], 128)
        resolution = resolve_mffu_program({
            "program": program, "stage": stage, "size_usd": size, "variant": variant,
        })
        if not isinstance(resolution, dict) or resolution.get("limits") is None:
            blockers = resolution.get("blockers", []) if isinstance(resolution, dict) else []
            reason = blockers[0] if blockers and isinstance(blockers[0], str) else "EXACT_MFFU_SELECTION_UNRESOLVED"
            raise ValueError(f"MFFU program selection is not pairable: {reason}")
        selected_profile = {
            "connection_id": connection_id, "program": program, "stage": stage,
            "size_usd": size, "variant": variant, "account_name": account_name, "owner_attested": True,
        }
        selected_profile["_mffu_profile_binding"] = self._profile_binding(selected_profile)
        selected_profile["_mffu_pairing_complete"] = True
        code = secrets.token_urlsafe(24)
        with self._lock:
            self._pairing[hashlib.sha256(code.encode()).hexdigest()] = (self.clock() + 300, {
                **selected_profile,
            })
        return {"pairing_code": code, "expires_in_seconds": 300, "pairing_method": "NinjaTrader AddOn on this same trader-owned computer"}

    def exchange(self, code):
        if not isinstance(code, str) or not 20 <= len(code) <= 100:
            raise ValueError("invalid or expired pairing code")
        digest = hashlib.sha256(code.encode()).hexdigest()
        now = self.clock()
        with self._lock:
            entry = self._pairing.pop(digest, None)
            if entry is None or entry[0] <= now:
                raise ValueError("invalid or expired pairing code")
            if self._profile_binding(entry[1]) != entry[1].get("_mffu_profile_binding"):
                raise ReadbackStorageError("MFFU profile identity key changed before token exchange")
            # One active MFFU account/session per local ICARUS instance. A new
            # pairing invalidates old tokens so two AddOns cannot race the snapshot.
            self._tokens.clear()
            self._pairing.clear()
            token = secrets.token_urlsafe(32)
            self._tokens[hashlib.sha256(token.encode()).hexdigest()] = (now + 86400, entry[1])
            self._profile = entry[1]
            self._snapshot = None
            self._commands.clear()
            self._clear_observed_intents()
            self._clear_account_lifecycle("PAIRING_CHANGED")
            self._armed = False
            self._arm_receipt = None
            session_binding = self._account_session(self._profile)
        binding_id = "mffu-readback-v2:" + hashlib.sha256(session_binding.encode("utf-8")).hexdigest()
        return {"bridge_token": token, "expires_in_seconds": 86400, "readback_binding_id": binding_id}

    def mark_strategy_intent_observer_attached(self, attached):
        if type(attached) is not bool:
            raise ValueError("observer status must be boolean")
        with self._lock:
            self._strategy_intent_observer_attached = attached

    def observe_intent(self, intent):
        """Record a bounded strategy proposal for visibility; never create a broker command."""
        required = {"schema_version", "intent_id", "sequence", "source", "asset", "bar_index",
                    "bar_ts", "method", "args", "execution_authorized"}
        try:
            if not isinstance(intent, dict) or set(intent) != required:
                return {"accepted": False, "reason": "INVALID_INTENT_SCHEMA", "execution_authorized": False}
            if intent["schema_version"] != "icarus.strategy-order-intent/1" or intent["execution_authorized"] is not False:
                return {"accepted": False, "reason": "UNAUTHORIZED_OR_UNKNOWN_INTENT_SCHEMA", "execution_authorized": False}
            intent_id = self._label(intent["intent_id"], 256)
            source = self._label(intent["source"], 32)
            asset = self._label(intent["asset"], 64).upper()
            method = self._label(intent["method"], 32)
            if source not in {"PulseStrategy", "ICARUS_ADMIN"}:
                return {"accepted": False, "reason": "UNSUPPORTED_INTENT_SOURCE", "execution_authorized": False}
            if method not in {"entry", "exit", "close", "cancel", "cancel_pending_entries"}:
                return {"accepted": False, "reason": "UNSUPPORTED_INTENT_METHOD", "execution_authorized": False}
            if type(intent["sequence"]) is not int or intent["sequence"] < 1:
                return {"accepted": False, "reason": "INVALID_INTENT_SEQUENCE", "execution_authorized": False}
            if type(intent["bar_index"]) is not int or intent["bar_index"] < -1:
                return {"accepted": False, "reason": "INVALID_INTENT_BAR_INDEX", "execution_authorized": False}
            bar_ts = intent["bar_ts"]
            if bar_ts is not None and (type(bar_ts) is not int or bar_ts <= 0):
                return {"accepted": False, "reason": "INVALID_INTENT_BAR_TIME", "execution_authorized": False}
            args = intent["args"]
            if not isinstance(args, dict) or len(args) > 32 or any(not isinstance(key, str) or len(key) > 64 for key in args):
                return {"accepted": False, "reason": "INVALID_INTENT_ARGUMENTS", "execution_authorized": False}
            encoded = json.dumps(args, sort_keys=True, separators=(",", ":"), allow_nan=False)
            if len(encoded) > 8192:
                return {"accepted": False, "reason": "INTENT_ARGUMENTS_TOO_LARGE", "execution_authorized": False}
        except (TypeError, ValueError, OverflowError):
            return {"accepted": False, "reason": "INVALID_INTENT", "execution_authorized": False}
        with self._lock:
            snap = self._snapshot
            fresh = self._fresh(snap)
            if self._profile is None or not fresh:
                return {"accepted": False, "reason": "FRESH_MFFU_SIMULATION_SESSION_REQUIRED", "execution_authorized": False}
            if self._journal is None and intent_id in self._seen_intent_ids:
                return {"accepted": False, "duplicate": True, "reason": "DUPLICATE_INTENT_ID", "execution_authorized": False}
            if method == "entry":
                direction = intent["args"].get("direction")
                side = "long" if type(direction) is int and direction == 1 else (
                    "short" if type(direction) is int and direction == -1 else None
                )
                assessment = evaluate_mffu_intent(
                    self._profile,
                    {
                        "received_at": snap["received_at"],
                        "positions": snap["positions"],
                        "open_orders": snap["open_orders"],
                    },
                    {
                        "symbol": asset,
                        "side": side,
                        "quantity": intent["args"].get("qty"),
                    },
                    now=self.clock(),
                )
                preflight = {
                    "status": "BLOCKED",
                    "blockers": assessment["blockers"],
                    "projected_exposure": assessment["projected_exposure"],
                }
            else:
                preflight = {
                    "status": "BLOCKED",
                    "blockers": ["NINJATRADER_ORDER_ROUTE_NOT_IMPLEMENTED"],
                    "projected_exposure": None,
                }
            normalized = {
                "intent_id": intent_id, "sequence": intent["sequence"], "source": source,
                "asset": asset, "bar_index": intent["bar_index"], "bar_ts": bar_ts,
                "method": method, "args": json.loads(encoded), "received_at": self.clock(),
                "status": "OBSERVED_ONLY_BLOCKED", "preflight": preflight,
                "execution_authorized": False,
            }
            if self._journal is not None:
                account_session = self._account_session(self._profile)
                try:
                    proposal = self._journal.record_strategy_proposal(account_session, intent)
                except ValueError:
                    return {"accepted": False, "reason": "INVALID_INTENT", "execution_authorized": False}
                except Exception:
                    self._lifecycle_projection_issues.add("DURABLE_PROPOSAL_JOURNAL_FAILURE")
                    return {"accepted": False, "reason": "DURABLE_PROPOSAL_JOURNAL_FAILURE",
                            "execution_authorized": False}
                if proposal["status"] == "CONFLICT":
                    return {"accepted": False, "duplicate": False,
                            "reason": "INTENT_ID_CONFLICT", "execution_authorized": False}
                if proposal["status"] == "DUPLICATE":
                    return {"accepted": False, "duplicate": True,
                            "reason": "DUPLICATE_INTENT_ID", "execution_authorized": False}
            normalized["simulation_candidate"] = self._prepare_entry_candidate(normalized)
            if len(self._observed_intents) == self._observed_intents.maxlen:
                expired = self._observed_intents.popleft()
                self._seen_intent_ids.discard(expired["intent_id"])
            self._observed_intents.append(normalized)
            self._seen_intent_ids.add(intent_id)
            return {"accepted": True, "intent_id": intent_id, "status": normalized["status"],
                    "execution_authorized": False, "orders_blocked": True}

    def _prepare_entry_candidate(self, proposal):
        """Translate the production observer's entry; preparation never dispatches."""
        blockers: list[str] = []
        result = {"status": "CANDIDATE_BLOCKED", "blockers": blockers,
                  "execution_authorized": False, "candidate_command_id": None}
        if proposal["method"] != "entry":
            blockers.append("STRATEGY_OPERATION_REQUIRES_BROKER_TARGET_ADAPTER")
            return result
        instrument = self._simulation_instruments.get(proposal["asset"])
        if instrument is None:
            blockers.append("EXACT_NINJATRADER_CONTRACT_NOT_CONFIGURED")
        route = self._simulation_route
        if route is None:
            blockers.append("DURABLE_SIMULATION_ROUTE_NOT_CONFIGURED")
        else:
            if not route.enabled:
                blockers.append("SIMULATION_ROUTE_DISABLED")
            if route.admission is None:
                blockers.append("SIMULATION_ADMISSION_NOT_AVAILABLE")
        if instrument is None:
            return result
        args = proposal["args"]
        direction = args.get("direction")
        if type(direction) is not int or direction not in {-1, 1}:
            blockers.append("EXPLICIT_ENTRY_DIRECTION_REQUIRED")
            return result
        limit = args.get("limit")
        intent = {
            "intent_id": proposal["intent_id"], "source": proposal["source"],
            "account_session": self._account_session(self._profile), "scope": "Simulation",
            "instrument": instrument, "operation": "submit",
            "action": "Buy" if direction == 1 else "SellShort",
            "order_type": "Market" if limit is None else "Limit",
            "quantity": args.get("qty"), "limit_price": 0.0 if limit is None else limit,
            "stop_price": 0.0,
        }
        try:
            _, command_id, payload = MffuSimulationRoute._intent(intent)
        except (ValueError, TypeError, OverflowError):
            blockers.append("STRATEGY_ENTRY_CANNOT_MAP_TO_EXACT_BROKER_OPERATION")
            return result
        result.update(candidate_command_id=command_id, operation="submit", instrument=instrument,
                      action=payload["action"], order_type=payload["order_type"], quantity=payload["quantity"])
        if blockers:
            return result
        try:
            if route is None:
                raise PermissionError("durable route unavailable")
            candidate = route.produce(intent)
        except PermissionError:
            blockers.append("CURRENT_SIMULATION_ADMISSION_NOT_AFFIRMED")
        except Exception:
            blockers.append("DURABLE_SIMULATION_CANDIDATE_UNAVAILABLE")
        else:
            result.update(status="CANDIDATE_RECORDED_DISPATCH_BLOCKED", state=candidate["state"])
        return result

    def _clear_observed_intents(self):
        self._observed_intents.clear()
        self._seen_intent_ids.clear()

    def _clear_account_lifecycle(self, reason):
        self._account_events.clear()
        self._seen_account_event_ids.clear()
        self._account_event_fingerprints.clear()
        self._lifecycle_orders.clear()
        self._lifecycle_executions.clear()
        self._lifecycle_projection_issues.clear()
        self._lifecycle_projection_issues.add(reason)
        self._lifecycle_last_event_time = None

    def _invalidate_account_session(self, reason):
        self._tokens.clear()
        self._snapshot = None
        self._clear_observed_intents()
        self._clear_account_lifecycle(reason)
        self._commands.clear()
        self._armed = False
        self._arm_receipt = None

    def _session(self, token):
        if not isinstance(token, str):
            return None
        digest = hashlib.sha256(token.encode()).hexdigest()
        row = self._tokens.get(digest)
        if row is None or row[0] <= self.clock():
            self._tokens.pop(digest, None)
            return None
        return row[1]

    def _fresh(self, snap):
        now = self.clock()
        return bool(snap and snap["connected"] and 0 <= now - snap["received_at"] <= 5
                    and any(expiry > now and profile == self._profile
                            for expiry, profile in self._tokens.values()))

    def ingest(self, token, snapshot):
        with self._lock:
            if self._session(token) is None:
                raise PermissionError("invalid, superseded, or expired bridge session")
            try:
                return self._ingest_authenticated(token, snapshot)
            except (ValueError, TypeError, OverflowError):
                self._snapshot = None
                self.status()
                raise

    def _ingest_authenticated(self, token, snapshot):
        if not isinstance(snapshot, dict) or set(snapshot) != {
            "schema_version", "platform", "connection_name", "connection_mode", "connected", "account_name",
            "account_type", "currency", "cash", "net_liquidation", "unrealized_pnl",
            "realized_pnl", "gross_realized_pnl", "execution_count",
            "buying_power", "initial_margin", "maintenance_margin", "intraday_margin",
            "excess_initial_margin", "excess_maintenance_margin", "excess_intraday_margin",
            "positions", "open_orders",
        }:
            raise ValueError("invalid NinjaTrader snapshot schema")
        with self._lock:
            profile = self._session(token)
            if profile is None or profile != self._profile:
                raise PermissionError("invalid, superseded, or expired bridge session")
            if snapshot["account_type"] != "Simulation" or snapshot["connection_mode"] != "Simulation":
                self._invalidate_account_session("NON_SIMULATION_MODE")
                raise ValueError("only a connected MFFU Simulation platform session is accepted")
            if (snapshot["schema_version"] != "icarus.mffu-ninjatrader/1"
                    or snapshot["platform"] != "NinjaTrader"
                    or type(snapshot["connected"]) is not bool
                    or snapshot["account_type"] != "Simulation"
                    or snapshot["connection_mode"] != "Simulation"):
                raise ValueError("only a connected MFFU Simulation platform session is accepted")
            connection_name = self._label(snapshot["connection_name"], 128)
            account_name = self._label(snapshot["account_name"], 128)
            if connection_name.casefold() != "my ninjatrader":
                self._invalidate_account_session("CONNECTION_SELECTION_CHANGED")
                raise ValueError("select the MFFU My NinjaTrader connection in NinjaTrader Desktop")
            if account_name != profile["account_name"]:
                self._invalidate_account_session("ACCOUNT_SELECTION_CHANGED")
                raise ValueError("NinjaTrader account name does not match the account selected for this ICARUS pairing")
            if snapshot["currency"] not in {"USD", None}:
                raise ValueError("unsupported account currency")
            margin_fields=("buying_power", "initial_margin", "maintenance_margin", "intraday_margin",
                "excess_initial_margin", "excess_maintenance_margin", "excess_intraday_margin")
            for field in ("cash", "net_liquidation", "unrealized_pnl", "realized_pnl", "gross_realized_pnl", *margin_fields):
                if snapshot[field] is not None:
                    self._num(snapshot[field])
            execution_count = snapshot["execution_count"]
            if type(execution_count) is not int or not 0 <= execution_count <= 100000:
                raise ValueError("invalid current-session execution count")
            positions, orders = snapshot["positions"], snapshot["open_orders"]
            if not isinstance(positions, list) or len(positions) > 200 or not isinstance(orders, list) or len(orders) > 500:
                raise ValueError("account snapshot exceeds bounds")
            clean_positions = []
            for row in positions:
                if not isinstance(row, dict) or set(row) != {"instrument", "quantity", "average_price", "market_position"}:
                    raise ValueError("invalid position row")
                quantity = self._num(row["quantity"])
                if quantity != int(quantity):
                    raise ValueError("fractional futures position")
                clean_positions.append({"instrument": self._label(row["instrument"]), "quantity": int(quantity),
                    "average_price": self._num(row["average_price"]), "market_position": self._label(row["market_position"], 24)})
            clean_orders = []
            for row in orders:
                if not isinstance(row, dict) or set(row) != {"instrument", "name", "state", "quantity"}:
                    raise ValueError("invalid open order row")
                quantity = self._num(row["quantity"])
                if quantity != int(quantity):
                    raise ValueError("fractional futures order quantity")
                clean_orders.append({"instrument": self._label(row["instrument"]), "name": self._label(row["name"]),
                    "state": self._label(row["state"], 32), "quantity": int(quantity)})
            prior = self._snapshot
            if (prior and not self._fresh(prior)) or (prior is None and "STALE_SNAPSHOT_RESET" in self._lifecycle_projection_issues):
                self._clear_observed_intents()
                self._clear_account_lifecycle("SNAPSHOT_GAP_RESET")
                self._armed = False
                self._arm_receipt = None
                self._commands.clear()
            self._snapshot = {
                "connected": snapshot["connected"], "connection_name": connection_name,
                "connection_mode": snapshot["connection_mode"], "account_name": account_name,
                "account_type": "Simulation", "currency": snapshot["currency"], "execution_count": execution_count,
                "cash": snapshot["cash"], "net_liquidation": snapshot["net_liquidation"],
                "unrealized_pnl": snapshot["unrealized_pnl"],
                "realized_pnl": snapshot["realized_pnl"],
                "gross_realized_pnl": snapshot["gross_realized_pnl"],
                **{field:snapshot[field] for field in margin_fields}, "positions": clean_positions,
                "open_orders": clean_orders, "received_at": self.clock(),
                "identity_source": "OWNER_ATTESTED_MFFU_CONNECTION_NAME",
            }
            if not snapshot["connected"]:
                self._clear_observed_intents()
                self._clear_account_lifecycle("DISCONNECTED_RESET")
                self._armed = False
                self._arm_receipt = None
                self._commands.clear()
            return self.status()

    def invalidate_authenticated_observation(self, token):
        """Clear a malformed authenticated callback without affecting other sessions."""
        with self._lock:
            if self._session(token) is None:
                return False
            self._snapshot = None
            self.status()
            return True

    def ingest_event(self, token, event):
        """Accept NinjaTrader lifecycle readback only; never authorize trades."""
        with self._lock:
            if self._session(token) is None:
                raise PermissionError("invalid, superseded, or expired bridge session")
            try:
                if isinstance(event, dict) and isinstance(event.get("event_id"), str):
                    exact_event_id = self._label(event["event_id"], 128)
                    if exact_event_id != event["event_id"]:
                        raise ValueError("NinjaTrader lifecycle event ID must be exact")
                if isinstance(event, dict) and event.get("schema_version") == "icarus.mffu-command-result/1":
                    result = self._ingest_command_result_authenticated(token, event)
                elif isinstance(event, dict) and event.get("schema_version") == "icarus.mffu-operation-observation/1":
                    result = self._ingest_operation_observation_authenticated(token, event)
                else:
                    result = self._ingest_event_authenticated(token, event)
                durable_receipt_store = self._journal is not None or self._readback_journal is not None
                if isinstance(result, dict) and (result.get("accepted") is True or result.get("duplicate") is True):
                    result = dict(result)
                    if result.get("duplicate") is True or durable_receipt_store:
                        result["baseline_reconciled"] = False
                        result["ledger_reconciled"] = False
                    result["execution_authorized"] = False
                    if (durable_receipt_store and isinstance(event, dict)
                            and isinstance(event.get("event_id"), str)):
                        result["event_id"] = event["event_id"]
                return result
            except _NormalizedStorageError:
                self.invalidate_authenticated_observation(token)
                raise
            except ReadbackStorageError:
                # Raw receipt storage failed before normalization. The same
                # event can be retried while the snapshot is still fresh.
                raise
            except (ValueError, TypeError, OverflowError):
                self.invalidate_authenticated_observation(token)
                raise

    def _ingest_command_result_authenticated(self, token, event):
        """Persist the local API outcome separately from broker terminal facts."""
        required = {
            "schema_version", "event_id", "kind", "account_name", "connection_mode",
            "command_id", "operation", "instrument", "target_order_ids", "dispatch_status",
            "dispatch_started_at_utc", "observed_at_utc",
        }
        if set(event) != required or event["kind"] != "COMMAND_DISPATCH_RESULT":
            raise ValueError("invalid NinjaTrader command-result schema")
        profile = self._session(token)
        if profile is None or profile != self._profile or not self._fresh(self._snapshot):
            raise PermissionError("fresh paired NinjaTrader Simulation snapshot required")
        if event["account_name"] != profile["account_name"] or event["connection_mode"] != "Simulation":
            raise ValueError("command-result account or Simulation mode mismatch")
        event_id = self._label(event["event_id"], 128)
        if event_id != event["event_id"]:
            raise ValueError("command-result event ID must be exact")
        if self._journal is None:
            raise _NormalizedStorageError("durable command-result storage unavailable")
        payload = {key: event[key] for key in (
            "command_id", "operation", "instrument", "target_order_ids", "dispatch_status",
            "dispatch_started_at_utc", "observed_at_utc",
        )}
        try:
            receipt = self._journal.record_dispatch_result(self._account_session(profile), event_id, payload)
        except KeyError as exc:
            raise ValueError("command-result does not identify a dispatched command") from exc
        except (ValueError, TypeError):
            raise
        except Exception as exc:
            raise _NormalizedStorageError("durable command-result storage unavailable") from exc
        conflict = receipt["status"] == "CONFLICT"
        if conflict:
            self._lifecycle_projection_issues.add("COMMAND_DISPATCH_RESULT_CONFLICT")
        return {
            "accepted": not conflict, "duplicate": receipt["status"] == "DUPLICATE",
            "reason": "COMMAND_DISPATCH_RESULT_CONFLICT" if conflict else "COMMAND_DISPATCH_RESULT_RECORDED",
            "command_id": event["command_id"], "dispatch_status": event["dispatch_status"],
            "broker_outcome_confirmed": False, "ledger_reconciled": False,
            "execution_authorized": False,
        }

    def _ingest_operation_observation_authenticated(self, token, event):
        """Store a distinct post-call sample without inferring broker causality."""
        envelope = {"schema_version", "event_id", "kind", "account_name", "connection_mode"}
        if not envelope.issubset(event) or event["kind"] != "OPERATION_STATE_OBSERVED":
            raise ValueError("invalid NinjaTrader operation observation schema")
        if event.get("operation") == "flatten":
            raise ValueError("flatten observations require a contemporaneous broker inventory baseline")
        profile = self._session(token)
        snap = self._snapshot
        if profile is None or profile != self._profile or snap is None or not self._fresh(snap):
            raise PermissionError("fresh paired NinjaTrader Simulation snapshot required")
        if event["account_name"] != profile["account_name"] or event["connection_mode"] != "Simulation":
            raise ValueError("operation observation account or Simulation mode mismatch")
        if self._journal is None:
            raise _NormalizedStorageError("durable operation observation storage unavailable")
        try:
            status = self._journal.record_operation_observation(
                self._account_session(profile), event["event_id"],
                {k: v for k, v in event.items() if k not in envelope},
            )
        except (ValueError, TypeError):
            raise
        except Exception as exc:
            raise _NormalizedStorageError("durable operation observation storage unavailable") from exc
        conflict = status == "CONFLICT"
        if conflict:
            self._lifecycle_projection_issues.add("OPERATION_OBSERVATION_CONFLICT")
        return {
            "accepted": not conflict, "duplicate": status == "DUPLICATE",
            "reason": "OPERATION_OBSERVATION_CONFLICT" if conflict else "OPERATION_OBSERVATION_RECORDED",
            "command_id": event["command_id"], "operation": event["operation"],
            "broker_outcome_confirmed": False, "ledger_reconciled": False, "execution_authorized": False,
        }

    def _ingest_event_authenticated(self, token, event):
        required = {
            "schema_version", "event_id", "kind", "account_name", "instrument",
            "order_id", "execution_id", "observed_at_utc", "order_state", "action",
            "order_type", "quantity", "filled", "execution_quantity", "execution_operation", "price", "average_fill_price",
            "limit_price", "stop_price",
        }
        version_two_fields = required | {"command_id", "name_tag"}
        if not isinstance(event, dict):
            raise ValueError("invalid NinjaTrader lifecycle event schema")
        schema_version = event.get("schema_version")
        if schema_version == "icarus.mffu-ninjatrader-event/1" and set(event) == required:
            command_id = None
            name_tag = None
        elif schema_version == "icarus.mffu-ninjatrader-event/2" and set(event) == version_two_fields:
            command_id = None if event["command_id"] is None else self._label(event["command_id"], 128)
            name_tag = None if event["name_tag"] is None else self._label(event["name_tag"], 128)
            if command_id is not None and name_tag != "ICARUS-CMD-" + command_id:
                raise ValueError("command id must match the full NinjaTrader order name tag")
        else:
            raise ValueError("invalid NinjaTrader lifecycle event schema")
        with self._lock:
            profile = self._session(token)
            if profile is None or profile != self._profile:
                raise PermissionError("invalid, superseded, or expired bridge session")
            snap = self._snapshot
            if not self._fresh(snap):
                raise PermissionError("fresh NinjaTrader Simulation snapshot required")
            if schema_version not in {"icarus.mffu-ninjatrader-event/1", "icarus.mffu-ninjatrader-event/2"}:
                raise ValueError("unsupported NinjaTrader lifecycle event schema")
            kind = self._label(event["kind"], 32)
            if kind not in {"ORDER_UPDATE", "EXECUTION_UPDATE"}:
                raise ValueError("unsupported NinjaTrader lifecycle event kind")
            event_id = self._label(event["event_id"], 128)
            account_name = self._label(event["account_name"], 128)
            if account_name != profile["account_name"]:
                raise ValueError("NinjaTrader lifecycle event account does not match the paired account")
            instrument = self._label(event["instrument"], 128)
            event_time = self._label(event["observed_at_utc"], 64)
            try:
                parsed_time = datetime.fromisoformat(event_time.replace("Z", "+00:00"))
            except ValueError as exc:
                raise ValueError("invalid lifecycle event time") from exc
            if parsed_time.tzinfo is None or parsed_time.utcoffset() != timezone.utc.utcoffset(parsed_time):
                raise ValueError("lifecycle event time must be UTC")
            order_id = None if event["order_id"] is None else self._label(event["order_id"], 128)
            execution_id = None if event["execution_id"] is None else self._label(event["execution_id"], 128)
            execution_quantity = event["execution_quantity"]
            execution_operation = event["execution_operation"]
            if kind == "EXECUTION_UPDATE":
                if (not execution_id or type(execution_operation) is not str
                        or execution_operation not in {"Add", "Update", "Correction", "Remove"}
                        or type(execution_quantity) is not int or execution_quantity < 0):
                    raise ValueError("execution update requires an id, known operation and nonnegative quantity")
                if execution_operation != "Remove" and (execution_quantity <= 0 or event["price"] is None):
                    raise ValueError("added or updated execution requires a positive quantity and fill price")
                if (event["quantity"] is None) != (event["filled"] is None):
                    raise ValueError("execution order quantity and filled amount must both be present or absent")
            elif execution_quantity is not None or execution_operation is not None:
                raise ValueError("order update cannot include execution fields")
            order_state = None if event["order_state"] is None else self._label(event["order_state"], 32)
            action = None if event["action"] is None else self._label(event["action"], 32)
            order_type = None if event["order_type"] is None else self._label(event["order_type"], 32)
            quantity, filled = event["quantity"], event["filled"]
            if quantity is not None and (type(quantity) is not int or quantity <= 0):
                raise ValueError("invalid lifecycle event order quantity")
            if filled is not None and (type(filled) is not int or filled < 0):
                raise ValueError("invalid lifecycle event filled amount")
            if kind == "ORDER_UPDATE" and (quantity is None or filled is None):
                raise ValueError("order update requires order quantity and filled amount")
            if quantity is not None and filled is not None and filled > quantity:
                raise ValueError("filled amount exceeds order quantity")
            clean = {
                "event_id": event_id, "kind": kind, "account_name": account_name,
                "instrument": instrument, "order_id": order_id, "execution_id": execution_id,
                "command_id": command_id, "name_tag": name_tag,
                "observed_at_utc": event_time, "order_state": order_state,
                "action": action, "order_type": order_type, "quantity": quantity, "filled": filled,
                "execution_quantity": execution_quantity, "execution_operation": execution_operation,
                "price": None if event["price"] is None else self._num(event["price"]),
                "average_fill_price": None if event["average_fill_price"] is None else self._num(event["average_fill_price"]),
                "limit_price": None if event["limit_price"] is None else self._num(event["limit_price"]),
                "stop_price": None if event["stop_price"] is None else self._num(event["stop_price"]),
                "received_at": self.clock(),
            }
            fingerprint = json.dumps(
                {key: value for key, value in clean.items() if key != "received_at"},
                sort_keys=True, separators=(",", ":"), allow_nan=False,
            )
            readback_duplicate = False
            durable_execution_projection = None
            route_reconciliation = None
            if self._readback_journal is not None:
                receipt_status = self._readback_journal.record(
                    account_name, {k: v for k, v in clean.items() if k != "received_at"}, clean["received_at"],
                    profile_binding=self._account_session(profile),
                )
                if receipt_status in {"PROFILE_BINDING_MISMATCH", "PROFILE_BINDING_UNAVAILABLE"}:
                    reason = (
                        "READBACK_PROFILE_BINDING_MISMATCH"
                        if receipt_status == "PROFILE_BINDING_MISMATCH"
                        else "READBACK_PROFILE_BINDING_UNAVAILABLE"
                    )
                    self._lifecycle_projection_issues.add(reason)
                    return {"accepted": False, "duplicate": True, "event_id": event_id,
                            "reason": reason,
                            "execution_authorized": False, "ledger_reconciled": False,
                            "baseline_reconciled": False}
                readback_duplicate = receipt_status == "DUPLICATE"
            if self._journal is not None:
                receipt_payload = {key: value for key, value in clean.items() if key != "received_at"}
                fact_type = "EXECUTION" if kind == "EXECUTION_UPDATE" else "ORDER_OUTCOME"
                durable_projection = None
                try:
                    receipt = self._journal.record_observation(
                        self._account_session(profile), "account_event", event_id, receipt_payload,
                    )
                    if receipt == "CONFLICT":
                        self._lifecycle_projection_issues.add("DUPLICATE_EVENT_ID_CONFLICT")
                        return {"accepted": False, "duplicate": False,
                                "reason": "DUPLICATE_EVENT_ID_CONFLICT",
                                "execution_authorized": False, "ledger_reconciled": False}
                    session_key = self._account_session(profile)
                    fact_fields = {
                        "fact_type": fact_type, "instrument": instrument, "order_id": order_id,
                        "command_id": command_id, "name_tag": name_tag,
                        "execution_id": execution_id if fact_type == "EXECUTION" else None,
                        "operation": execution_operation if fact_type == "EXECUTION" else None,
                        "order_state": order_state, "action": action, "order_type": order_type,
                        "quantity": quantity, "filled": filled,
                        "execution_quantity": execution_quantity if fact_type == "EXECUTION" else None,
                        "price": clean["price"], "average_fill_price": clean["average_fill_price"],
                        "limit_price": clean["limit_price"], "stop_price": clean["stop_price"],
                        "observed_at_utc": event_time,
                    }
                    original = self._journal.route_intent(session_key, command_id) if command_id else None
                    if original is not None and self._simulation_route is not None:
                        # Validate source/command/target bindings BEFORE storing a
                        # command-correlated fact or advancing its journal state.
                        try:
                            observed = self._simulation_route.reconcile_by_command(
                                session_key, command_id, event_id,
                                {**fact_fields, "account_session": session_key},
                                ledger_sink=self._commit_simulation_strategy_event,
                            )
                        except (ValueError, TypeError):
                            self._lifecycle_projection_issues.add("SIMULATION_ROUTE_CALLBACK_MISMATCH")
                            return {"accepted": False, "reason": "SIMULATION_ROUTE_CALLBACK_MISMATCH",
                                    "execution_authorized": False, "ledger_reconciled": False}
                        if observed.get("status") == "BLOCKED":
                            return {"accepted": False, "reason": observed["reason"],
                                    "execution_authorized": False, "ledger_reconciled": False}
                        fact = observed
                        route_reconciliation = {
                            "status": observed["reconciliation_state"],
                            # This bridge journal stores an immutable correlated
                            # execution event. It does not update strategy
                            # positions/P&L, so full ledger reconciliation stays false.
                            "strategy_ledger_event_committed": observed["strategy_ledger_event_committed"],
                            "ledger_reconciled": False,
                            "baseline_reconciled": False,
                        }
                    else:
                        fact = self._journal.record_broker_fact(session_key, event_id, **fact_fields)
                    if fact_type == "EXECUTION":
                        durable_projection = self._journal.execution_projection(
                            self._account_session(profile), execution_id,
                        )
                        durable_execution_projection = {
                            "latest_event_id": durable_projection["latest_event_id"],
                            "active": durable_projection["active"],
                            "correlation_status": durable_projection["correlation_status"],
                        }
                except Exception:
                    self._lifecycle_projection_issues.add("DURABLE_BROKER_EVENT_JOURNAL_FAILURE")
                    if self._readback_journal is not None:
                        raise _NormalizedStorageError("normalized fact journal unavailable")
                    return {"accepted": False, "reason": "DURABLE_BROKER_EVENT_JOURNAL_FAILURE",
                            "execution_authorized": False, "ledger_reconciled": False}
                if fact["status"] == "CONFLICT" and fact["projection_status"] != "CONFLICT":
                    self._lifecycle_projection_issues.add("DUPLICATE_EVENT_ID_CONFLICT")
                    return {"accepted": False, "duplicate": False,
                            "reason": "DUPLICATE_EVENT_ID_CONFLICT",
                            "execution_authorized": False, "ledger_reconciled": False}
                if receipt == "DUPLICATE" and fact["status"] == "DUPLICATE":
                    return {"accepted": False, "duplicate": True,
                            "reason": "DUPLICATE_ACCOUNT_EVENT",
                            "durable_execution_projection": durable_execution_projection,
                            "simulation_route_reconciliation": route_reconciliation,
                            "baseline_reconciled": False,
                            "execution_authorized": False, "ledger_reconciled": False}
            if readback_duplicate:
                return {"accepted": False, "duplicate": True, "reason": "DUPLICATE_ACCOUNT_EVENT",
                        "durable_execution_projection": durable_execution_projection,
                        "simulation_route_reconciliation": route_reconciliation,
                        "baseline_reconciled": False,
                        "execution_authorized": False, "ledger_reconciled": False}
            if event_id in self._seen_account_event_ids:
                if self._account_event_fingerprints.get(event_id) != fingerprint:
                    self._lifecycle_projection_issues.add("DUPLICATE_EVENT_ID_CONFLICT")
                return {"accepted": False, "duplicate": True, "reason": "DUPLICATE_ACCOUNT_EVENT", "execution_authorized": False}
            if len(self._account_events) == self._account_events.maxlen:
                expired = self._account_events.popleft()
                self._seen_account_event_ids.discard(expired["event_id"])
                self._account_event_fingerprints.pop(expired["event_id"], None)
                self._lifecycle_projection_issues.add("EVENT_WINDOW_OVERFLOW")
            self._account_events.append(clean)
            self._seen_account_event_ids.add(event_id)
            self._account_event_fingerprints[event_id] = fingerprint
            if self._journal is not None and fact["projection_status"] == "CONFLICT":
                self._lifecycle_projection_issues.add("DURABLE_EXECUTION_PROJECTION_CONFLICT")
            else:
                self._apply_lifecycle_projection(clean, parsed_time)
            if self._journal is None:
                return {"accepted": True, "duplicate": False, "status": "READBACK_WINDOW_ONLY", "execution_authorized": False}
            return {"accepted": True, "duplicate": False, "status": "READBACK_WINDOW_ONLY",
                    "durable_fact_status": fact["status"],
                    "durable_execution_projection": durable_execution_projection,
                    "simulation_route_reconciliation": route_reconciliation,
                    "execution_authorized": False, "ledger_reconciled": False}

    def _apply_lifecycle_projection(self, event, parsed_time):
        """Maintain a bounded latest-state projection without claiming complete history."""
        if self._lifecycle_last_event_time and parsed_time < self._lifecycle_last_event_time:
            self._lifecycle_projection_issues.add("EVENT_TIME_REGRESSION")
            return
        self._lifecycle_last_event_time = parsed_time
        if event["kind"] == "ORDER_UPDATE":
            order_id = event["order_id"]
            if order_id is None:
                self._lifecycle_projection_issues.add("ORDER_ID_MISSING")
                return
            prior = self._lifecycle_orders.get(order_id)
            if prior and parsed_time < prior["_observed_time"]:
                self._lifecycle_projection_issues.add("ORDER_UPDATE_OUT_OF_ORDER")
                return
            if prior and prior["instrument"] != event["instrument"]:
                self._lifecycle_projection_issues.add("ORDER_ID_CONFLICT")
                return
            if prior is None and len(self._lifecycle_orders) >= 512:
                self._lifecycle_projection_issues.add("ORDER_PROJECTION_OVERFLOW")
                return
            row = {key: value for key, value in event.items() if key != "received_at"}
            row["_observed_time"] = parsed_time
            self._lifecycle_orders[order_id] = row
            return

        execution_id = event["execution_id"]
        operation = event["execution_operation"]
        prior = self._lifecycle_executions.get(execution_id)
        if prior and any(prior.get(key) != event.get(key) for key in ("account_name", "instrument", "order_id")):
            self._lifecycle_projection_issues.add("EXECUTION_ID_CONFLICT")
            return
        if operation == "Add":
            if prior is not None:
                comparable = ("account_name", "instrument", "order_id", "action", "execution_quantity", "price")
                if any(prior.get(key) != event.get(key) for key in comparable):
                    self._lifecycle_projection_issues.add("EXECUTION_ADD_CONFLICT")
                return
            if len(self._lifecycle_executions) >= 1024:
                self._lifecycle_projection_issues.add("EXECUTION_PROJECTION_OVERFLOW")
                return
        elif prior is None:
            self._lifecycle_projection_issues.add("EXECUTION_UPDATE_WITHOUT_BASELINE")
            return
        elif parsed_time < prior["_observed_time"]:
            self._lifecycle_projection_issues.add("EXECUTION_UPDATE_OUT_OF_ORDER")
            return

        if operation == "Remove":
            self._lifecycle_executions.pop(execution_id, None)
            return
        row = {key: value for key, value in event.items() if key != "received_at"}
        row["_observed_time"] = parsed_time
        self._lifecycle_executions[execution_id] = row

    def status(self):
        with self._lock:
            profile = dict(self._profile) if self._profile else None
            snap = dict(self._snapshot) if self._snapshot else None
            age = None if not snap else max(0.0, self.clock() - snap["received_at"])
            fresh = self._fresh(snap)
            if not fresh:
                self._snapshot = None
                self._clear_observed_intents()
                if self._account_events or self._lifecycle_orders or self._lifecycle_executions:
                    self._clear_account_lifecycle("STALE_SNAPSHOT_RESET")
                self._armed = False
                self._arm_receipt = None
                self._commands.clear()
            journal_history_integrity = {
                "status": "NOT_CONFIGURED",
                "legacy_session_history_unattributed": False,
                "history_complete": False,
                "baseline_reconciled": False,
                "execution_authorized": False,
            }
            if self._journal is not None:
                try:
                    journal_history_integrity = self._journal.profile_history_integrity()
                except Exception:
                    journal_history_integrity = {
                        "status": "PROFILE_HISTORY_STATE_UNAVAILABLE",
                        "legacy_session_history_unattributed": True,
                        "history_complete": False,
                        "baseline_reconciled": False,
                        "execution_authorized": False,
                    }
            legacy_history_unattributed = journal_history_integrity.get("legacy_session_history_unattributed") is not False
            history_blocker = "MFFU_LEGACY_COMMAND_JOURNAL_HISTORY_UNATTRIBUTED"
            usage = {
                "status": "PARTIAL_READBACK_ONLY" if fresh else "UNAVAILABLE",
                "fresh_snapshot": fresh,
                "open_position_count": len(snap.get("positions", [])) if fresh else None,
                "working_order_count": len(snap.get("open_orders", [])) if fresh else None,
                "current_session_execution_count": snap.get("execution_count") if fresh else None,
                "execution_history_scope": "CURRENT_NINJATRADER_SESSION_ONLY" if fresh else "UNAVAILABLE",
                "simulation_connection_mode_verified": bool(fresh and snap.get("connection_mode") == "Simulation"),
                "reported_metrics": [
                    field for field in (
                        "cash", "net_liquidation", "unrealized_pnl", "realized_pnl",
                        "gross_realized_pnl", "buying_power",
                        "initial_margin", "maintenance_margin", "intraday_margin",
                        "excess_initial_margin", "excess_maintenance_margin", "excess_intraday_margin",
                    ) if fresh and snap.get(field) is not None
                ],
                "missing_for_full_verification": [
                    "daily_realized_pnl_and_mffu_session_reset_alignment",
                    "high_water_equity_and_current_mll_floor",
                    "firm_qualified_available_margin",
                    "per_contract_margin_and_product_eligibility",
                    "broker_orders_and_executions_reconciled_to_icarus_ledger",
                    "exact_account_rules_and_portfolio_wide_usage",
                    "complete_execution_history_and_reconciliation_to_icarus_strategy_ledger",
                ],
                "full_account_usage_verified": False,
                "execution_authorized": False,
            }
            projection_issues = sorted(self._lifecycle_projection_issues)
            lifecycle_blockers = [
                "VERIFIED_LIFECYCLE_BASELINE_REQUIRED", "NO_AUTHORITATIVE_LIFECYCLE_BASELINE",
                "EVENT_SEQUENCE_NOT_PRESENT", "NOT_RECONCILED_TO_ICARUS_STRATEGY_LEDGER",
            ]
            if legacy_history_unattributed:
                lifecycle_blockers.append(history_blocker)
            lifecycle_projection = {
                "status": "INCOMPLETE",
                "source": "INBOUND_NINJATRADER_EVENTS_ONLY",
                "observed_event_count": (
                    None if legacy_history_unattributed else len(self._account_events) if fresh else 0
                ),
                "orders": [
                    {key: value for key, value in row.items() if key != "_observed_time"}
                    for row in self._lifecycle_orders.values()
                ] if fresh else [],
                "executions": [
                    {key: value for key, value in row.items() if key != "_observed_time"}
                    for row in self._lifecycle_executions.values()
                ] if fresh else [],
                "issues": projection_issues if fresh else sorted(set(projection_issues) | {"NO_FRESH_SIMULATION_SNAPSHOT"}),
                "history_complete": False,
                "baseline_reconciled": False,
                "reconciled_to_icarus_strategy_ledger": False,
                "blockers": lifecycle_blockers,
                "execution_authorized": False,
            }
            durable_broker_facts = {
                "status": "UNAVAILABLE", "facts": [], "facts_returned": 0,
                "facts_total": None if legacy_history_unattributed else 0,
                "truncated": None if legacy_history_unattributed else False,
                "history_complete": False,
                "legacy_session_history_unattributed": legacy_history_unattributed,
                "baseline_reconciled": False,
                "current_account_state_verified": False,
                "reconciled_to_icarus_strategy_ledger": False, "execution_authorized": False,
            }
            if legacy_history_unattributed:
                durable_broker_facts["blocker"] = history_blocker
                durable_broker_facts["status"] = "UNATTRIBUTED_LEGACY_HISTORY"
            if self._journal is not None and profile is not None:
                try:
                    session_key = self._account_session(profile)
                    facts = self._journal.broker_facts(session_key, limit=64)
                    fact_count = self._journal.broker_fact_count(session_key)
                    durable_broker_facts = {
                        "status": "UNATTRIBUTED_LEGACY_HISTORY" if legacy_history_unattributed else "PERSISTED_OBSERVED_FACTS",
                        "source": "ACCOUNT_SESSION_SQLITE_JOURNAL",
                        "facts": facts, "facts_returned": len(facts),
                        "facts_total": None if legacy_history_unattributed else fact_count,
                        "truncated": None if legacy_history_unattributed else fact_count > len(facts),
                        "history_complete": False,
                        "legacy_session_history_unattributed": legacy_history_unattributed,
                        "baseline_reconciled": False,
                        "current_account_state_verified": False,
                        "reconciled_to_icarus_strategy_ledger": False,
                        "execution_authorized": False,
                    }
                    if legacy_history_unattributed:
                        durable_broker_facts["blocker"] = history_blocker
                except Exception:
                    durable_broker_facts["status"] = "JOURNAL_READ_FAILED"
                    durable_broker_facts["blocker"] = "DURABLE_BROKER_FACT_READBACK_UNAVAILABLE"
            dispatch_readback = {"status": "UNAVAILABLE", "receipts": [], "operation_observations": [],
                                 "operation_acknowledgement_required": True,
                                 "broker_outcomes_confirmed": False, "history_complete": False,
                                 "legacy_session_history_unattributed": legacy_history_unattributed,
                                 "baseline_reconciled": False,
                                 "execution_authorized": False}
            if legacy_history_unattributed:
                dispatch_readback["status"] = "UNATTRIBUTED_LEGACY_HISTORY"
                dispatch_readback["blocker"] = history_blocker
            if self._journal is not None and profile is not None:
                try:
                    session_key = self._account_session(profile)
                    dispatch_readback.update(
                        status="PERSISTED_DISPATCH_RECEIPTS",
                        receipts=self._journal.dispatch_results(session_key, limit=64),
                        operation_observations=self._journal.operation_observations(session_key, limit=64),
                    )
                except Exception:
                    dispatch_readback["status"] = "JOURNAL_READ_FAILED"
            if legacy_history_unattributed:
                dispatch_readback["status"] = "UNATTRIBUTED_LEGACY_HISTORY"
                dispatch_readback["blocker"] = history_blocker
            return {
                "schema_version": "icarus.mffu-bridge-status/1",
                "provider": "My Funded Futures",
                "platform": "NinjaTrader Desktop",
                "profile": profile,
                "connection_status": "CONNECTED_SIMULATED" if fresh else "DISCONNECTED_OR_STALE",
                "account": snap if fresh else None,
                "account_usage_verification": usage,
                "account_identity_verified_by_firm": False,
                "owner_attestation_required": True,
                "policy_status": "UNVERIFIED",
                "public_rule_preview": resolve_mffu_program(profile),
                "account_margin_readback_available": bool(fresh and any(snap.get(k) is not None for k in ("buying_power", "initial_margin", "maintenance_margin", "intraday_margin"))),
                "strategy_intent_observer": "ATTACHED" if self._strategy_intent_observer_attached else "NOT_ATTACHED",
                "strategy_intent_count": (
                    None if legacy_history_unattributed else len(self._observed_intents) if fresh else 0
                ),
                "account_lifecycle_event_count": (
                    None if legacy_history_unattributed else len(self._account_events) if fresh else 0
                ),
                "durable_readback_receipts_enabled": self._journal is not None,
                "durable_command_journal_history_integrity": journal_history_integrity,
                "durable_strategy_intent_receipt_count": (
                    None if legacy_history_unattributed else (
                        self._journal.observation_count(self._account_session(profile), "strategy_intent")
                        if self._journal is not None and profile else 0
                    )
                ),
                "durable_account_event_receipt_count": (
                    None if legacy_history_unattributed else (
                        self._journal.observation_count(self._account_session(profile), "account_event")
                        if self._journal is not None and profile else 0
                    )
                ),
                "durable_broker_fact_readback": durable_broker_facts,
                "durable_command_dispatch_readback": dispatch_readback,
                "durable_event_receipts_are_complete_history": False,
                "durable_event_receipts_are_an_event_ledger": False,
                "event_retry_after_receipt_commit_may_skip_projection_recovery": True,
                "verified_lifecycle_baseline_required": True,
                "baseline_reconciled": False,
                "account_lifecycle_events_are_readback_only": True,
                "account_lifecycle_projection": lifecycle_projection,
                "readback_comparison": compare_readback(self._account_events) if fresh else None,
                "durable_lifecycle_receipts_configured": self._readback_journal is not None,
                "last_account_lifecycle_event": ({
                    key: self._account_events[-1][key] for key in (
                        "event_id", "kind", "instrument", "order_id", "execution_id",
                        "observed_at_utc", "order_state", "action", "order_type",
                        "quantity", "filled", "execution_quantity", "execution_operation", "price", "average_fill_price",
                    )
                } if fresh and self._account_events else None),
                "last_strategy_intent": ({
                    **{key: self._observed_intents[-1][key] for key in ("intent_id", "source", "asset", "method", "received_at", "status")},
                    "preflight_status": self._observed_intents[-1]["preflight"]["status"],
                    "preflight_blockers": list(self._observed_intents[-1]["preflight"]["blockers"]),
                    "projected_exposure": self._observed_intents[-1]["preflight"]["projected_exposure"],
                    "simulation_candidate": {
                        **self._observed_intents[-1]["simulation_candidate"],
                        "blockers": list(self._observed_intents[-1]["simulation_candidate"]["blockers"]),
                    },
                } if fresh and self._observed_intents else None),
                "strategy_intents_are_proposals_only": True,
                "per_contract_margin_verified": False,
                "asset_eligibility_filter_active": False,
                "execution_authorized": False,
                "armed": False,
                "new_intents_blocked": True,
                "freshness_seconds": age,
                "order_route": "SIMULATION_EXECUTOR_PRESENT_POLICY_BLOCKED",
                "blockers": [
                    "MFFU_ACCOUNT_RULES_NOT_VERIFIED", "FIRM_IDENTITY_NOT_VERIFIED",
                    "NEWS_CALENDAR_AND_REQUIRED_FLATTEN_WINDOW_NOT_VERIFIED",
                    "CURRENT_MARGIN_AND_CAPACITY_NOT_VERIFIED",
                    "BROKER_EXECUTIONS_NOT_RECONCILED_TO_ICARUS_STRATEGY_LEDGER", "ORDER_ROUTE_NOT_QUALIFIED",
                    *([history_blocker] if legacy_history_unattributed else []),
                ],
            }

    def commands(self, token):
        with self._lock:
            if self._session(token) is None:
                raise PermissionError("invalid or expired bridge session")
            # The AddOn has Simulation-only command handlers, but this session
            # cannot issue commands until every account-specific gate is proven.
            return {"commands": [], "execution_authorized": False, "orders_blocked": True,
                    "supported_operations": ["submit", "cancel", "change"],
                    "blockers": ["MFFU_ACCOUNT_RULES_NOT_VERIFIED", "NEWS_CALENDAR_AND_REQUIRED_FLATTEN_WINDOW_NOT_VERIFIED", "CURRENT_MARGIN_AND_CAPACITY_NOT_VERIFIED", "BROKER_EXECUTIONS_NOT_RECONCILED_TO_ICARUS_STRATEGY_LEDGER", "ORDER_ROUTE_NOT_QUALIFIED"]}

    def close(self):
        with self._lock:
            self._pairing.clear()
            self._tokens.clear()
            self._commands.clear()
            self._clear_observed_intents()
            self._clear_account_lifecycle("BRIDGE_CLOSED")
            self._snapshot = None
            self._profile = None
            self._armed = False
            self._arm_receipt = None
            if self._journal is not None:
                self._journal.close()
