"""Append-only cross-layer decision traces for ICARUS.

A trace links research evidence, recorded feed SLOs, the risk decision, the
immutable intent and the execution receipt into one hash-chained audit record.
It is deliberately provider-free and never grants execution or production
authority: every event carries both authority flags as literal false.

The trace is strict where the execution journal is tolerant. A torn or corrupt
tail is a verification failure, because an audit record that silently drops its
last event cannot prove what happened. Replay always reconstructs from disk and
never contacts a venue, broker or provider.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from .authority import AUTHORITY_FLAGS, authority_violations

SCHEMA = "icarus.decision-trace/1"
GENESIS = "0" * 64
KINDS = ("research", "feed", "risk", "intent", "execution", "decision")
_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


class DecisionTraceError(ValueError):
    """A trace event or chain violates the audit contract."""


def _lock_for(path: Path) -> threading.RLock:
    key = os.path.abspath(str(path))
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.RLock())


def _canonical(value: Mapping[str, Any]) -> bytes:
    return json.dumps(
        dict(value), sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def _text(value: Any, name: str, limit: int = 180) -> str:
    if type(value) is not str or not value.strip():
        raise DecisionTraceError(f"{name} must be a non-empty string")
    text = value.strip()
    if len(text) > limit:
        raise DecisionTraceError(f"{name} exceeds {limit} characters")
    return text


def _iso(value: Any, name: str) -> str:
    if type(value) is not str or not value.strip():
        raise DecisionTraceError(f"{name} must be an ISO-8601 string")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise DecisionTraceError(f"{name} must be ISO-8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise DecisionTraceError(f"{name} must include a timezone")
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _sha256_hex(value: Any, name: str) -> str:
    text = _text(value, name, 64).lower()
    if len(text) != 64 or any(character not in "0123456789abcdef" for character in text):
        raise DecisionTraceError(f"{name} must be a 64-character hexadecimal digest")
    return text


class DecisionTrace:
    """One strict hash chain stored at ``base_dir/audit/decision_trace.jsonl``."""

    def __init__(self, base_dir: str | Path, trace_id: str):
        self.base_dir = Path(base_dir)
        self.trace_id = _text(trace_id, "trace_id")
        self.path = self.base_dir / "audit" / "decision_trace.jsonl"
        self._lock = _lock_for(self.path)
        if self.path.exists():
            self.replay()

    def _payload(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(payload, Mapping):
            raise DecisionTraceError("payload must be an object")
        # Normalize through JSON before any authority inspection. A tuple or a
        # custom container can otherwise hide a nested `True` until replay,
        # after the append has already reported success.
        try:
            clean = json.loads(json.dumps(dict(payload), allow_nan=False))
        except (TypeError, ValueError) as exc:
            raise DecisionTraceError(f"payload must be finite JSON: {exc}") from exc
        for flag in AUTHORITY_FLAGS:
            if flag in clean and clean[flag] is not False:
                raise DecisionTraceError(f"{flag} must be false")
            clean[flag] = False
        violations = authority_violations(clean)
        if violations:
            raise DecisionTraceError("; ".join(violations))
        raw = _canonical(clean)
        clean["_payload_digest"] = hashlib.sha256(raw).hexdigest()
        return clean

    def append(self, kind: str, payload: Mapping[str, Any], *, at: str | None = None) -> dict[str, Any]:
        if kind not in KINDS:
            raise DecisionTraceError(f"kind must be one of {KINDS}")
        with self._lock:
            # Re-read under one shared path lock so two appenders cannot both
            # extend the same previous hash. A corrupt chain is never grown.
            existing = self._replay_unlocked()
            self._ensure_final_newline()
            last_hash = existing[-1]["record_hash"] if existing else GENESIS
            sequence = len(existing) + 1
            body = {
                "schema": SCHEMA,
                "trace_id": self.trace_id,
                "sequence": sequence,
                "kind": kind,
                "observed_at": _iso(at or _now(), "at"),
                "payload": self._payload(payload),
                "prev_hash": last_hash,
            }
            record = dict(body, record_hash=hashlib.sha256(_canonical(body)).hexdigest())
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
            return record

    def _ensure_final_newline(self) -> None:
        """Terminate a valid unterminated tail before appending after it."""
        if not self.path.exists() or self.path.stat().st_size == 0:
            return
        with self.path.open("rb") as handle:
            handle.seek(-1, os.SEEK_END)
            last = handle.read(1)
        if last == b"\n":
            return
        with self.path.open("ab") as handle:
            handle.write(b"\n")
            handle.flush()
            os.fsync(handle.fileno())

    def record_decision(
        self,
        *,
        research: Mapping[str, Any],
        risk: Mapping[str, Any],
        intent: Mapping[str, Any],
        execution: Mapping[str, Any],
        feed: Mapping[str, Any] | None = None,
        journal_hash: str | None = None,
        at: str | None = None,
    ) -> dict[str, Any]:
        """Record one decision with all required layers in a single event."""
        for name, value in (("research", research), ("risk", risk), ("intent", intent), ("execution", execution)):
            if not isinstance(value, Mapping):
                raise DecisionTraceError(f"{name} must be an object")
        if type(risk.get("allowed")) is not bool:
            raise DecisionTraceError("risk.allowed must be boolean")
        if type(execution.get("status")) is not str or not execution["status"].strip():
            raise DecisionTraceError("execution.status is required")
        payload: dict[str, Any] = {
            "research": dict(research),
            "risk": dict(risk),
            "intent": dict(intent),
            "execution": dict(execution),
        }
        if feed is not None:
            if not isinstance(feed, Mapping):
                raise DecisionTraceError("feed must be an object")
            payload["feed"] = dict(feed)
        if journal_hash is not None:
            payload["journal_hash"] = _sha256_hex(journal_hash, "journal_hash")
            payload["journal_linkage"] = "unverified_correlation"
        return self.append("decision", payload, at=at)

    def replay(self) -> list[dict[str, Any]]:
        with self._lock:
            return self._replay_unlocked()

    def _replay_unlocked(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        events: list[dict[str, Any]] = []
        previous = GENESIS
        for number, line in enumerate(self.path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                raise DecisionTraceError(f"blank record at line {number}")
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise DecisionTraceError(f"invalid JSON at line {number}: {exc}") from exc
            if not isinstance(record, dict):
                raise DecisionTraceError(f"record at line {number} is not an object")
            if record.get("schema") != SCHEMA:
                raise DecisionTraceError(f"wrong schema at line {number}")
            if record.get("trace_id") != self.trace_id:
                raise DecisionTraceError(f"trace identity mismatch at line {number}")
            if record.get("sequence") != number:
                raise DecisionTraceError(f"sequence mismatch at line {number}")
            if record.get("kind") not in KINDS:
                raise DecisionTraceError(f"unknown kind at line {number}")
            _iso(record.get("observed_at"), "observed_at")
            payload = record.get("payload")
            if not isinstance(payload, dict):
                raise DecisionTraceError(f"payload at line {number} is not an object")
            for flag in AUTHORITY_FLAGS:
                if payload.get(flag) is not False:
                    raise DecisionTraceError(f"{flag} must be false at line {number}")
            violations = authority_violations(payload)
            if violations:
                raise DecisionTraceError(f"authority violation at line {number}: {'; '.join(violations)}")
            digest = payload.get("_payload_digest")
            raw_payload = {key: value for key, value in payload.items() if key != "_payload_digest"}
            if digest != hashlib.sha256(_canonical(raw_payload)).hexdigest():
                raise DecisionTraceError(f"payload digest mismatch at line {number}")
            if record.get("prev_hash") != previous:
                raise DecisionTraceError(f"previous hash mismatch at line {number}")
            body = {key: value for key, value in record.items() if key != "record_hash"}
            if record.get("record_hash") != hashlib.sha256(_canonical(body)).hexdigest():
                raise DecisionTraceError(f"record hash mismatch at line {number}")
            previous = record["record_hash"]
            events.append(record)
        return events

    def verify(self) -> dict[str, Any]:
        try:
            events = self.replay()
            return {
                "schema": SCHEMA,
                "trace_id": self.trace_id,
                "ok": True,
                "errors": [],
                "event_count": len(events),
                "kinds": [event["kind"] for event in events],
                "execution_authorized": False,
                "production_decision_authorized": False,
            }
        except DecisionTraceError as exc:
            return {
                "schema": SCHEMA,
                "trace_id": self.trace_id,
                "ok": False,
                "errors": [str(exc)],
                "event_count": 0,
                "kinds": [],
                "execution_authorized": False,
                "production_decision_authorized": False,
            }

    def summary(self) -> dict[str, Any]:
        report = self.verify()
        if not report["ok"]:
            return report
        report["kinds"] = sorted(set(report["kinds"]))
        report["has_decision"] = "decision" in report["kinds"]
        return report
