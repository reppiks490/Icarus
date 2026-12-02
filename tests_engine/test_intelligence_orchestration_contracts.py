"""Boundary contracts for work decomposition and council projection.

These paths decide how bounded child work and reviewer dissent are represented;
they must reject malformed plans and refuse to promote ineligible or conflicting
votes, without requiring an external model or a running collaboration server.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from icarus_engine.intelligence_orchestration import (
    MAX_CHILD_WORK,
    DecompositionTask,
    council_projection,
)


def _event(event_id, sequence, actor, vote, claim="reason", *, council="c1", rejected=False):
    return {
        "event_id": event_id,
        "sequence": sequence,
        "event_ids": [],
        "payload": {
            "transition": "evidence_added",
            "actor_principal": actor,
            "data": {"council": {"council_id": council, "vote": vote, "claim": claim}},
        },
        "evidence_ids": ["ev-1"],
    }


def test_decomposition_tasks_are_canonical_and_bounded():
    task = DecompositionTask(
        target_principal="agent-b",
        work_kind="Research",
        objective="  map the evidence  ",
        required_capabilities=("Risk", "risk", "market"),
        evidence_ids=("ev-2", "ev-1", "ev-2"),
    )
    assert task.normalized() == {
        "target_principal": "agent-b",
        "work_kind": "research",
        "objective": "map the evidence",
        "required_capabilities": ["market", "risk"],
        "evidence_ids": ["ev-1", "ev-2"],
    }
    with pytest.raises(ValueError):
        DecompositionTask("a", "research", "x", required_capabilities="risk").normalized()
    with pytest.raises(ValueError):
        DecompositionTask("a", "research", "x", evidence_ids="ev-1").normalized()
    with pytest.raises(ValueError):
        DecompositionTask("a", "research", "x", required_capabilities=tuple(f"c{i}" for i in range(33))).normalized()
    with pytest.raises(ValueError):
        DecompositionTask("a", "research", "x", evidence_ids=tuple(f"e{i}" for i in range(65))).normalized()
    assert MAX_CHILD_WORK == 16


def test_council_projection_counts_eligible_votes_and_keeps_challenges():
    snapshot = SimpleNamespace(
        reviewer_principals={"alice", "bob", "carol"},
        conflicts=[SimpleNamespace(event_id="rejected")],
    )
    history = [
        _event("e1", 1, "alice", "support"),
        _event("e2", 2, "bob", "challenge", "the fill was late"),
        _event("e3", 3, "alice", "challenge", "second vote must conflict"),
        _event("e4", 4, "mallory", "support", "outsider"),
        _event("e5", 5, "carol", "support", "wrong council", council="other"),
        _event("e6", 6, "carol", "abstain", ""),
        _event("rejected", 7, "carol", "support"),
    ]
    projection = council_projection(snapshot, history, council_id="c1")
    assert projection["received_reviewers"] == ["alice", "bob"]
    assert projection["missing_reviewers"] == ["carol"]
    assert projection["support_count"] == 1
    assert projection["challenge_count"] == 1
    assert projection["quorum_met"] is True
    assert projection["outcome"] == "contested"
    assert projection["votes"]["bob"]["claim"] == "the fill was late"
    assert sorted(projection["conflicting_vote_event_ids"]) == ["e3", "e4", "e6"]
    assert projection["execution_authorized"] is False
    assert projection["production_decision_authorized"] is False


def test_council_without_declared_reviewers_is_pending():
    projection = council_projection(SimpleNamespace(reviewer_principals=set(), conflicts=[]), [], council_id="c1")
    assert projection["quorum_met"] is False
    assert projection["outcome"] == "pending"
