"""ICARUS whole-system, research-only evolution fabric."""
from .adapters import proposal_from_apex, proposal_from_ascendancy, proposal_from_mcp_event
from .board import EvolutionBoard
from .contracts import (
    DECISION_ALLOWED_REASONS,
    DECISION_SCHEMA_VERSION,
    EVIDENCE_SCHEMA_VERSION,
    EVOLUTION_DECISIONS,
    EVOLUTION_EVIDENCE_KINDS,
    EVOLUTION_EXECUTION_IMPACTS,
    EVOLUTION_LANES,
    EVOLUTION_REASONS,
    EVOLUTION_STAGES,
    SCHEMA_VERSION,
    SNAPSHOT_SCHEMA_VERSION,
    EvolutionDecision,
    EvolutionEvidence,
    EvolutionPolicy,
    EvolutionProposal,
    EvolutionSnapshot,
)
from .ledger import EvolutionLedger

__all__ = [
    "SCHEMA_VERSION",
    "EVIDENCE_SCHEMA_VERSION",
    "DECISION_SCHEMA_VERSION",
    "SNAPSHOT_SCHEMA_VERSION",
    "EVOLUTION_LANES",
    "EVOLUTION_STAGES",
    "EVOLUTION_EXECUTION_IMPACTS",
    "EVOLUTION_EVIDENCE_KINDS",
    "EVOLUTION_DECISIONS",
    "EVOLUTION_REASONS",
    "DECISION_ALLOWED_REASONS",
    "EvolutionEvidence",
    "EvolutionProposal",
    "EvolutionDecision",
    "EvolutionPolicy",
    "EvolutionSnapshot",
    "EvolutionLedger",
    "EvolutionBoard",
    "proposal_from_apex",
    "proposal_from_ascendancy",
    "proposal_from_mcp_event",
]
