"""Strict, research-only contracts for ICARUS whole-system evolution.

The fabric records proposals and decisions; it never deploys, promotes, arms a
broker, mutates a runtime, or grants execution authority.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import math
from typing import Any, Mapping

SCHEMA_VERSION = "icarus-evolution-proposal-v1"
EVIDENCE_SCHEMA_VERSION = "icarus-evolution-evidence-v1"
DECISION_SCHEMA_VERSION = "icarus-evolution-decision-v1"
SNAPSHOT_SCHEMA_VERSION = "icarus-evolution-snapshot-v1"

EVOLUTION_LANES = (
    "epistemic",
    "data",
    "research",
    "runtime",
    "interface",
    "coordination",
    "execution_boundary",
)

EVOLUTION_STAGES = ("OBSERVE", "HYPOTHESIS", "SANDBOX", "QUALIFY", "INTEGRATE", "RETIRE")

EVOLUTION_EXECUTION_IMPACTS = ("none", "paper", "live")

EVOLUTION_EVIDENCE_KINDS = (
    "receipt",
    "test",
    "audit",
    "replay",
    "calibration",
    "provider",
    "coordination",
    "design",
    "measurement",
)

EVOLUTION_DECISIONS = (
    "READY_FOR_SANDBOX",
    "QUALIFIED_FOR_REVIEW",
    "DEFERRED",
    "HOLD",
    "REJECTED",
    "RETIRED",
)

# Ordered by priority for deterministic primary-reason selection.
EVOLUTION_REASONS = (
    "live_execution_request",
    "authority_escalation",
    "cross_revision_evidence",
    "insufficient_stage_evidence",
    "irreversible_change",
    "complexity_dominated",
    "dependency_cycle",
    "dependency_missing",
    "dependency_not_qualified",
    "supersedes_active",
    "supersedes_missing",
    "paper_stage_requires_review",
    "observe_only",
    "review_required",
    "retired",
    "ready",
)

DECISION_ALLOWED_REASONS = {
    "READY_FOR_SANDBOX": frozenset({"ready"}),
    "QUALIFIED_FOR_REVIEW": frozenset({"ready", "review_required"}),
    "DEFERRED": frozenset({"observe_only"}),
    "HOLD": frozenset({
        "cross_revision_evidence",
        "insufficient_stage_evidence",
        "dependency_cycle",
        "dependency_missing",
        "dependency_not_qualified",
        "supersedes_active",
        "supersedes_missing",
        "paper_stage_requires_review",
    }),
    "REJECTED": frozenset({
        "live_execution_request",
        "authority_escalation",
        "irreversible_change",
        "complexity_dominated",
    }),
    "RETIRED": frozenset({"retired"}),
}

_MAX_TEXT = 4096


def _canon(value: Any) -> str:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as ex:
        raise ValueError("value must be finite canonical JSON") from ex


def _digest(value: Any) -> str:
    return hashlib.sha256(_canon(value).encode("utf-8")).hexdigest()


def _text(value: Any, name: str, *, limit: int = _MAX_TEXT) -> str:
    if type(value) is not str or not value.strip() or len(value) > limit:
        raise ValueError(f"{name} must be a non-empty string <= {limit} characters")
    return value


def _time(value: Any, name: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


def _finite_nonneg(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be finite numeric")
    out = float(value)
    if not math.isfinite(out) or out < 0.0:
        raise ValueError(f"{name} must be finite and non-negative")
    return out


def _sha1(value: Any, name: str) -> str:
    out = _text(value, name, limit=40).lower()
    if len(out) != 40 or any(ch not in "0123456789abcdef" for ch in out):
        raise ValueError(f"{name} must be an exact 40-character hexadecimal revision")
    return out


def _sha256(value: Any, name: str) -> str:
    out = _text(value, name, limit=64).lower()
    if len(out) != 64 or any(ch not in "0123456789abcdef" for ch in out):
        raise ValueError(f"{name} must be an exact 64-character SHA-256")
    return out


def _authority_flags() -> dict[str, bool]:
    return {
        "execution_authorized": False,
        "production_decision_authorized": False,
    }


@dataclass(frozen=True)
class EvolutionEvidence:
    """One revision-bound evidence record attached to a proposal."""

    evidence_id: str
    kind: str
    source_revision: str
    sha256: str
    observed_at: int
    summary: str
    execution_authorized: bool = False
    production_decision_authorized: bool = False

    def __post_init__(self) -> None:
        _text(self.evidence_id, "evidence_id", limit=256)
        if self.kind not in EVOLUTION_EVIDENCE_KINDS:
            raise ValueError("unsupported evolution evidence kind")
        _sha1(self.source_revision, "source_revision")
        _sha256(self.sha256, "sha256")
        _time(self.observed_at, "observed_at")
        _text(self.summary, "summary", limit=2048)
        if self.execution_authorized is not False:
            raise ValueError("evolution evidence cannot authorize execution")
        if self.production_decision_authorized is not False:
            raise ValueError("evolution evidence cannot authorize production decisions")

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema_version": EVIDENCE_SCHEMA_VERSION,
            "evidence_id": self.evidence_id,
            "kind": self.kind,
            "source_revision": self.source_revision,
            "sha256": self.sha256,
            "observed_at": self.observed_at,
            "summary": self.summary,
            **_authority_flags(),
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "EvolutionEvidence":
        if not isinstance(value, Mapping):
            raise ValueError("evidence must be an object")
        if value.get("schema_version") != EVIDENCE_SCHEMA_VERSION:
            raise ValueError("unsupported evidence schema version")
        for name in ("execution_authorized", "production_decision_authorized"):
            if name not in value:
                raise ValueError(f"evidence.{name} is required")
        return cls(
            evidence_id=value.get("evidence_id"),
            kind=value.get("kind"),
            source_revision=value.get("source_revision"),
            sha256=value.get("sha256"),
            observed_at=value.get("observed_at"),
            summary=value.get("summary"),
            execution_authorized=value["execution_authorized"],
            production_decision_authorized=value["production_decision_authorized"],
        )


@dataclass(frozen=True)
class EvolutionProposal:
    """A bounded, reversible proposal for one ICARUS lane.

    The proposal identity is derived from its content. A caller cannot choose a
    proposal id and cannot attach execution or production authority.
    """

    lane: str
    stage: str
    title: str
    claim: str
    source_revision: str
    execution_impact: str
    requested_authority: str
    reversible: bool
    rollback_plan: str
    information_gain: float
    reliability_gain: float
    compute_cost: float
    dependency_cost: float
    failure_surface_cost: float
    evidence: tuple[EvolutionEvidence, ...]
    created_at: int
    depends_on: tuple[str, ...] = ()
    supersedes: str | None = None
    execution_authorized: bool = False
    production_decision_authorized: bool = False
    proposal_id: str = field(init=False, default="")

    def __post_init__(self) -> None:
        if self.lane not in EVOLUTION_LANES:
            raise ValueError("unsupported evolution lane")
        if self.stage not in EVOLUTION_STAGES:
            raise ValueError("unsupported evolution stage")
        if self.execution_impact not in EVOLUTION_EXECUTION_IMPACTS:
            raise ValueError("unsupported execution impact")
        _text(self.title, "title", limit=512)
        _text(self.claim, "claim", limit=_MAX_TEXT)
        _sha1(self.source_revision, "source_revision")
        _text(self.requested_authority, "requested_authority", limit=64)
        if type(self.reversible) is not bool:
            raise ValueError("reversible must be Boolean")
        _text(self.rollback_plan, "rollback_plan", limit=2048)
        _finite_nonneg(self.information_gain, "information_gain")
        _finite_nonneg(self.reliability_gain, "reliability_gain")
        _finite_nonneg(self.compute_cost, "compute_cost")
        _finite_nonneg(self.dependency_cost, "dependency_cost")
        _finite_nonneg(self.failure_surface_cost, "failure_surface_cost")
        if self._total_cost <= 0.0:
            raise ValueError("at least one cost must be positive")
        if type(self.evidence) is not tuple or not self.evidence:
            raise ValueError("evidence must be a non-empty tuple")
        if any(not isinstance(item, EvolutionEvidence) for item in self.evidence):
            raise ValueError("evidence entries must be EvolutionEvidence")
        evidence_ids = [item.evidence_id for item in self.evidence]
        if len(set(evidence_ids)) != len(evidence_ids):
            raise ValueError("evidence ids must be unique")
        if type(self.depends_on) is not tuple:
            raise ValueError("depends_on must be a tuple")
        for item in self.depends_on:
            _sha256(item, "depends_on entry")
        if len(set(self.depends_on)) != len(self.depends_on):
            raise ValueError("depends_on entries must be unique")
        if self.supersedes is not None:
            _sha256(self.supersedes, "supersedes")
            if self.supersedes in self.depends_on:
                raise ValueError("supersedes cannot also be a dependency")
        _time(self.created_at, "created_at")
        if self.execution_authorized is not False:
            raise ValueError("evolution proposal cannot authorize execution")
        if self.production_decision_authorized is not False:
            raise ValueError("evolution proposal cannot authorize production decisions")
        identity = self._identity()
        proposal_id = _digest(identity)
        if proposal_id in self.depends_on:
            raise ValueError("proposal cannot depend on itself")
        object.__setattr__(self, "proposal_id", proposal_id)

    @property
    def _total_cost(self) -> float:
        return float(self.compute_cost + self.dependency_cost + self.failure_surface_cost)

    @property
    def complexity_adjusted_value(self) -> float:
        return (float(self.information_gain) * float(self.reliability_gain)) / self._total_cost

    @property
    def priority(self) -> float:
        return self.complexity_adjusted_value

    def _identity(self) -> dict[str, Any]:
        return {
            "lane": self.lane,
            "stage": self.stage,
            "title": self.title,
            "claim": self.claim,
            "source_revision": self.source_revision,
            "execution_impact": self.execution_impact,
            "requested_authority": self.requested_authority,
            "reversible": self.reversible,
            "rollback_plan": self.rollback_plan,
            "information_gain": float(self.information_gain),
            "reliability_gain": float(self.reliability_gain),
            "compute_cost": float(self.compute_cost),
            "dependency_cost": float(self.dependency_cost),
            "failure_surface_cost": float(self.failure_surface_cost),
            "evidence": [item.as_dict() for item in self.evidence],
            "created_at": self.created_at,
            "depends_on": list(self.depends_on),
            "supersedes": self.supersedes,
            **_authority_flags(),
        }

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "proposal_id": self.proposal_id,
            **self._identity(),
        }

    def to_json(self) -> str:
        return _canon(self.as_dict())

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "EvolutionProposal":
        if not isinstance(value, Mapping):
            raise ValueError("proposal must be an object")
        if value.get("schema_version") != SCHEMA_VERSION:
            raise ValueError("unsupported proposal schema version")
        for name in ("execution_authorized", "production_decision_authorized"):
            if name not in value:
                raise ValueError(f"proposal.{name} is required")
        raw_evidence = value.get("evidence")
        if not isinstance(raw_evidence, (list, tuple)):
            raise ValueError("proposal evidence must be a list")
        proposal = cls(
            lane=value.get("lane"),
            stage=value.get("stage"),
            title=value.get("title"),
            claim=value.get("claim"),
            source_revision=value.get("source_revision"),
            execution_impact=value.get("execution_impact"),
            requested_authority=value.get("requested_authority"),
            reversible=value.get("reversible"),
            rollback_plan=value.get("rollback_plan"),
            information_gain=value.get("information_gain"),
            reliability_gain=value.get("reliability_gain"),
            compute_cost=value.get("compute_cost"),
            dependency_cost=value.get("dependency_cost"),
            failure_surface_cost=value.get("failure_surface_cost"),
            evidence=tuple(EvolutionEvidence.from_dict(item) for item in raw_evidence),
            created_at=value.get("created_at"),
            depends_on=tuple(value.get("depends_on") or ()),
            supersedes=value.get("supersedes"),
            execution_authorized=value["execution_authorized"],
            production_decision_authorized=value["production_decision_authorized"],
        )
        supplied = value.get("proposal_id")
        if supplied is not None and supplied != proposal.proposal_id:
            raise ValueError("proposal_id does not match the canonical proposal content")
        return proposal


@dataclass(frozen=True)
class EvolutionDecision:
    """A deterministic decision over one proposal. It never grants authority."""

    proposal_id: str
    decision: str
    reasons: tuple[str, ...]
    policy_id: str
    policy_version: int
    evaluated_at: int
    execution_authorized: bool = False
    production_decision_authorized: bool = False
    decision_id: str = field(init=False, default="")

    def __post_init__(self) -> None:
        _sha256(self.proposal_id, "proposal_id")
        if self.decision not in EVOLUTION_DECISIONS:
            raise ValueError("unsupported evolution decision")
        if type(self.reasons) is not tuple or not self.reasons:
            raise ValueError("reasons must be a non-empty tuple")
        if len(set(self.reasons)) != len(self.reasons):
            raise ValueError("reasons must be unique")
        for reason in self.reasons:
            if reason not in EVOLUTION_REASONS:
                raise ValueError("unsupported evolution reason")
        allowed = DECISION_ALLOWED_REASONS[self.decision]
        if not set(self.reasons).issubset(allowed):
            raise ValueError("decision and reasons are inconsistent")
        _text(self.policy_id, "policy_id", limit=128)
        if type(self.policy_version) is not int or self.policy_version <= 0:
            raise ValueError("policy_version must be a positive integer")
        _time(self.evaluated_at, "evaluated_at")
        if self.execution_authorized is not False:
            raise ValueError("evolution decision cannot authorize execution")
        if self.production_decision_authorized is not False:
            raise ValueError("evolution decision cannot authorize production decisions")
        object.__setattr__(
            self,
            "decision_id",
            _digest(
                {
                    "proposal_id": self.proposal_id,
                    "decision": self.decision,
                    "reasons": list(self.reasons),
                    "policy_id": self.policy_id,
                    "policy_version": self.policy_version,
                    "evaluated_at": self.evaluated_at,
                    **_authority_flags(),
                }
            ),
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema_version": DECISION_SCHEMA_VERSION,
            "decision_id": self.decision_id,
            "proposal_id": self.proposal_id,
            "decision": self.decision,
            "reasons": list(self.reasons),
            "policy_id": self.policy_id,
            "policy_version": self.policy_version,
            "evaluated_at": self.evaluated_at,
            **_authority_flags(),
        }

    def to_json(self) -> str:
        return _canon(self.as_dict())

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "EvolutionDecision":
        if not isinstance(value, Mapping):
            raise ValueError("decision must be an object")
        if value.get("schema_version") != DECISION_SCHEMA_VERSION:
            raise ValueError("unsupported decision schema version")
        for name in ("execution_authorized", "production_decision_authorized"):
            if name not in value:
                raise ValueError(f"decision.{name} is required")
        decision = cls(
            proposal_id=value.get("proposal_id"),
            decision=value.get("decision"),
            reasons=tuple(value.get("reasons") or ()),
            policy_id=value.get("policy_id"),
            policy_version=value.get("policy_version"),
            evaluated_at=value.get("evaluated_at"),
            execution_authorized=value["execution_authorized"],
            production_decision_authorized=value["production_decision_authorized"],
        )
        supplied = value.get("decision_id")
        if supplied is not None and supplied != decision.decision_id:
            raise ValueError("decision_id does not match the canonical decision content")
        return decision


@dataclass(frozen=True)
class EvolutionPolicy:
    """Closed policy for the whole-system evolution board."""

    policy_id: str = "whole_system_evolution_v1"
    version: int = 1
    minimum_complexity_value: float = 0.01

    def __post_init__(self) -> None:
        _text(self.policy_id, "policy_id", limit=128)
        if type(self.version) is not int or self.version <= 0:
            raise ValueError("version must be a positive integer")
        _finite_nonneg(self.minimum_complexity_value, "minimum_complexity_value")
        if self.minimum_complexity_value > 1_000_000.0:
            raise ValueError("minimum_complexity_value is outside the supported range")

    def as_dict(self) -> dict[str, Any]:
        return {
            "policy_id": self.policy_id,
            "version": self.version,
            "minimum_complexity_value": float(self.minimum_complexity_value),
            **_authority_flags(),
        }


@dataclass(frozen=True)
class EvolutionSnapshot:
    """A read-only cross-lane view of the evolution frontier."""

    generated_at: int
    policy_id: str
    policy_version: int
    total: int
    by_lane: tuple[tuple[str, int], ...]
    by_decision: tuple[tuple[str, int], ...]
    frontier: tuple[str, ...]
    blockers: tuple[str, ...]
    missing_lanes: tuple[str, ...]
    known_ids: tuple[str, ...]
    execution_authorized: bool = False
    production_decision_authorized: bool = False
    snapshot_id: str = field(init=False, default="")

    def __post_init__(self) -> None:
        _time(self.generated_at, "generated_at")
        _text(self.policy_id, "policy_id", limit=128)
        if type(self.policy_version) is not int or self.policy_version <= 0:
            raise ValueError("policy_version must be a positive integer")
        if type(self.total) is not int or self.total < 0:
            raise ValueError("total must be a non-negative integer")
        if len(self.by_lane) != len(EVOLUTION_LANES) or {
            lane for lane, _ in self.by_lane
        } != set(EVOLUTION_LANES):
            raise ValueError("by_lane must contain every lane exactly once")
        if len(self.by_decision) != len(EVOLUTION_DECISIONS) or {
            decision for decision, _ in self.by_decision
        } != set(EVOLUTION_DECISIONS):
            raise ValueError("by_decision must contain every decision exactly once")
        if sum(count for _, count in self.by_lane) != self.total:
            raise ValueError("by_lane counts must sum to total")
        if sum(count for _, count in self.by_decision) != self.total:
            raise ValueError("by_decision counts must sum to total")
        for lane, count in self.by_lane:
            if lane not in EVOLUTION_LANES or type(count) is not int or count < 0:
                raise ValueError("invalid by_lane entry")
        for decision, count in self.by_decision:
            if decision not in EVOLUTION_DECISIONS or type(count) is not int or count < 0:
                raise ValueError("invalid by_decision entry")
        for proposal_id in self.frontier + self.blockers:
            _sha256(proposal_id, "snapshot proposal_id")
        if len(self.known_ids) != self.total:
            raise ValueError("known_ids must contain one id per proposal")
        if len(set(self.known_ids)) != len(self.known_ids):
            raise ValueError("known_ids must be unique")
        for proposal_id in self.known_ids:
            _sha256(proposal_id, "snapshot known proposal_id")
        if len(set(self.frontier)) != len(self.frontier):
            raise ValueError("snapshot frontier entries must be unique")
        if len(set(self.blockers)) != len(self.blockers):
            raise ValueError("snapshot blocker entries must be unique")
        if set(self.frontier) & set(self.blockers):
            raise ValueError("snapshot frontier and blockers must be disjoint")
        if not set(self.frontier) | set(self.blockers) <= set(self.known_ids):
            raise ValueError("snapshot frontier/blockers must belong to known_ids")
        expected_missing = {
            lane for lane, count in self.by_lane if count == 0
        }
        if len(set(self.missing_lanes)) != len(self.missing_lanes):
            raise ValueError("missing_lanes entries must be unique")
        if set(self.missing_lanes) != expected_missing:
            raise ValueError("missing_lanes must equal zero-count lanes")
        decision_counts = dict(self.by_decision)
        ready_count = sum(
            decision_counts[name]
            for name in ("READY_FOR_SANDBOX", "QUALIFIED_FOR_REVIEW")
        )
        blocker_count = sum(
            decision_counts[name]
            for name in ("DEFERRED", "HOLD", "REJECTED")
        )
        if len(self.frontier) != ready_count:
            raise ValueError("frontier must match ready decision count")
        if len(self.blockers) != blocker_count:
            raise ValueError("blockers must match blocker decision count")
        if ready_count + blocker_count > self.total:
            raise ValueError("frontier and blockers cannot exceed total")
        for lane in self.missing_lanes:
            if lane not in EVOLUTION_LANES:
                raise ValueError("invalid missing lane")
        if self.execution_authorized is not False:
            raise ValueError("evolution snapshot cannot authorize execution")
        if self.production_decision_authorized is not False:
            raise ValueError("evolution snapshot cannot authorize production decisions")
        object.__setattr__(
            self,
            "snapshot_id",
            _digest(
                {
                    "policy_id": self.policy_id,
                    "policy_version": self.policy_version,
                    "total": self.total,
                    "by_lane": list(self.by_lane),
                    "by_decision": list(self.by_decision),
                    "frontier": list(self.frontier),
                    "blockers": list(self.blockers),
                    "missing_lanes": list(self.missing_lanes),
                    "known_ids": list(self.known_ids),
                    **_authority_flags(),
                }
            ),
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SNAPSHOT_SCHEMA_VERSION,
            "snapshot_id": self.snapshot_id,
            "generated_at": self.generated_at,
            "policy_id": self.policy_id,
            "policy_version": self.policy_version,
            "total": self.total,
            "by_lane": dict(self.by_lane),
            "by_decision": dict(self.by_decision),
            "frontier": list(self.frontier),
            "blockers": list(self.blockers),
            "missing_lanes": list(self.missing_lanes),
            "known_ids": list(self.known_ids),
            **_authority_flags(),
        }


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
]
