"""OMNIVISION research-only primitives."""

from .admissibility import AdmissionDecision, AdmissionRequest, evaluate_admission
from .capabilities import SourceCapability, SourceCapabilityRegistry
from .contracts import WorldEvent, observation_from_event
from .control_store import ControlPlaneError, ControlPlaneStore
from .gateway import EvidenceGateway, EvidenceGatewayError
from .provenance import ProvenanceDAG, ProvenanceEdge, ProvenanceNode
from .trials import TrialLedger, TrialRecord

__all__ = [
    "AdmissionDecision", "AdmissionRequest", "evaluate_admission",
    "SourceCapability", "SourceCapabilityRegistry",
    "WorldEvent", "observation_from_event",
    "ControlPlaneError", "ControlPlaneStore",
    "EvidenceGateway", "EvidenceGatewayError",
    "ProvenanceDAG", "ProvenanceEdge", "ProvenanceNode",
    "TrialLedger", "TrialRecord",
]
