from __future__ import annotations

import sqlite3

import pytest

from icarus_engine.evolution.board import EvolutionBoard
from icarus_engine.evolution.contracts import EvolutionDecision, EvolutionEvidence, EvolutionProposal
from icarus_engine.evolution.ledger import EvolutionLedger

REV = "a" * 40
SHA = "b" * 64


def make_proposal(title: str = "Ledger proposal") -> EvolutionProposal:
    return EvolutionProposal(
        lane="data",
        stage="HYPOTHESIS",
        title=title,
        claim="Append-only ledger test",
        source_revision=REV,
        execution_impact="none",
        requested_authority="research_only",
        reversible=True,
        rollback_plan="discard the test artifact",
        information_gain=1.0,
        reliability_gain=1.0,
        compute_cost=0.1,
        dependency_cost=0.1,
        failure_surface_cost=0.1,
        evidence=(
            EvolutionEvidence(
                evidence_id="ledger-evidence",
                kind="receipt",
                source_revision=REV,
                sha256=SHA,
                observed_at=100,
                summary="ledger evidence",
            ),
        ),
        created_at=100,
    )


def test_ledger_is_idempotent_and_survives_reopen(tmp_path):
    path = tmp_path / "evolution.sqlite3"
    ledger = EvolutionLedger(path)
    value = make_proposal()
    assert ledger.record_proposal(value, recorded_at=100) is True
    assert ledger.record_proposal(value, recorded_at=100) is False
    assert ledger.proposal(value.proposal_id).proposal_id == value.proposal_id
    assert ledger.integrity()["ok"] is True

    reopened = EvolutionLedger(path)
    assert reopened.proposal(value.proposal_id).to_json() == value.to_json()
    assert reopened.dependencies(value.proposal_id) == ()
    assert reopened.integrity()["proposal_count"] == 1


def test_append_only_triggers_block_update_and_delete(tmp_path):
    path = tmp_path / "evolution.sqlite3"
    ledger = EvolutionLedger(path)
    value = make_proposal()
    ledger.record_proposal(value, recorded_at=100)
    with sqlite3.connect(path) as connection:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "UPDATE evolution_proposals SET lane='runtime' WHERE proposal_id=?",
                (value.proposal_id,),
            )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "DELETE FROM evolution_proposals WHERE proposal_id=?",
                (value.proposal_id,),
            )


def test_decisions_are_append_only_and_unknown_proposals_fail_closed(tmp_path):
    board = EvolutionBoard(str(tmp_path / "evolution.sqlite3"), now=lambda: 200)
    value = make_proposal()
    decision = board.record(value)
    with sqlite3.connect(board.ledger.path) as connection:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "DELETE FROM evolution_decisions WHERE decision_id=?",
                (decision.decision_id,),
            )
    with pytest.raises(KeyError):
        board.evaluate("f" * 64)
    assert board.ledger.decisions(value.proposal_id)[0].decision_id == decision.decision_id
    assert board.ledger.latest_decision(value.proposal_id).decision_id == decision.decision_id


def test_dependency_edges_are_persisted_and_append_only(tmp_path):
    path = tmp_path / "evolution.sqlite3"
    ledger = EvolutionLedger(path)
    dependency = make_proposal("Dependency")
    ledger.record_proposal(dependency, recorded_at=100)
    dependent = EvolutionProposal(
        lane="epistemic",
        stage="HYPOTHESIS",
        title="Dependent",
        claim="Dependent proposal",
        source_revision=REV,
        execution_impact="none",
        requested_authority="research_only",
        reversible=True,
        rollback_plan="discard the dependent artifact",
        information_gain=1.0,
        reliability_gain=1.0,
        compute_cost=0.2,
        dependency_cost=0.2,
        failure_surface_cost=0.2,
        evidence=(
            EvolutionEvidence(
                evidence_id="dependent-evidence",
                kind="test",
                source_revision=REV,
                sha256=SHA,
                observed_at=100,
                summary="dependent evidence",
            ),
        ),
        created_at=101,
        depends_on=(dependency.proposal_id,),
    )
    ledger.record_proposal(dependent, recorded_at=101)
    assert ledger.dependencies(dependent.proposal_id) == (dependency.proposal_id,)
    with sqlite3.connect(path) as connection:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "DELETE FROM evolution_dependencies WHERE proposal_id=?",
                (dependent.proposal_id,),
            )


def test_in_memory_board_records_and_snapshots():
    board = EvolutionBoard(":memory:", now=lambda: 200)
    value = make_proposal()
    decision = board.record(value)
    snapshot = board.snapshot()
    assert decision.decision == "READY_FOR_SANDBOX"
    assert snapshot.total == 1
    assert snapshot.frontier == (value.proposal_id,)


def test_file_connections_close_after_board_operations(tmp_path):
    path = tmp_path / "evolution.sqlite3"
    board = EvolutionBoard(str(path), now=lambda: 200)
    board.record(make_proposal())
    board.snapshot()
    path.unlink()
    assert not path.exists()


def test_integrity_flags_dangling_dependency_and_missing_trigger(tmp_path):
    path = tmp_path / "evolution.sqlite3"
    ledger = EvolutionLedger(path)
    value = make_proposal()
    ledger.record_proposal(value, recorded_at=100)
    with sqlite3.connect(path) as connection:
        connection.execute(
            "INSERT INTO evolution_dependencies (proposal_id, depends_on) VALUES (?, ?)",
            (value.proposal_id, "f" * 64),
        )
    integrity = ledger.integrity()
    assert integrity["ok"] is False
    assert any("dependency target is missing" in error for error in integrity["errors"])
    with sqlite3.connect(path) as connection:
        connection.execute("DROP TRIGGER evolution_decisions_no_update")
    integrity = ledger.integrity()
    assert integrity["ok"] is False
    assert any("missing append-only trigger" in error for error in integrity["errors"])


def test_integrity_flags_index_mismatch_and_update_triggers_cover_decisions(tmp_path):
    path = tmp_path / "evolution.sqlite3"
    board = EvolutionBoard(str(path), now=lambda: 200)
    value = make_proposal()
    decision = board.record(value)
    with sqlite3.connect(path) as connection:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "UPDATE evolution_decisions SET decision='HOLD' WHERE decision_id=?",
                (decision.decision_id,),
            )
        connection.execute("DROP TRIGGER evolution_proposals_no_update")
        connection.execute(
            "UPDATE evolution_proposals SET lane='runtime' WHERE proposal_id=?",
            (value.proposal_id,),
        )
    integrity = board.ledger.integrity()
    assert integrity["ok"] is False
    assert any("proposal index mismatch" in error for error in integrity["errors"])


def test_integrity_flags_dependency_cycle(tmp_path):
    path = tmp_path / "evolution.sqlite3"
    ledger = EvolutionLedger(path)
    first = make_proposal("Cycle first")
    second = make_proposal("Cycle second")
    ledger.record_proposal(first, recorded_at=100)
    ledger.record_proposal(second, recorded_at=101)
    with sqlite3.connect(path) as connection:
        connection.execute(
            "INSERT INTO evolution_dependencies (proposal_id, depends_on) VALUES (?, ?)",
            (first.proposal_id, second.proposal_id),
        )
        connection.execute(
            "INSERT INTO evolution_dependencies (proposal_id, depends_on) VALUES (?, ?)",
            (second.proposal_id, first.proposal_id),
        )
    integrity = ledger.integrity()
    assert integrity["ok"] is False
    assert any("dependency cycle" in error for error in integrity["errors"])


def test_integrity_flags_forged_ready_decision_for_live_proposal(tmp_path):
    ledger = EvolutionLedger(tmp_path / "evolution.sqlite3")
    proposal = make_proposal("Forged live")
    forged = EvolutionProposal(
        lane=proposal.lane,
        stage=proposal.stage,
        title="Forged live proposal",
        claim=proposal.claim,
        source_revision=proposal.source_revision,
        execution_impact="live",
        requested_authority="research_only",
        reversible=True,
        rollback_plan=proposal.rollback_plan,
        information_gain=proposal.information_gain,
        reliability_gain=proposal.reliability_gain,
        compute_cost=proposal.compute_cost,
        dependency_cost=proposal.dependency_cost,
        failure_surface_cost=proposal.failure_surface_cost,
        evidence=proposal.evidence,
        created_at=100,
    )
    forged_decision = EvolutionDecision(
        proposal_id=forged.proposal_id,
        decision="READY_FOR_SANDBOX",
        reasons=("ready",),
        policy_id="whole_system_evolution_v1",
        policy_version=1,
        evaluated_at=100,
    )
    assert ledger._record_bundle(forged, forged_decision, recorded_at=100) == (True, True)
    integrity = ledger.integrity()
    assert integrity["ok"] is False
    assert any("live proposal" in error for error in integrity["errors"])
