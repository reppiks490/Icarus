from __future__ import annotations

import pytest
import sqlite3

from icarus_engine.evolution.adapters import (
    proposal_from_apex,
    proposal_from_ascendancy,
    proposal_from_mcp_event,
)
from icarus_engine.evolution.board import EvolutionBoard
from icarus_engine.evolution.contracts import (
    EVOLUTION_DECISIONS,
    EVOLUTION_LANES,
    EvolutionEvidence,
    EvolutionProposal,
)

REV = "a" * 40
SHA = "b" * 64


def evidence(kind: str, *, evidence_id: str = "e1", revision: str = REV):
    return EvolutionEvidence(
        evidence_id=evidence_id,
        kind=kind,
        source_revision=revision,
        sha256=SHA,
        observed_at=100,
        summary=f"{kind} evidence",
    )


def make(
    *,
    lane: str = "epistemic",
    stage: str = "HYPOTHESIS",
    evidence_kinds: tuple[str, ...] = ("test",),
    title: str = "Evolution proposal",
    depends_on: tuple[str, ...] = (),
    supersedes: str | None = None,
    revision: str = REV,
    requested_authority: str = "research_only",
    execution_impact: str = "none",
    reversible: bool = True,
    info: float = 1.0,
    reliability: float = 1.0,
    cost: float = 0.1,
):
    return EvolutionProposal(
        lane=lane,
        stage=stage,
        title=title,
        claim="Bounded research change",
        source_revision=revision,
        execution_impact=execution_impact,
        requested_authority=requested_authority,
        reversible=reversible,
        rollback_plan="discard the sandbox artifact",
        information_gain=info,
        reliability_gain=reliability,
        compute_cost=cost,
        dependency_cost=cost,
        failure_surface_cost=cost,
        evidence=tuple(
            evidence(kind, evidence_id=f"{title}-{kind}") for kind in evidence_kinds
        ),
        created_at=100,
        depends_on=depends_on,
        supersedes=supersedes,
    )


def board(tmp_path):
    return EvolutionBoard(str(tmp_path / "evolution.sqlite3"), now=lambda: 1_000)


def test_authority_escalation_and_live_impact_are_rejected(tmp_path):
    b = board(tmp_path)
    authority = b.record(make(requested_authority="production"))
    assert authority.decision == "REJECTED"
    assert "authority_escalation" in authority.reasons
    live = b.record(make(title="Live lane", execution_impact="live"))
    assert live.decision == "REJECTED"
    assert "live_execution_request" in live.reasons
    irreversible = b.record(make(title="Irreversible", reversible=False))
    assert irreversible.decision == "REJECTED"
    assert "irreversible_change" in irreversible.reasons


def test_rejection_with_a_hold_condition_stays_a_valid_rejection(tmp_path):
    b = board(tmp_path)
    value = make(
        title="Live sandbox without stage evidence",
        stage="SANDBOX",
        evidence_kinds=("design",),
        execution_impact="live",
    )
    result = b.record(value)
    assert result.decision == "REJECTED"
    assert result.reasons == ("live_execution_request",)
    assert b.ledger.latest_decision(value.proposal_id).decision == "REJECTED"


def test_failed_record_leaves_no_orphan_proposal(tmp_path, monkeypatch):
    b = board(tmp_path)
    value = make(title="Atomic failure")

    def boom(_proposal):
        raise RuntimeError("classification failed")

    monkeypatch.setattr(b, "_decide", boom)
    with pytest.raises(RuntimeError):
        b.record(value)
    assert b.ledger.proposal(value.proposal_id) is None


def test_complexity_and_cross_revision_evidence_fail_closed(tmp_path):
    b = board(tmp_path)
    weak = b.record(make(title="Weak", info=0.01, reliability=0.01, cost=1.0))
    assert weak.decision == "REJECTED"
    assert "complexity_dominated" in weak.reasons
    unbound = b.record(
        make(
            title="Cross revision",
            evidence_kinds=("test",),
            revision=REV,
        )
    )
    assert unbound.decision == "READY_FOR_SANDBOX"
    # Construct a proposal whose evidence revision differs from its proposal revision.
    cross = EvolutionProposal(
        lane="epistemic",
        stage="HYPOTHESIS",
        title="Cross revision evidence",
        claim="Bounded research change",
        source_revision=REV,
        execution_impact="none",
        requested_authority="research_only",
        reversible=True,
        rollback_plan="discard",
        information_gain=1.0,
        reliability_gain=1.0,
        compute_cost=0.1,
        dependency_cost=0.1,
        failure_surface_cost=0.1,
        evidence=(evidence("test", revision="c" * 40),),
        created_at=100,
    )
    result = b.record(cross)
    assert result.decision == "HOLD"
    assert "cross_revision_evidence" in result.reasons


def test_stage_specific_evidence_determines_frontier(tmp_path):
    b = board(tmp_path)
    assert b.record(make(title="Observe", stage="OBSERVE")).decision == "DEFERRED"
    assert b.record(make(title="Hypothesis")).decision == "READY_FOR_SANDBOX"
    assert (
        b.record(make(title="Sandbox", stage="SANDBOX", evidence_kinds=("test",))).decision
        == "QUALIFIED_FOR_REVIEW"
    )
    missing = b.record(
        make(title="Sandbox missing", stage="SANDBOX", evidence_kinds=("design",))
    )
    assert missing.decision == "HOLD"
    assert "insufficient_stage_evidence" in missing.reasons
    qualify = b.record(
        make(title="Qualify", stage="QUALIFY", evidence_kinds=("test", "audit"))
    )
    assert qualify.decision == "QUALIFIED_FOR_REVIEW"
    retire = b.record(make(title="Retire", stage="RETIRE", evidence_kinds=("audit",)))
    assert retire.decision == "RETIRED"


def test_dependencies_must_exist_and_be_qualified(tmp_path):
    b = board(tmp_path)
    dependency = make(
        lane="data",
        title="Dependency",
        stage="QUALIFY",
        evidence_kinds=("test", "audit"),
    )
    assert b.record(dependency).decision == "QUALIFIED_FOR_REVIEW"
    ready = b.record(
        make(title="Dependent ready", depends_on=(dependency.proposal_id,))
    )
    assert ready.decision == "READY_FOR_SANDBOX"
    missing = b.record(make(title="Dependent missing", depends_on=("d" * 64,)))
    assert missing.decision == "HOLD"
    assert "dependency_missing" in missing.reasons
    hypothesis = make(lane="research", title="Dependency hypothesis")
    b.record(hypothesis)
    not_ready = b.record(
        make(title="Dependent not ready", depends_on=(hypothesis.proposal_id,))
    )
    assert not_ready.decision == "HOLD"
    assert "dependency_not_qualified" in not_ready.reasons


def test_refresh_resolves_a_dependency_recorded_after_the_dependent(tmp_path):
    b = board(tmp_path)
    dependency = make(
        lane="runtime",
        title="Late dependency",
        stage="QUALIFY",
        evidence_kinds=("test", "audit"),
    )
    dependent = make(title="Late dependent", depends_on=(dependency.proposal_id,))
    first = b.record(dependent)
    assert first.decision == "HOLD"
    b.record(dependency)
    refreshed = {d.proposal_id: d for d in b.refresh()}
    assert refreshed[dependent.proposal_id].decision == "READY_FOR_SANDBOX"
    assert b.ledger.latest_decision(dependent.proposal_id).decision == "READY_FOR_SANDBOX"


def test_refresh_is_idempotent_for_unchanged_state(tmp_path):
    b = board(tmp_path)
    value = make(title="Stable")
    first = b.record(value)
    assert b.record(value).decision_id == first.decision_id
    assert len(b.ledger.decisions(value.proposal_id)) == 1
    assert b.refresh()[0].decision_id == first.decision_id
    assert b.refresh()[0].decision_id == first.decision_id
    assert len(b.ledger.decisions(value.proposal_id)) == 1


def test_latest_decision_uses_append_order_when_clock_moves_backward(tmp_path):
    ticks = iter([300, 100, 50])
    b = EvolutionBoard(str(tmp_path / "evolution.sqlite3"), now=lambda: next(ticks))
    value = make(title="Backward clock")
    first = b.record(value)
    second = b.refresh()[0]
    assert first.decision == second.decision
    assert b.ledger.latest_decision(value.proposal_id).decision_id == first.decision_id
    assert b.ledger.decisions(value.proposal_id)[0].decision_id == first.decision_id


def test_record_reconsiders_dependency_after_it_qualifies(tmp_path):
    b = board(tmp_path)
    dependency = make(
        lane="data",
        title="Requalified dependency",
        stage="QUALIFY",
        evidence_kinds=("test", "audit"),
    )
    dependent = make(title="Reconsidered dependent", depends_on=(dependency.proposal_id,))
    assert b.record(dependent).decision == "HOLD"
    b.record(dependency)
    assert b.record(dependent).decision == "READY_FOR_SANDBOX"


def test_snapshot_covers_every_lane_and_is_authority_false(tmp_path):
    b = board(tmp_path)
    ids = []
    for index, lane in enumerate(EVOLUTION_LANES):
        result = b.record(make(lane=lane, title=f"Lane {lane} {index}"))
        assert result.decision == "READY_FOR_SANDBOX"
        ids.append(result.proposal_id)
    snapshot = b.snapshot()
    assert snapshot.total == len(EVOLUTION_LANES)
    assert snapshot.missing_lanes == ()
    assert all(count == 1 for _, count in snapshot.by_lane)
    assert snapshot.frontier == tuple(sorted(ids))
    assert snapshot.blockers == ()
    assert snapshot.execution_authorized is False
    assert snapshot.production_decision_authorized is False
    assert b.snapshot().snapshot_id == snapshot.snapshot_id


def test_snapshot_reports_exact_missing_lanes_and_decision_distribution(tmp_path):
    b = board(tmp_path)
    b.record(make(lane="epistemic", title="Only lane"))
    snapshot = b.snapshot()
    assert snapshot.missing_lanes == tuple(
        lane for lane in EVOLUTION_LANES if lane != "epistemic"
    )
    by_decision = dict(snapshot.by_decision)
    assert tuple(by_decision) == EVOLUTION_DECISIONS
    assert by_decision["READY_FOR_SANDBOX"] == 1
    assert sum(by_decision.values()) == snapshot.total


def test_frontier_is_ordered_by_priority_then_proposal_id(tmp_path):
    b = board(tmp_path)
    low = make(title="Low priority", info=1.0, cost=2.0)
    high = make(title="High priority", info=2.0, cost=0.1)
    b.record(low)
    b.record(high)
    assert b.snapshot().frontier == (high.proposal_id, low.proposal_id)


def test_supersedes_missing_and_forged_decision_surface(tmp_path):
    b = board(tmp_path)
    missing = make(title="Missing predecessor", supersedes="e" * 64)
    result = b.record(missing)
    assert result.decision == "HOLD"
    assert "supersedes_missing" in result.reasons
    assert not hasattr(b.ledger, "record_decision")
    assert not hasattr(b.ledger, "record_bundle")


def test_supersedes_undecided_existing_proposal_is_held(tmp_path):
    b = board(tmp_path)
    prior = make(title="Undecided predecessor")
    b.ledger.record_proposal(prior, recorded_at=100)
    child = make(title="Child", supersedes=prior.proposal_id)
    result = b.record(child)
    assert result.decision == "HOLD"
    assert "supersedes_active" in result.reasons


def test_cycle_from_corrupt_dependency_edges_is_reported(tmp_path):
    b = board(tmp_path)
    first = make(title="Cycle first")
    second = make(title="Cycle second", depends_on=(first.proposal_id,))
    b.record(first)
    b.record(second)
    with sqlite3.connect(b.ledger.path) as connection:
        connection.execute(
            "INSERT INTO evolution_dependencies (proposal_id, depends_on) VALUES (?, ?)",
            (first.proposal_id, second.proposal_id),
        )
    result = b.evaluate(second.proposal_id)
    assert result.decision == "HOLD"
    assert "dependency_cycle" in result.reasons


def test_paper_stage_integration_requires_review(tmp_path):
    b = board(tmp_path)
    result = b.record(
        make(
            lane="execution_boundary",
            title="Paper integration",
            stage="INTEGRATE",
            evidence_kinds=("audit", "replay"),
            execution_impact="paper",
            depends_on=(),
        )
    )
    assert result.decision == "HOLD"
    assert "paper_stage_requires_review" in result.reasons


def test_apex_adapter_preserves_accept_and_reject(tmp_path):
    b = board(tmp_path)
    body = {
        "proposal_id": "apex-1",
        "title": "APEX bounded proposal",
        "claim": "A bounded change",
        "independent_information_gain": 1.0,
        "reliability_gain": 1.0,
        "compute_cost": 0.1,
        "dependency_cost": 0.1,
        "failure_surface_cost": 0.1,
        "reversible": True,
        "requested_authority": "research_only",
    }
    accepted = b.ingest_apex(
        body,
        {"decision": "ACCEPT_FOR_SANDBOX"},
        source_revision=REV,
    )
    assert accepted.decision == "READY_FOR_SANDBOX"
    rejected = b.ingest_apex(
        {**body, "proposal_id": "apex-2", "title": "APEX rejected"},
        {"decision": "REJECT"},
        source_revision=REV,
    )
    assert rejected.decision == "DEFERRED"
    proposal = proposal_from_apex(
        body,
        {"decision": "ACCEPT_FOR_SANDBOX"},
        source_revision=REV,
        created_at=100,
    )
    assert proposal.stage == "HYPOTHESIS"
    assert proposal.evidence[0].kind == "design"


def test_ascendancy_adapter_creates_hypothesis_only(tmp_path):
    b = board(tmp_path)
    action = {
        "action_id": "act-1",
        "kind": "LOW_FIDELITY_REPLAY",
        "lane": "research",
        "priority_score": 1.0,
        "estimated_cost_units": 0.5,
        "reason": "bounded next action",
    }
    result = b.ingest_ascendancy(action, source_revision=REV)
    assert result.decision == "READY_FOR_SANDBOX"
    proposal = proposal_from_ascendancy(action, source_revision=REV, created_at=100)
    assert proposal.stage == "HYPOTHESIS"
    assert proposal.execution_impact == "none"
    assert proposal.requested_authority == "research_only"
    assert proposal.evidence[0].kind == "design"


@pytest.mark.parametrize(
    ("governor_lane", "expected"),
    [("explore", "research"), ("exploit", "research"), ("governance", "coordination")],
)
def test_ascendancy_governor_lanes_map_explicitly(governor_lane, expected):
    action = {
        "action_id": f"act-{governor_lane}",
        "kind": "LOW_FIDELITY_REPLAY",
        "lane": governor_lane,
        "priority_score": 1.0,
        "estimated_cost_units": 0.5,
        "reason": "bounded next action",
    }
    assert proposal_from_ascendancy(action, source_revision=REV, created_at=100).lane == expected
    with pytest.raises(ValueError):
        proposal_from_ascendancy(
            {**action, "lane": "unknown"}, source_revision=REV, created_at=100
        )


def test_invalid_adapter_authority_is_rejected_by_the_board(tmp_path):
    b = board(tmp_path)
    body = {
        "proposal_id": "apex-authority",
        "title": "Authority escalation",
        "claim": "No",
        "independent_information_gain": 1.0,
        "reliability_gain": 1.0,
        "compute_cost": 0.1,
        "dependency_cost": 0.1,
        "failure_surface_cost": 0.1,
        "reversible": True,
        "requested_authority": "production",
    }
    result = b.ingest_apex(body, {"decision": "ACCEPT_FOR_SANDBOX"}, source_revision=REV)
    assert result.decision == "REJECTED"
    assert "authority_escalation" in result.reasons


def test_mcp_evolution_receipt_enters_observe_and_maps_lane(tmp_path):
    b = board(tmp_path)
    event = {
        "schema_version": "icarus-interface-event-v1",
        "event_id": "fixture-evolution-1",
        "category": "EVOLUTION",
        "subsystems": ["data", "provenance"],
        "title": "Fixture subsystem evolution",
        "summary": "Verified receipt for the whole-system board.",
        "source_commit": REV,
        "execution_authorized": False,
        "production_decision_authorized": False,
    }
    result = b.ingest_mcp_event(event)
    assert result.decision == "DEFERRED"
    assert result.reasons == ("observe_only",)
    proposal = proposal_from_mcp_event(event, created_at=100)
    assert proposal.lane == "data"
    assert proposal.stage == "OBSERVE"
    assert proposal.evidence[0].kind == "coordination"


@pytest.mark.parametrize(
    ("subsystems", "expected"),
    [
        (["infrastructure"], "runtime"),
        (["ui"], "interface"),
        (["ml"], "research"),
        (["aegis"], "coordination"),
        (["execution_boundary"], "coordination"),
    ],
)
def test_mcp_mapping_covers_remaining_lanes(subsystems, expected):
    event = {
        "schema_version": "icarus-interface-event-v1",
        "event_id": f"fixture-{expected}-{subsystems[0]}",
        "category": "EVOLUTION",
        "subsystems": subsystems,
        "title": "Mapping fixture",
        "summary": "Mapping must be explicit.",
        "source_commit": REV,
        "execution_authorized": False,
        "production_decision_authorized": False,
    }
    assert proposal_from_mcp_event(event, created_at=100).lane == expected


def test_mcp_authority_and_live_impact_fail_closed(tmp_path):
    b = board(tmp_path)
    base = {
        "schema_version": "icarus-interface-event-v1",
        "event_id": "fixture-evolution-2",
        "category": "EVOLUTION",
        "subsystems": ["infrastructure"],
        "title": "Authority fixture",
        "summary": "Authority must fail closed.",
        "source_commit": REV,
        "execution_authorized": False,
        "production_decision_authorized": False,
    }
    with pytest.raises(ValueError):
        proposal_from_mcp_event({**base, "execution_authorized": True}, created_at=100)
    with pytest.raises(ValueError):
        proposal_from_mcp_event({**base, "category": "TRADE"}, created_at=100)
    result = b.ingest_mcp_event({**base, "execution_impact": "live"})
    assert result.decision == "REJECTED"
    assert "live_execution_request" in result.reasons
