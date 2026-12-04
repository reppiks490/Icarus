from __future__ import annotations

import pytest

from icarus_engine.evolution.contracts import (
    EVOLUTION_LANES,
    EvolutionDecision,
    EvolutionEvidence,
    EvolutionPolicy,
    EvolutionProposal,
    EvolutionSnapshot,
)

REV = "a" * 40
SHA = "b" * 64


def evidence(kind: str = "test", *, revision: str = REV, evidence_id: str = "e1"):
    return EvolutionEvidence(
        evidence_id=evidence_id,
        kind=kind,
        source_revision=revision,
        sha256=SHA,
        observed_at=100,
        summary="independent evidence",
    )


def proposal(**overrides):
    values = {
        "lane": "epistemic",
        "stage": "HYPOTHESIS",
        "title": "Test evolution",
        "claim": "A bounded research change",
        "source_revision": REV,
        "execution_impact": "none",
        "requested_authority": "research_only",
        "reversible": True,
        "rollback_plan": "discard the sandbox artifact",
        "information_gain": 1.0,
        "reliability_gain": 1.0,
        "compute_cost": 0.1,
        "dependency_cost": 0.1,
        "failure_surface_cost": 0.1,
        "evidence": (evidence(),),
        "created_at": 100,
    }
    values.update(overrides)
    return EvolutionProposal(**values)


def test_proposal_identity_is_content_addressed_and_deterministic():
    first = proposal()
    second = proposal()
    assert first.proposal_id == second.proposal_id
    assert len(first.proposal_id) == 64
    changed = proposal(title="A different evolution")
    assert changed.proposal_id != first.proposal_id
    assert first.execution_authorized is False
    assert first.production_decision_authorized is False


def test_proposal_rejects_authority_flags_and_invalid_shapes():
    with pytest.raises(ValueError):
        proposal(execution_authorized=True)
    with pytest.raises(ValueError):
        proposal(production_decision_authorized=True)
    with pytest.raises(ValueError):
        proposal(lane="unknown")
    with pytest.raises(ValueError):
        proposal(stage="UNKNOWN")
    with pytest.raises(ValueError):
        proposal(execution_impact="live-ish")
    with pytest.raises(ValueError):
        proposal(evidence=())
    with pytest.raises(ValueError):
        proposal(compute_cost=0.0, dependency_cost=0.0, failure_surface_cost=0.0)
    with pytest.raises(ValueError):
        proposal(evidence=(evidence(), evidence()))
    with pytest.raises(ValueError):
        proposal(rollback_plan=" ")


def test_proposal_round_trip_and_id_mismatch():
    original = proposal()
    assert EvolutionProposal.from_dict(original.as_dict()).proposal_id == original.proposal_id
    payload = original.as_dict()
    payload["proposal_id"] = "c" * 64
    with pytest.raises(ValueError):
        EvolutionProposal.from_dict(payload)


def test_cross_revision_evidence_is_visible_to_the_board_not_the_constructor():
    item = evidence(revision="d" * 40)
    value = proposal(evidence=(item,))
    assert value.evidence[0].source_revision != value.source_revision


def test_exact_revision_and_finite_number_validation():
    with pytest.raises(ValueError):
        proposal(source_revision="a" * 39)
    with pytest.raises(ValueError):
        proposal(source_revision="z" * 40)
    with pytest.raises(ValueError):
        proposal(information_gain=float("nan"))
    with pytest.raises(ValueError):
        EvolutionEvidence.from_dict({**evidence().as_dict(), "sha256": "b" * 63})


def test_round_trip_requires_schema_and_explicit_false_authority():
    payload = proposal().as_dict()
    for key in ("schema_version", "execution_authorized", "production_decision_authorized"):
        broken = dict(payload)
        broken.pop(key)
        with pytest.raises(ValueError):
            EvolutionProposal.from_dict(broken)
    evidence_payload = evidence().as_dict()
    for key in ("schema_version", "execution_authorized", "production_decision_authorized"):
        broken = dict(evidence_payload)
        broken.pop(key)
        with pytest.raises(ValueError):
            EvolutionEvidence.from_dict(broken)
    decision_payload = EvolutionDecision(
        proposal_id=proposal().proposal_id,
        decision="READY_FOR_SANDBOX",
        reasons=("ready",),
        policy_id="whole_system_evolution_v1",
        policy_version=1,
        evaluated_at=200,
    ).as_dict()
    for key in ("schema_version", "execution_authorized", "production_decision_authorized"):
        broken = dict(decision_payload)
        broken.pop(key)
        with pytest.raises(ValueError):
            EvolutionDecision.from_dict(broken)


def test_decision_is_deterministic_and_rejects_authority():
    decision = EvolutionDecision(
        proposal_id=proposal().proposal_id,
        decision="READY_FOR_SANDBOX",
        reasons=("ready",),
        policy_id="whole_system_evolution_v1",
        policy_version=1,
        evaluated_at=200,
    )
    assert len(decision.decision_id) == 64
    assert decision.execution_authorized is False
    assert EvolutionDecision.from_dict(decision.as_dict()).decision_id == decision.decision_id
    with pytest.raises(ValueError):
        EvolutionDecision(
            proposal_id=proposal().proposal_id,
            decision="READY_FOR_SANDBOX",
            reasons=("ready",),
            policy_id="p",
            policy_version=1,
            evaluated_at=200,
            execution_authorized=True,
        )
    with pytest.raises(ValueError):
        EvolutionDecision(
            proposal_id=proposal().proposal_id,
            decision="READY_FOR_SANDBOX",
            reasons=("invented_reason",),
            policy_id="p",
            policy_version=1,
            evaluated_at=200,
        )
    with pytest.raises(ValueError):
        EvolutionDecision(
            proposal_id=proposal().proposal_id,
            decision="READY_FOR_SANDBOX",
            reasons=("live_execution_request",),
            policy_id="p",
            policy_version=1,
            evaluated_at=200,
        )


def test_policy_and_snapshot_are_authority_false_and_consistent():
    policy = EvolutionPolicy()
    snap = EvolutionSnapshot(
        generated_at=200,
        policy_id=policy.policy_id,
        policy_version=policy.version,
        total=1,
        by_lane=tuple((lane, 1 if lane == "epistemic" else 0) for lane in EVOLUTION_LANES),
        by_decision=tuple(
            (decision, 1 if decision == "READY_FOR_SANDBOX" else 0)
            for decision in (
                "READY_FOR_SANDBOX",
                "QUALIFIED_FOR_REVIEW",
                "DEFERRED",
                "HOLD",
                "REJECTED",
                "RETIRED",
            )
        ),
        frontier=(proposal().proposal_id,),
        blockers=(),
        missing_lanes=tuple(lane for lane in EVOLUTION_LANES if lane != "epistemic"),
        known_ids=(proposal().proposal_id,),
    )
    assert snap.execution_authorized is False
    assert snap.production_decision_authorized is False
    assert snap.as_dict()["by_lane"]["epistemic"] == 1
    assert len(snap.snapshot_id) == 64
    assert snap.snapshot_id == EvolutionSnapshot(
        generated_at=201,
        policy_id=snap.policy_id,
        policy_version=snap.policy_version,
        total=snap.total,
        by_lane=snap.by_lane,
        by_decision=snap.by_decision,
        frontier=snap.frontier,
        blockers=snap.blockers,
        missing_lanes=snap.missing_lanes,
        known_ids=snap.known_ids,
    ).snapshot_id


def test_snapshot_rejects_contradictory_state():
    base = dict(
        generated_at=200,
        policy_id="p",
        policy_version=1,
        total=1,
        by_lane=tuple((lane, 1 if lane == "epistemic" else 0) for lane in EVOLUTION_LANES),
        by_decision=(
            ("READY_FOR_SANDBOX", 1),
            ("QUALIFIED_FOR_REVIEW", 0),
            ("DEFERRED", 0),
            ("HOLD", 0),
            ("REJECTED", 0),
            ("RETIRED", 0),
        ),
        frontier=(proposal().proposal_id,),
        blockers=(),
        missing_lanes=tuple(lane for lane in EVOLUTION_LANES if lane != "epistemic"),
        known_ids=(proposal().proposal_id,),
    )
    EvolutionSnapshot(**base)
    with pytest.raises(ValueError):
        EvolutionSnapshot(**{**base, "by_lane": base["by_lane"] + (("epistemic", 0),)})
    with pytest.raises(ValueError):
        EvolutionSnapshot(**{**base, "blockers": base["frontier"]})
    with pytest.raises(ValueError):
        EvolutionSnapshot(**{**base, "missing_lanes": ("epistemic",)})
    with pytest.raises(ValueError):
        EvolutionSnapshot(**{**base, "known_ids": ("b" * 64,)})
    empty = dict(
        base,
        total=0,
        by_lane=tuple((lane, 0) for lane in EVOLUTION_LANES),
        by_decision=tuple((decision, 0) for decision in (
            "READY_FOR_SANDBOX",
            "QUALIFIED_FOR_REVIEW",
            "DEFERRED",
            "HOLD",
            "REJECTED",
            "RETIRED",
        )),
        frontier=(proposal().proposal_id,),
        blockers=(),
        missing_lanes=EVOLUTION_LANES,
        known_ids=(),
    )
    with pytest.raises(ValueError):
        EvolutionSnapshot(**empty)
