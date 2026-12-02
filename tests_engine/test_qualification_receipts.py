from __future__ import annotations

from datetime import datetime, timedelta, timezone
import shutil
import sqlite3

import pytest

from icarus_engine.brain import REQUIRED_CANDIDATE_GATES
from icarus_engine.qualification_receipts import QualificationReceiptStore, build_shadow_promotion_event


GATES = tuple(REQUIRED_CANDIDATE_GATES)


def _time(i=0):
    return (datetime.now(timezone.utc) - timedelta(minutes=5) + timedelta(seconds=i)).isoformat().replace("+00:00", "Z")


def _receipt(gate, *, passed=True, verifier_commit="b"*40, verifier_id="daedalus", i=0):
    return {
        "candidate_id": "nq-trend-v1",
        "candidate_source_repo": "reppiks490/Icarus",
        "candidate_source_commit": "a" * 40,
        "gate": gate,
        "passed": passed,
        "verifier_id": verifier_id,
        "verifier_source_repo": "reppiks490/Icarus",
        "verifier_source_commit": verifier_commit,
        "observed_at": _time(i),
        "evidence_hash": ("%064x" % (100 + i))[-64:],
    }


def test_receipts_are_idempotent_for_exact_semantic_payload(tmp_path):
    store = QualificationReceiptStore(tmp_path, GATES)
    body = _receipt("causal_time")
    first = store.record(body)
    second = store.record(body)
    assert first["idempotent"] is False
    assert second["idempotent"] is True


def test_latest_negative_receipt_reopens_gate(tmp_path):
    store = QualificationReceiptStore(tmp_path, GATES)
    store.record(_receipt("causal_time", passed=True, i=0))
    store.record(_receipt("causal_time", passed=False, i=1))
    state = store.candidate_status("nq-trend-v1", "reppiks490/Icarus", "a"*40)
    assert state["validation"]["causal_time"] is False
    assert "causal_time gate not verified" in state["blockers"]


def test_equal_timestamp_latest_append_controls_gate(tmp_path):
    store = QualificationReceiptStore(tmp_path, GATES)
    # The semantic receipt hashes make the earlier pass sort after the later
    # failure. Authority must follow append order for a timestamp tie, not hash
    # order, or a stale pass would silently reopen the gate.
    store.record(_receipt("causal_time", passed=True, i=0))
    store.record(_receipt("causal_time", passed=False, i=0))
    state = store.candidate_status("nq-trend-v1", "reppiks490/Icarus", "a"*40)
    assert state["validation"]["causal_time"] is False


def test_all_required_gates_produce_qualified_shadow_readiness_only(tmp_path):
    state = _full_store(tmp_path)
    assert state["qualification_ready"] is True
    assert state["required_gates"] == list(GATES)
    assert state["independent_reviewers"] == ["aegis", "daedalus"]
    assert state["recommended_stage"] == "qualified_shadow"
    assert state["blockers"] == []
    assert state["execution_authorized"] is False
    assert state["production_decision_authorized"] is False


def test_one_independent_reviewer_cannot_unlock_shadow_readiness(tmp_path):
    store = QualificationReceiptStore(tmp_path, GATES)
    store.record(_receipt("causal_time"))
    store.record(_receipt("provenance"))
    store.record(_receipt("independent_verification"))
    state = store.candidate_status("nq-trend-v1", "reppiks490/Icarus", "a"*40)
    assert state["qualification_ready"] is False
    assert state["validation"]["independent_verification"] is False
    assert state["independent_reviewers"] == ["daedalus"]


def test_independent_gate_rejects_same_exact_candidate_revision(tmp_path):
    store = QualificationReceiptStore(tmp_path, GATES)
    with pytest.raises(ValueError, match="exact source revision"):
        store.record(_receipt("independent_verification", verifier_commit="a"*40))


def test_candidate_revision_scopes_do_not_mix(tmp_path):
    store = QualificationReceiptStore(tmp_path, GATES)
    store.record(_receipt("causal_time"))
    other = _receipt("provenance")
    other["candidate_source_commit"] = "c" * 40
    store.record(other)
    first = store.candidate_status("nq-trend-v1", "reppiks490/Icarus", "a"*40)
    second = store.candidate_status("nq-trend-v1", "reppiks490/Icarus", "c"*40)
    assert first["validation"]["causal_time"] is True
    assert first["validation"]["provenance"] is False
    assert second["validation"]["causal_time"] is False
    assert second["validation"]["provenance"] is True


def test_tampered_sqlite_receipt_payload_fails_closed(tmp_path):
    status = _full_store(tmp_path)
    assert status["qualification_ready"] is True
    store = QualificationReceiptStore(tmp_path, GATES)
    body = _receipt("causal_time", passed=False, i=200)
    receipt_id = store.record(body)["receipt_id"]
    assert store.candidate_status("nq-trend-v1", "reppiks490/Icarus", "a"*40)["qualification_ready"] is False

    # Rewrite passed without recomputing receipt_id; the semantic payload and
    # its receipt identity no longer agree.
    with sqlite3.connect(store.path) as con:
        con.execute("UPDATE receipts SET passed=1 WHERE receipt_id=?", (receipt_id,))
    tampered = store.candidate_status("nq-trend-v1", "reppiks490/Icarus", "a"*40)
    assert tampered["qualification_ready"] is False
    assert tampered["receipt_errors"]
    assert "qualification receipt integrity failure" in tampered["blockers"]


def test_receipt_store_closes_sqlite_handles_before_directory_removal(tmp_path):
    store = QualificationReceiptStore(tmp_path, GATES)
    store.snapshot()
    shutil.rmtree(tmp_path)


def _candidate():
    return {
        "candidate_id": "nq-trend-v1",
        "source_repo": "reppiks490/Icarus",
        "source_commit": "a" * 40,
        "stage": "validated",
        "regimes": ["STRONG"],
        "metrics": {"validation_score": 0.91},
    }


def _full_store(tmp_path):
    store = QualificationReceiptStore(tmp_path, GATES)
    for i, gate in enumerate(GATES):
        if gate == "independent_verification":
            store.record(_receipt(gate, verifier_id="daedalus", i=i))
            store.record(_receipt(gate, verifier_id="aegis", i=i + 100))
        else:
            store.record(_receipt(gate, i=i))
    return store.candidate_status("nq-trend-v1", "reppiks490/Icarus", "a" * 40)


def test_promotion_event_uses_the_full_store_proof(tmp_path):
    status = _full_store(tmp_path)
    event = build_shadow_promotion_event(_candidate(), status)
    assert event["stage"] == "qualified_shadow"
    assert event["validation"] == {gate: True for gate in GATES}
    assert len(event["details"]["gate_receipts"]) == len(GATES)
    assert len(event["details"]["independent_gate_receipts"]) == 2
    assert event["details"]["independent_reviewers"] == ["aegis", "daedalus"]
    assert len(event["evidence"]) == len(GATES) + 1   # second independent receipt is additional
    assert event["execution_authorized"] is False
    assert event["production_decision_authorized"] is False


def _forged_status(*, validation=None, receipts=None, reviewers=None, required=2, independent_receipts=None):
    reviewers = reviewers if reviewers is not None else ["daedalus", "aegis"]
    if independent_receipts is None:
        independent_receipts = [_passing_receipt("independent_verification", 200 + i, verifier)
                                for i, verifier in enumerate(reviewers)]
    status = {
        "qualification_ready": True,
        "candidate_id": "nq-trend-v1",
        "candidate_source_repo": "reppiks490/Icarus",
        "candidate_source_commit": "a" * 40,
        "candidate_source_revision": "reppiks490/Icarus@" + "a" * 40,
        "required_gates": list(GATES),
        "validation": validation if validation is not None else {gate: True for gate in GATES},
        "latest_gate_receipts": receipts,
        "independent_receipts": independent_receipts,
        "receipt_count": len(receipts) if receipts is not None else 0,
        "independent_reviewers": reviewers,
        "required_independent_reviewers": required,
    }
    return status


def _passing_receipt(gate, i, verifier=None):
    return {"gate": gate, "passed": True, "receipt_id": ("%064x" % (i + 1)),
            "verifier_id": verifier or ("daedalus" if gate != "independent_verification" else "aegis"),
            "verifier_source_revision": "reppiks490/Icarus@" + "b" * 40,
            "evidence_hash": "c" * 64}


def test_promotion_event_rejects_a_partial_validation_map(tmp_path):
    status = _forged_status(validation={"causal_time": True},
                            receipts=[_passing_receipt("causal_time", 0)])
    with pytest.raises(ValueError, match="validation map"):
        build_shadow_promotion_event(_candidate(), status)


def test_promotion_event_rejects_missing_gate_receipts(tmp_path):
    receipts = [_passing_receipt(gate, i) for i, gate in enumerate(GATES[:-1])]
    status = _forged_status(receipts=receipts)
    with pytest.raises(ValueError, match="one latest receipt per required gate"):
        build_shadow_promotion_event(_candidate(), status)


def test_promotion_event_rejects_one_independent_reviewer(tmp_path):
    receipts = [_passing_receipt(gate, i, "daedalus" if gate == "independent_verification" else None)
                for i, gate in enumerate(GATES)]
    status = _forged_status(receipts=receipts, reviewers=["daedalus"])
    with pytest.raises(ValueError, match="independent reviewers"):
        build_shadow_promotion_event(_candidate(), status)


def test_promotion_event_rejects_missing_second_independent_receipt(tmp_path):
    receipts = [_passing_receipt(gate, i) for i, gate in enumerate(GATES)]
    status = _forged_status(receipts=receipts, reviewers=["daedalus", "aegis"],
                            independent_receipts=[_passing_receipt("independent_verification", 200, "aegis")])
    with pytest.raises(ValueError, match="independent receipt evidence"):
        build_shadow_promotion_event(_candidate(), status)


def test_promotion_event_rejects_duplicate_receipt_ids_across_gates(tmp_path):
    receipts = [_passing_receipt(gate, i) for i, gate in enumerate(GATES)]
    receipts[1]["receipt_id"] = receipts[0]["receipt_id"]
    status = _forged_status(receipts=receipts)
    with pytest.raises(ValueError, match="unique across gates"):
        build_shadow_promotion_event(_candidate(), status)


def test_promotion_event_rejects_a_missing_required_gate_set(tmp_path):
    status = _full_store(tmp_path)
    status.pop("required_gates")
    with pytest.raises(ValueError, match="required_gates"):
        build_shadow_promotion_event(_candidate(), status)


def test_promotion_event_rejects_a_self_declared_small_gate_set(tmp_path):
    status = _full_store(tmp_path)
    status["required_gates"] = ["causal_time"]
    status["validation"] = {"causal_time": True}
    status["latest_gate_receipts"] = [_passing_receipt("causal_time", 0)]
    status["receipt_count"] = 1
    with pytest.raises(ValueError, match="canonical candidate gate set"):
        build_shadow_promotion_event(_candidate(), status)
