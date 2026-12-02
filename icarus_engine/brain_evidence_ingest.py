"""Bounded ingestion path for provenance-bearing Brain evidence.

``brain_evidence`` defined a strict contract but nothing outside its tests ever
called it.  This module is that caller: it turns an operator-supplied payload into
typed evidence, validates it causally and fail-closed, and records the outcome as
an idempotent ``evidence`` event in the Brain journal, including a canonical hash
and the full normalized evidence so the validated payload is reconstructable.

Two properties are deliberate:

* Invalid evidence is still recorded, with status ``blocked`` and the exact
  blockers.  Dropping it would erase the audit trail of a failed attempt.
* A recorded event is **research/shadow evidence only**.  The Brain journal forces
  ``production_decision_authorized=false`` and this module never arms execution,
  regardless of what the payload asserts.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Mapping

from .brain import record_brain_event
from .brain_evidence import (
    BrainEvidence,
    EvidenceSource,
    RegimeSnapshot,
    validate_brain_evidence,
)

__all__ = ["ingest_decision_evidence"]

INGEST_SCHEMA = "icarus-brain-evidence-ingest-v1"
_REQUIRED_PAYLOAD = ("asset", "feature_revision", "evidence_sha256", "decision_time", "sources", "regime")


def _text(payload: Mapping[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"payload.{key} must be a non-empty string")
    return value.strip()


def _instant(value: Any, name: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be an ISO-8601 string")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{name} must be ISO-8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{name} must include a timezone")
    return parsed.astimezone(timezone.utc)


def _evidence_document(evidence: BrainEvidence, decision_time: datetime) -> dict:
    """Canonical, self-contained record of exactly what was validated."""
    return {
        "asset": evidence.asset,
        "feature_revision": evidence.feature_revision,
        "evidence_sha256": evidence.evidence_sha256,
        "decision_time": decision_time.isoformat(),
        "sources": [
            {
                "source_id": source.source_id,
                "provider": source.provider,
                "event_time": source.event_time.isoformat(),
                "retrieved_at": source.retrieved_at.isoformat(),
                "source_sha256": source.source_sha256,
                "transformation_revision": source.transformation_revision,
                "required": source.required,
                "status": source.status,
                "max_age_seconds": source.max_age_seconds,
            }
            for source in evidence.sources
        ],
        "regime": {
            "label": evidence.regime.label,
            "confidence": evidence.regime.confidence,
            "observed_at": evidence.regime.observed_at.isoformat(),
            "model_revision": evidence.regime.model_revision,
            "inputs_sha256": evidence.regime.inputs_sha256,
            "drift_state": evidence.regime.drift_state,
            "ood_state": evidence.regime.ood_state,
        },
        "unresolved_validation_gates": list(evidence.unresolved_validation_gates),
    }


def _source(raw: Any, index: int) -> EvidenceSource:
    if not isinstance(raw, Mapping):
        raise ValueError(f"payload.sources[{index}] must be an object")
    required = raw.get("required", True)
    if type(required) is not bool:
        raise ValueError(f"payload.sources[{index}].required must be a boolean")
    status = raw.get("status", "verified")
    if not isinstance(status, str):
        raise ValueError(f"payload.sources[{index}].status must be a string")
    max_age = raw.get("max_age_seconds")
    if max_age is not None:
        if isinstance(max_age, bool) or not isinstance(max_age, (int, float)):
            raise ValueError(f"payload.sources[{index}].max_age_seconds must be numeric")
    return EvidenceSource(
        source_id=_text(raw, "source_id"),
        provider=_text(raw, "provider"),
        event_time=_instant(raw.get("event_time"), f"payload.sources[{index}].event_time"),
        retrieved_at=_instant(raw.get("retrieved_at"), f"payload.sources[{index}].retrieved_at"),
        source_sha256=_text(raw, "source_sha256"),
        transformation_revision=_text(raw, "transformation_revision"),
        required=required,
        status=status,
        max_age_seconds=max_age,
    )


def _regime(raw: Any) -> RegimeSnapshot:
    if not isinstance(raw, Mapping):
        raise ValueError("payload.regime must be an object")
    confidence = raw.get("confidence")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
        raise ValueError("payload.regime.confidence must be numeric")
    return RegimeSnapshot(
        label=_text(raw, "label"),
        confidence=float(confidence),
        observed_at=_instant(raw.get("observed_at"), "payload.regime.observed_at"),
        model_revision=_text(raw, "model_revision"),
        inputs_sha256=_text(raw, "inputs_sha256"),
        drift_state=str(raw.get("drift_state", "unknown")),
        ood_state=str(raw.get("ood_state", "unknown")),
    )


def ingest_decision_evidence(
    base_dir,
    payload: Mapping[str, Any],
    *,
    now: datetime | None = None,
) -> dict:
    """Validate one evidence payload and append an idempotent evidence event.

    Returns ``ok`` only when the contract validates.  A blocked payload still
    produces a journal event, so the attempt and its reasons remain auditable.

    ``now`` defaults to the ingestion clock.  A decision timestamp in the future is
    recorded as ``blocked`` rather than accepted: skipping the clock comparison
    because a caller omitted ``now`` would be a fail-open in the one path that
    produces these events.
    """
    if not isinstance(payload, Mapping):
        raise ValueError("payload must be an object")
    missing = [key for key in _REQUIRED_PAYLOAD if key not in payload]
    if missing:
        raise ValueError(f"payload is missing required keys: {', '.join(missing)}")

    sources = payload.get("sources")
    if not isinstance(sources, list) or not sources:
        raise ValueError("payload.sources must be a non-empty list")
    if len(sources) > 32:
        raise ValueError("payload.sources must contain at most 32 items")
    gates = payload.get("unresolved_validation_gates", [])
    if not isinstance(gates, list) or any(not isinstance(gate, str) for gate in gates):
        raise ValueError("payload.unresolved_validation_gates must be a list of strings")
    decision_authorized = payload.get("decision_authorized") is True
    if "decision_authorized" in payload and type(payload["decision_authorized"]) is not bool:
        raise ValueError("payload.decision_authorized must be a boolean")

    evidence = BrainEvidence(
        asset=_text(payload, "asset"),
        feature_revision=_text(payload, "feature_revision"),
        evidence_sha256=_text(payload, "evidence_sha256"),
        sources=tuple(_source(raw, i) for i, raw in enumerate(sources)),
        regime=_regime(payload["regime"]),
        unresolved_validation_gates=tuple(gates),
        decision_authorized=decision_authorized,
        execution_authorized=False,
    )
    decision_time = _instant(payload["decision_time"], "payload.decision_time")
    current = now or datetime.now(timezone.utc)
    if not isinstance(current, datetime) or current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("now must be a timezone-aware datetime")
    current = current.astimezone(timezone.utc)
    future = decision_time > current
    # validate() raises when now precedes decision_time, which would erase the audit
    # trail of a future-dated payload.  Skip its clock comparison and add the blocker
    # ourselves so the attempt is still recorded as blocked.
    validation = validate_brain_evidence(
        evidence, decision_time=decision_time, now=None if future else current
    )
    blockers = list(validation.blockers)
    if future:
        blockers.insert(0, "decision_time is in the future at ingestion")
    valid = validation.valid and not future

    if valid:
        summary = (
            f"{evidence.asset}: provenance-valid decision-support evidence for "
            f"{decision_time.isoformat()}; advisory only"
        )
    else:
        summary = (
            f"{evidence.asset}: evidence blocked at {decision_time.isoformat()} "
            f"({len(blockers)} blocker(s)); advisory only"
        )
    document = _evidence_document(evidence, decision_time)
    computed_evidence_sha256 = hashlib.sha256(
        json.dumps(document, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    ).hexdigest()
    recorded = record_brain_event(
        base_dir,
        {
            "kind": "evidence",
            "subject": f"{evidence.asset} evidence @ {decision_time.isoformat()}",
            "summary": summary,
            "status": "verified" if valid else "blocked",
            "evidence": [f"{s.provider}:{s.source_id}" for s in evidence.sources],
            "details": {
                "schema_version": INGEST_SCHEMA,
                "asset": evidence.asset,
                "feature_revision": evidence.feature_revision,
                "evidence_sha256": evidence.evidence_sha256,
                "computed_evidence_sha256": computed_evidence_sha256,
                "evidence": document,
                "decision_time": decision_time.isoformat(),
                "evidence_valid": valid,
                "blockers": blockers,
                "source_count": len(evidence.sources),
                "advisory_only": True,
                "execution_authorized": False,
                "production_decision_authorized": False,
            },
        },
    )
    event = recorded["event"]
    return {
        "ok": valid,
        "blockers": blockers,
        "event_id": event["id"],
        "event_status": event["status"],
        "computed_evidence_sha256": computed_evidence_sha256,
        "idempotent": recorded["idempotent"],
        "advisory_only": True,
        "execution_authorized": False,
        "production_decision_authorized": False,
    }
