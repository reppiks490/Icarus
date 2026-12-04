"""Deterministic, research-only frontier over ICARUS evolution proposals."""
from __future__ import annotations

from collections import Counter
import time
from typing import Any, Callable, Mapping

from .contracts import (
    DECISION_ALLOWED_REASONS,
    EVOLUTION_DECISIONS,
    EVOLUTION_LANES,
    EVOLUTION_REASONS,
    EvolutionDecision,
    EvolutionPolicy,
    EvolutionProposal,
    EvolutionSnapshot,
)
from .ledger import EvolutionLedger

_READY_DECISIONS = frozenset({"READY_FOR_SANDBOX", "QUALIFIED_FOR_REVIEW"})
_BLOCKER_DECISIONS = frozenset({"HOLD", "DEFERRED", "REJECTED"})
_HOLD_REASONS = DECISION_ALLOWED_REASONS["HOLD"]
_REJECT_REASONS = DECISION_ALLOWED_REASONS["REJECTED"]


def _reason_order(reason: str) -> int:
    return EVOLUTION_REASONS.index(reason)


def _ordered_reasons(reasons: list[str]) -> tuple[str, ...]:
    return tuple(sorted(set(reasons), key=_reason_order))


class EvolutionBoard:
    """Compose evolution proposals across all ICARUS lanes.

    The board is a research scheduler. It records a decision and a frontier; it
    never applies, deploys, promotes, arms, or mutates a runtime.
    """

    def __init__(
        self,
        db_path: str,
        *,
        policy: EvolutionPolicy | None = None,
        now: Callable[[], int] | None = None,
    ) -> None:
        self.ledger = EvolutionLedger(db_path)
        self.policy = policy or EvolutionPolicy()
        self._now = now or (lambda: int(time.time()))

    def _timestamp(self) -> int:
        value = self._now()
        if type(value) is not int or value < 0:
            raise ValueError("evolution clock must return a non-negative integer")
        return value

    def record(self, proposal: EvolutionProposal) -> EvolutionDecision:
        """Record a proposal and evaluate it; unchanged outcomes are idempotent."""
        if not isinstance(proposal, EvolutionProposal):
            raise TypeError("proposal must be an EvolutionProposal")
        latest = self.ledger.latest_decision(proposal.proposal_id)
        if latest is not None and self._same_outcome(latest, proposal):
            self.ledger.record_proposal(proposal, recorded_at=self._timestamp())
            return latest
        result = self._decision_for(proposal)
        latest = self.ledger.latest_decision(proposal.proposal_id)
        if latest is not None and self._same_outcome(latest, proposal):
            self.ledger.record_proposal(proposal, recorded_at=self._timestamp())
            return latest
        self.ledger._record_bundle(
            proposal,
            result,
            recorded_at=self._timestamp(),
        )
        return result

    def _decision_for(self, proposal: EvolutionProposal) -> EvolutionDecision:
        decision, reasons = self._decide(proposal)
        return EvolutionDecision(
            proposal_id=proposal.proposal_id,
            decision=decision,
            reasons=reasons,
            policy_id=self.policy.policy_id,
            policy_version=self.policy.version,
            evaluated_at=self._timestamp(),
        )

    def _same_outcome(self, latest: EvolutionDecision, proposal: EvolutionProposal) -> bool:
        decision, reasons = self._decide(proposal)
        return (
            latest.decision == decision
            and latest.reasons == reasons
            and latest.policy_id == self.policy.policy_id
            and latest.policy_version == self.policy.version
        )

    def evaluate(self, proposal_id: str) -> EvolutionDecision:
        if not isinstance(proposal_id, str):
            raise TypeError("proposal_id must be text")
        proposal = self.ledger.proposal(proposal_id)
        if proposal is None:
            raise KeyError("unknown evolution proposal")
        result = self._decision_for(proposal)
        latest = self.ledger.latest_decision(proposal.proposal_id)
        if latest is not None and self._same_outcome(latest, proposal):
            return latest
        self.ledger._record_decision(result)
        return result

    def _decide(self, proposal: EvolutionProposal) -> tuple[str, tuple[str, ...]]:
        reasons: list[str] = []
        if proposal.execution_impact == "live":
            reasons.append("live_execution_request")
        if proposal.requested_authority != "research_only":
            reasons.append("authority_escalation")
        if proposal.reversible is not True:
            reasons.append("irreversible_change")
        if proposal.complexity_adjusted_value < self.policy.minimum_complexity_value:
            reasons.append("complexity_dominated")
        if any(
            item.source_revision != proposal.source_revision
            for item in proposal.evidence
        ):
            reasons.append("cross_revision_evidence")
        if not self._stage_evidence(proposal):
            reasons.append("insufficient_stage_evidence")

        dependency_reasons = self._dependency_reasons(proposal)
        reasons.extend(dependency_reasons)

        if proposal.supersedes is not None:
            prior_proposal = self.ledger.proposal(proposal.supersedes)
            if prior_proposal is None:
                reasons.append("supersedes_missing")
            else:
                prior = self.ledger.latest_decision(proposal.supersedes)
                if prior is None or prior.decision not in {"RETIRED", "REJECTED"}:
                    reasons.append("supersedes_active")

        if proposal.execution_impact == "paper" and proposal.stage == "INTEGRATE":
            reasons.append("paper_stage_requires_review")

        reject_reasons = [reason for reason in reasons if reason in _REJECT_REASONS]
        if reject_reasons:
            return "REJECTED", _ordered_reasons(reject_reasons)
        hold_reasons = [reason for reason in reasons if reason in _HOLD_REASONS]
        if hold_reasons:
            return "HOLD", _ordered_reasons(hold_reasons)

        if proposal.stage == "OBSERVE":
            return "DEFERRED", _ordered_reasons(["observe_only"])
        if proposal.stage == "RETIRE":
            return "RETIRED", _ordered_reasons(["retired"])
        if proposal.stage == "HYPOTHESIS":
            return "READY_FOR_SANDBOX", _ordered_reasons(["ready"])
        if proposal.stage == "INTEGRATE":
            return "QUALIFIED_FOR_REVIEW", _ordered_reasons(["review_required"])
        return "QUALIFIED_FOR_REVIEW", _ordered_reasons(["ready"])

    @staticmethod
    def _stage_evidence(proposal: EvolutionProposal) -> bool:
        kinds = {item.kind for item in proposal.evidence}
        if proposal.stage == "SANDBOX":
            return bool(kinds & {"test", "replay", "measurement"})
        if proposal.stage == "QUALIFY":
            return {"test", "audit"}.issubset(kinds)
        if proposal.stage == "INTEGRATE":
            return {"audit", "replay"}.issubset(kinds)
        if proposal.stage == "RETIRE":
            return bool(kinds & {"audit", "receipt"})
        return True

    def _dependency_reasons(self, proposal: EvolutionProposal) -> list[str]:
        reasons: list[str] = []
        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(proposal_id: str) -> None:
            if proposal_id in visiting:
                if "dependency_cycle" not in reasons:
                    reasons.append("dependency_cycle")
                return
            if proposal_id in visited:
                return
            visiting.add(proposal_id)
            dependency = self.ledger.proposal(proposal_id)
            if dependency is None:
                if "dependency_missing" not in reasons:
                    reasons.append("dependency_missing")
                visiting.discard(proposal_id)
                return
            for target in self.ledger.dependencies(proposal_id):
                visit(target)
            decision = self.ledger.latest_decision(proposal_id)
            if decision is None or decision.decision != "QUALIFIED_FOR_REVIEW":
                if "dependency_not_qualified" not in reasons:
                    reasons.append("dependency_not_qualified")
            visiting.discard(proposal_id)
            visited.add(proposal_id)

        for target in proposal.depends_on:
            visit(target)
        return reasons

    def refresh(self) -> tuple[EvolutionDecision, ...]:
        """Evaluate every proposal in dependency order, then return decisions."""
        proposals = self.ledger.all_proposals()
        by_id = {proposal.proposal_id: proposal for proposal in proposals}
        done: set[str] = set()
        ordered: list[str] = []
        visiting: set[str] = set()

        def visit(proposal_id: str) -> None:
            if proposal_id in done:
                return
            if proposal_id in visiting:
                # The evaluator records dependency_cycle for the proposal that
                # names the cycle; do not recurse indefinitely here.
                return
            proposal = by_id.get(proposal_id)
            if proposal is None:
                return
            visiting.add(proposal_id)
            for target in proposal.depends_on:
                visit(target)
            visiting.discard(proposal_id)
            done.add(proposal_id)
            ordered.append(proposal_id)

        for proposal in proposals:
            visit(proposal.proposal_id)
        return tuple(self.evaluate(proposal_id) for proposal_id in ordered)

    def snapshot(self) -> EvolutionSnapshot:
        """Return a read-only cross-lane frontier over recorded decisions."""
        proposals = self.ledger.all_proposals()
        latest = {
            proposal.proposal_id: self.ledger.latest_decision(proposal.proposal_id)
            for proposal in proposals
        }
        undecided = [
            proposal_id for proposal_id, decision in latest.items() if decision is None
        ]
        if undecided:
            raise ValueError("every proposal must have a decision; call refresh() first")
        by_lane = Counter(proposal.lane for proposal in proposals)
        by_decision = Counter(
            decision.decision
            for decision in latest.values()
            if decision is not None
        )
        frontier = sorted(
            (
                proposal
                for proposal in proposals
                if latest[proposal.proposal_id] is not None
                and latest[proposal.proposal_id].decision in _READY_DECISIONS
            ),
            key=lambda proposal: (-proposal.priority, proposal.proposal_id),
        )
        blockers = sorted(
            proposal.proposal_id
            for proposal in proposals
            if latest[proposal.proposal_id] is not None
            and latest[proposal.proposal_id].decision in _BLOCKER_DECISIONS
        )
        return EvolutionSnapshot(
            generated_at=self._timestamp(),
            policy_id=self.policy.policy_id,
            policy_version=self.policy.version,
            total=len(proposals),
            by_lane=tuple((lane, by_lane.get(lane, 0)) for lane in EVOLUTION_LANES),
            by_decision=tuple(
                (decision, by_decision.get(decision, 0))
                for decision in EVOLUTION_DECISIONS
            ),
            frontier=tuple(proposal.proposal_id for proposal in frontier),
            blockers=tuple(blockers),
            missing_lanes=tuple(
                lane for lane in EVOLUTION_LANES if by_lane.get(lane, 0) == 0
            ),
            known_ids=tuple(proposal.proposal_id for proposal in proposals),
        )

    def frontier(self) -> tuple[EvolutionProposal, ...]:
        snapshot = self.snapshot()
        return tuple(
            proposal
            for proposal_id in snapshot.frontier
            if (proposal := self.ledger.proposal(proposal_id)) is not None
        )

    def ingest_apex(
        self,
        body: Mapping[str, Any],
        result: Mapping[str, Any],
        *,
        source_revision: str,
        created_at: int | None = None,
        evidence: tuple[Any, ...] | None = None,
    ) -> EvolutionDecision:
        from .adapters import proposal_from_apex

        proposal = proposal_from_apex(
            body,
            result,
            source_revision=source_revision,
            created_at=self._timestamp() if created_at is None else created_at,
            evidence=evidence,
        )
        return self.record(proposal)

    def ingest_ascendancy(
        self,
        action: Mapping[str, Any],
        *,
        source_revision: str,
        created_at: int | None = None,
    ) -> EvolutionDecision:
        from .adapters import proposal_from_ascendancy

        proposal = proposal_from_ascendancy(
            action,
            source_revision=source_revision,
            created_at=self._timestamp() if created_at is None else created_at,
        )
        return self.record(proposal)

    def ingest_mcp_event(
        self,
        event: Mapping[str, Any],
        *,
        created_at: int | None = None,
    ) -> EvolutionDecision:
        from .adapters import proposal_from_mcp_event

        proposal = proposal_from_mcp_event(
            event,
            created_at=self._timestamp() if created_at is None else created_at,
        )
        return self.record(proposal)


__all__ = ["EvolutionBoard"]
