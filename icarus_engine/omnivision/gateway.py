"""Local, provider-free governed evidence gateway for OMNIVISION.

Admission is the commit marker. Raw evidence may reach the isolated advisory
ledger first, but only a complete admission record plus capability/evidence
provenance can expose a governed observation. ``execution_authorized`` is never
returned as true.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Final

from icarus_engine.advisory import AdvisoryLedger

from .admissibility import AdmissionRequest, evaluate_admission
from .capabilities import SourceCapability
from .contracts import WorldEvent, observation_from_event
from .control_store import ControlPlaneStore
from .provenance import ProvenanceEdge, ProvenanceNode

FACTUAL_PURPOSE: Final = "factual_world_state"
FACTUAL_ROLES: Final = ("primary_observation", "derived_market_data")
_TRANSFORM_ID = "omnivision-evidence-gateway-v1"


class EvidenceGatewayError(ValueError):
    """A governed admission gate is closed or its journal is inconsistent."""


def _time(value, name: str) -> int:
    if type(value) is int and value >= 0:
        return value
    if type(value) is float:
        try:
            finite = math.isfinite(value)
        except OverflowError:
            finite = False
        if finite and value >= 0 and value.is_integer():
            return int(value)
    raise EvidenceGatewayError(f"{name} must be whole non-negative epoch seconds")


def _text(value, name: str) -> str:
    if type(value) is not str or not value.strip() or len(value) > 4096:
        raise EvidenceGatewayError(f"invalid {name}")
    return value


def _as_of(value) -> int:
    if type(value) is not str:
        raise EvidenceGatewayError("as_of must be timezone-aware ISO 8601")
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise EvidenceGatewayError("as_of must be timezone-aware ISO 8601") from None
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise EvidenceGatewayError("as_of must be timezone-aware ISO 8601")
    timestamp = stamp.timestamp()
    if not math.isfinite(timestamp) or timestamp < 0 or not timestamp.is_integer():
        raise EvidenceGatewayError("as_of must use whole non-negative epoch seconds")
    return int(timestamp)


def _factual_roles(purpose: str) -> tuple[str, ...]:
    _text(purpose, "purpose")
    if purpose != FACTUAL_PURPOSE:
        raise EvidenceGatewayError("purpose is not an allowed governed use")
    return FACTUAL_ROLES


class EvidenceGateway:
    """Admit world events through current capabilities and durable provenance."""

    def __init__(self, ledger: AdvisoryLedger, control: ControlPlaneStore):
        if not isinstance(ledger, AdvisoryLedger):
            raise TypeError("ledger must be AdvisoryLedger")
        if not isinstance(control, ControlPlaneStore):
            raise TypeError("control must be ControlPlaneStore")
        self.ledger = ledger
        self.control = control

    def admit_world_event(
        self,
        capability: SourceCapability,
        event: WorldEvent,
        *,
        purpose: str,
        now: int | float | None = None,
        run_id: str,
    ) -> dict:
        if not isinstance(capability, SourceCapability):
            raise TypeError("capability must be SourceCapability")
        if not isinstance(event, WorldEvent):
            raise TypeError("event must be WorldEvent")
        _text(run_id, "run_id")
        roles = _factual_roles(purpose)
        decision_at = _time(
            int(datetime.now(timezone.utc).timestamp()) if now is None else now,
            "now",
        )

        if event.source != capability.source_id:
            raise EvidenceGatewayError("event source does not match the capability")
        if event.observed_at and datetime.fromisoformat(
            event.observed_at.replace("Z", "+00:00")
        ).timestamp() > decision_at:
            raise EvidenceGatewayError("event observation time is in the future")
        if event.published_at is not None and datetime.fromisoformat(
            event.published_at.replace("Z", "+00:00")
        ).timestamp() > decision_at:
            raise EvidenceGatewayError("event publication time is in the future")

        current = self.control.capability_as_of(capability.source_id, decision_at)
        if current is None:
            versions = self.control.capability_versions(capability.source_id)
            if not versions:
                raise EvidenceGatewayError("capability is not registered")
            raise EvidenceGatewayError(
                "capability admission rejected: capability_not_yet_valid"
            )
        if current.capability_id != capability.capability_id:
            raise EvidenceGatewayError(
                "capability version is not current at the admission decision time"
            )
        if capability.review_after is not None and decision_at > capability.review_after:
            raise EvidenceGatewayError("capability review is overdue")
        entitled = capability.entitlement_state == "active" or (
            capability.entitlement_state == "not_required"
            and capability.access_class == "public"
        )
        if not entitled:
            raise EvidenceGatewayError(
                "capability admission rejected: entitlement_not_active"
            )
        if capability.rate_limit_state not in ("within_limit", "normal"):
            raise EvidenceGatewayError(
                "capability admission rejected: rate_limit_not_usable"
            )

        decision = evaluate_admission(
            capability,
            AdmissionRequest(
                domain=event.domain,
                required_roles=roles,
                entity=event.entity,
                intended_use="research_evidence",
            ),
            decision_at=decision_at,
        )
        if not decision.admitted:
            raise EvidenceGatewayError(
                f"capability admission rejected: {decision.reason_code}"
            )

        raw_event = self.ledger.ingest_event(
            event.to_advisory_event(), now=decision_at
        )
        event_id = raw_event["event_id"]

        capability_node = ProvenanceNode.build(
            kind="source_capability",
            external_id=capability.capability_id,
            as_of=decision_at,
            content_hash=capability.capability_id,
            metadata=(
                ("source_id", capability.source_id),
                ("version", str(capability.version)),
                ("role", capability.epistemic_role),
            ),
        )
        raw_node = ProvenanceNode.build(
            kind="raw_evidence",
            external_id=event_id,
            as_of=decision_at,
            content_hash=event_id,
            metadata=(
                ("source_id", event.source),
                ("domain", event.domain),
                ("entity", event.entity),
            ),
        )
        produced_by = ProvenanceEdge.build(
            kind="produced_by",
            source_node_id=capability_node.node_id,
            target_node_id=raw_node.node_id,
            run_id=run_id,
            created_at=decision_at,
            transform_id=_TRANSFORM_ID,
            evidence_hashes=(event_id,),
        )

        self.control.put_node(capability_node)
        self.control.put_node(raw_node)
        self.control.put_edge(produced_by)
        admission_id = self.control.put_admission(
            event_id=event_id,
            capability_version_id=capability.capability_id,
            raw_node_id=raw_node.node_id,
            run_id=run_id,
            admitted_at=decision_at,
            purpose=purpose,
        )
        return {
            "admission_id": admission_id,
            "event_id": event_id,
            "capability_version_id": capability.capability_id,
            "capability_node_id": capability_node.node_id,
            "raw_node_id": raw_node.node_id,
            "admitted_at": decision_at,
            "purpose": purpose,
            "run_id": run_id,
            "execution_authorized": False,
            "production_decision_authorized": False,
        }

    def governed_observations(self, asset: str, as_of: str) -> tuple:
        if type(asset) is not str or not asset:
            raise EvidenceGatewayError("asset must be a non-empty registry symbol")
        cutoff = _as_of(as_of)
        try:
            events = self.ledger.events_as_of(asset, as_of)
        except ValueError as error:
            raise EvidenceGatewayError(str(error)) from None

        observations = []
        for event in events:
            if event.get("event_type") != "world_state":
                continue
            event_id = event.get("event_id")
            if type(event_id) is not str:
                raise EvidenceGatewayError("ledger event is missing its evidence id")
            admission = self.control.admission_for_event(event_id, as_of=cutoff)
            if admission is None:
                continue
            if admission["purpose"] != FACTUAL_PURPOSE:
                continue
            capability = self.control.capability_by_id(
                event["source"], admission["capability_version_id"]
            )
            if capability is None:
                raise EvidenceGatewayError(
                    "admission references a missing capability version"
                )
            if not (
                capability.valid_from <= admission["admitted_at"]
                and (
                    capability.valid_until is None
                    or admission["admitted_at"] < capability.valid_until
                )
            ):
                raise EvidenceGatewayError(
                    "admission capability was not valid at the admission time"
                )
            raw_node = self.control.node(admission["raw_node_id"])
            if (raw_node is None or raw_node.kind != "raw_evidence"
                    or raw_node.external_id != event_id
                    or raw_node.as_of > cutoff):
                raise EvidenceGatewayError(
                    "admission provenance does not bind the ledger event"
                )
            produced_by = self.control.provenance_binding(
                admission["capability_version_id"], raw_node.node_id,
                run_id=admission["run_id"], event_id=event_id,
            )
            if produced_by is None or produced_by.created_at > cutoff:
                raise EvidenceGatewayError(
                    "admission provenance path is incomplete or from the future"
                )
            if (produced_by.run_id != admission["run_id"]
                    or event_id not in produced_by.evidence_hashes):
                raise EvidenceGatewayError(
                    "admission provenance edge does not bind the admission"
                )
            if self.control.invalidated(raw_node.node_id, as_of=cutoff):
                continue
            for variable in sorted(event["values"]):
                try:
                    observations.append(observation_from_event(event, variable))
                except ValueError as error:
                    raise EvidenceGatewayError(str(error)) from None
        observations.sort(
            key=lambda row: (
                row.available_at, row.entity, row.variable, row.source, row.id,
            )
        )
        return tuple(observations)
