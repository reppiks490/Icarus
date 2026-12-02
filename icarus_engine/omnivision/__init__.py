"""OMNIVISION research-only primitives."""

from ..multiple_testing import family_summary, holm_adjusted, holm_decisions

from .admissibility import AdmissionDecision, AdmissionRequest, evaluate_admission
from .capabilities import SourceCapability, SourceCapabilityRegistry
from .contracts import WorldEvent, observation_from_event
from .provenance import ProvenanceDAG, ProvenanceEdge, ProvenanceNode
from .trials import TrialLedger, TrialRecord

__all__ = [
    "AdmissionDecision", "AdmissionRequest", "evaluate_admission",
    "SourceCapability", "SourceCapabilityRegistry",
    "WorldEvent", "observation_from_event",
    "ProvenanceDAG", "ProvenanceEdge", "ProvenanceNode",
    "TrialLedger", "TrialRecord",
    "family_summary", "holm_adjusted", "holm_decisions",
]
