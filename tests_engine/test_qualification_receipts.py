from __future__ import annotations

from datetime import datetime, timedelta, timezone
import shutil

import pytest

from icarus_engine.qualification_receipts import QualificationReceiptStore


GATES = ("causal_time", "provenance", "independent_verification")


def _time(i=0):
    return (datetime.now(timezone.utc) - timedelta(minutes=5) + timedelta(seconds=i)).isoformat().replace("+00:00", "Z")


def _receipt(gate, *, passed=True, verifier_commit="b"*40, i=0):
    return {
        "candidate_id": "nq-trend-v1",
        "candidate_source_repo": "reppiks490/Icarus",
        "candidate_source_commit": "a" * 40,
        "gate": gate,
        "passed": passed,
        "verifier_id": "daedalus",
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


def test_all_required_gates_produce_qualified_shadow_readiness_only(tmp_path):
    store = QualificationReceiptStore(tmp_path, GATES)
    store.record(_receipt("causal_time", i=0))
    store.record(_receipt("provenance", i=1))
    store.record(_receipt("independent_verification", i=2))
    state = store.candidate_status("nq-trend-v1", "reppiks490/Icarus", "a"*40)
    assert state["qualification_ready"] is True
    assert state["recommended_stage"] == "qualified_shadow"
    assert state["blockers"] == []
    assert state["execution_authorized"] is False
    assert state["production_decision_authorized"] is False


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


def test_receipt_store_closes_sqlite_handles_before_directory_removal(tmp_path):
    store = QualificationReceiptStore(tmp_path, GATES)
    store.snapshot()
    shutil.rmtree(tmp_path)


_RETURNS = [0.01, 0.012, -0.002, 0.008] * 12
_NOISE = [0.004, -0.003, 0.002, -0.001] * 12
_LOSING = [-0.004, 0.001, -0.006, 0.002] * 12


def _bound_gate(tmp_path, *, candidate_commit="a" * 40, min_dsr=0.5):
    from icarus_engine.qualification.attempts import multiple_testing_gate, record_attempt

    record_attempt(tmp_path, hypothesis_id="S3-Q-001", family="S3-Q", returns=_NOISE,
                   recorded_at="2026-11-01T00:00:00Z")
    record_attempt(tmp_path, hypothesis_id="S3-Q-002", family="S3-Q", returns=_LOSING,
                   recorded_at="2026-11-02T00:00:00Z")
    return multiple_testing_gate(
        tmp_path, hypothesis_id="S3-Q-003", family="S3-Q", returns=_RETURNS,
        trial_returns=[_NOISE, _LOSING, _RETURNS], min_dsr=min_dsr, max_pbo=0.6,
        partitions=6, n_boot=200, recorded_at="2026-11-03T00:00:00Z",
        candidate_id="nq-trend-v1", candidate_source_repo="reppiks490/Icarus",
        candidate_source_commit=candidate_commit,
    )


def _gate_body(gate_sha, *, candidate_commit="a" * 40):
    body = _receipt("multiple_testing")
    body["candidate_source_commit"] = candidate_commit
    body["observed_at"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    body["evidence_hash"] = gate_sha
    return body


def test_passing_multiple_testing_receipt_requires_a_backed_gate(tmp_path):
    store = QualificationReceiptStore(tmp_path, ("multiple_testing",))
    with pytest.raises(ValueError, match="no sealed"):
        store.record(_receipt("multiple_testing"))

    gate = _bound_gate(tmp_path)
    assert gate["eligible_for_research_influence"] is True
    body = _gate_body(gate["receipt_sha256"])
    recorded = store.record(body)
    assert recorded["idempotent"] is False
    state = store.candidate_status("nq-trend-v1", "reppiks490/Icarus", "a" * 40)
    assert state["qualification_ready"] is True


def test_multiple_testing_receipt_rejects_a_gate_bound_to_another_revision(tmp_path):
    gate = _bound_gate(tmp_path)
    store = QualificationReceiptStore(tmp_path, ("multiple_testing",))
    body = _gate_body(gate["receipt_sha256"], candidate_commit="c" * 40)
    with pytest.raises(ValueError, match="no sealed"):
        store.record(body)


def test_multiple_testing_receipt_rejects_an_ineligible_gate(tmp_path):
    gate = _bound_gate(tmp_path, min_dsr=1.0)
    assert gate["eligible_for_research_influence"] is False
    store = QualificationReceiptStore(tmp_path, ("multiple_testing",))
    body = _gate_body(gate["receipt_sha256"])
    with pytest.raises(ValueError, match="did not pass"):
        store.record(body)


def test_multiple_testing_receipt_goes_stale_when_the_family_grows(tmp_path):
    from icarus_engine.qualification.attempts import record_attempt

    gate = _bound_gate(tmp_path)
    record_attempt(tmp_path, hypothesis_id="S3-Q-004", family="S3-Q", returns=_NOISE,
                   recorded_at="2026-11-05T00:00:00Z")
    store = QualificationReceiptStore(tmp_path, ("multiple_testing",))
    body = _gate_body(gate["receipt_sha256"])
    with pytest.raises(ValueError, match="changed"):
        store.record(body)


def test_recorded_receipt_becomes_not_ready_when_the_family_grows(tmp_path):
    from icarus_engine.qualification.attempts import record_attempt

    gate = _bound_gate(tmp_path)
    store = QualificationReceiptStore(tmp_path, ("multiple_testing",))
    body = _gate_body(gate["receipt_sha256"])
    store.record(body)
    assert store.candidate_status("nq-trend-v1", "reppiks490/Icarus", "a" * 40)["qualification_ready"] is True

    record_attempt(tmp_path, hypothesis_id="S3-Q-009", family="S3-Q", returns=_NOISE,
                   recorded_at="2026-11-06T00:00:00Z")
    status = store.candidate_status("nq-trend-v1", "reppiks490/Icarus", "a" * 40)
    assert status["qualification_ready"] is False
    assert status["validation"]["multiple_testing"] is False
    assert any("not current" in item for item in status["blockers"])


def test_multiple_testing_receipt_cannot_predate_its_gate_evidence(tmp_path):
    gate = _bound_gate(tmp_path)
    body = _gate_body(gate["receipt_sha256"])
    body["observed_at"] = (
        datetime.now(timezone.utc) - timedelta(days=1)
    ).isoformat().replace("+00:00", "Z")
    store = QualificationReceiptStore(tmp_path, ("multiple_testing",))
    with pytest.raises(ValueError, match="before the gate"):
        store.record(body)


def test_unreadable_gate_receipt_storage_fails_closed_without_raising(tmp_path):
    from icarus_engine.qualification.attempts import load_gate_receipts

    gate = _bound_gate(tmp_path)
    store = QualificationReceiptStore(tmp_path, ("multiple_testing",))
    body = _gate_body(gate["receipt_sha256"])
    store.record(body)

    path = tmp_path / "audit" / "research_gate_receipts.jsonl"
    path.unlink()
    path.mkdir()
    assert load_gate_receipts(tmp_path)["chain_ok"] is False

    with pytest.raises(ValueError, match="unreadable"):
        store.record(body)
    status = store.candidate_status("nq-trend-v1", "reppiks490/Icarus", "a" * 40)
    assert status["qualification_ready"] is False
    assert any("not current" in item for item in status["blockers"])


def test_damaged_attempt_ledger_blocks_readiness_without_raising(tmp_path):
    from icarus_engine.qualification.attempts import load_attempts

    gate = _bound_gate(tmp_path)
    store = QualificationReceiptStore(tmp_path, ("multiple_testing",))
    body = _gate_body(gate["receipt_sha256"])
    store.record(body)

    ledger = tmp_path / "audit" / "research_attempts.jsonl"
    ledger.unlink()
    ledger.mkdir()
    loaded = load_attempts(tmp_path)
    assert loaded["chain_ok"] is False and "unreadable" in loaded["error"]

    with pytest.raises(ValueError, match="damaged"):
        store.record(body)
    status = store.candidate_status("nq-trend-v1", "reppiks490/Icarus", "a" * 40)
    assert status["qualification_ready"] is False
    assert any("not current" in item for item in status["blockers"])


def test_promotion_event_carries_the_recorded_gate_policy(tmp_path):
    from icarus_engine.qualification_receipts import build_shadow_promotion_event

    gate = _bound_gate(tmp_path)
    store = QualificationReceiptStore(tmp_path, ("multiple_testing",))
    body = _gate_body(gate["receipt_sha256"])
    recorded = store.record(body)
    assert recorded["multiple_testing_evidence"]["thresholds"]["max_pbo"] == 0.6

    status = store.candidate_status("nq-trend-v1", "reppiks490/Icarus", "a" * 40)
    assert status["qualification_ready"] is True
    assert status["multiple_testing_evidence"]["thresholds"]["min_dsr"] == 0.5
    candidate = {
        "candidate_id": "nq-trend-v1",
        "source_repo": "reppiks490/Icarus",
        "source_commit": "a" * 40,
        "stage": "validated",
        "regimes": ["TREND"],
        "metrics": {"validation_score": 0.9},
    }
    event = build_shadow_promotion_event(candidate, status, base_dir=tmp_path)
    policy = event["details"]["multiple_testing_evidence"]
    assert policy["thresholds"] == {"min_dsr": 0.5, "max_pbo": 0.6, "partitions": 6}
    assert policy["receipt_sha256"] == gate["receipt_sha256"]
    assert event["execution_authorized"] is False


def test_promotion_event_rejects_a_policy_that_is_not_the_sealed_receipt(tmp_path):
    import copy
    from icarus_engine.qualification_receipts import build_shadow_promotion_event

    gate = _bound_gate(tmp_path)
    store = QualificationReceiptStore(tmp_path, ("multiple_testing",))
    store.record(_gate_body(gate["receipt_sha256"]))
    status = store.candidate_status("nq-trend-v1", "reppiks490/Icarus", "a" * 40)
    candidate = {
        "candidate_id": "nq-trend-v1",
        "source_repo": "reppiks490/Icarus",
        "source_commit": "a" * 40,
        "stage": "validated",
        "regimes": ["TREND"],
        "metrics": {"validation_score": 0.9},
    }
    event = build_shadow_promotion_event(candidate, status, base_dir=tmp_path)
    assert event["details"]["multiple_testing_evidence"]["bootstrap"] == {"n_boot": 200, "seed": 0}

    forged = copy.deepcopy(status)
    forged["multiple_testing_evidence"]["receipt_sha256"] = "3" * 64
    with pytest.raises(ValueError, match="digest"):
        build_shadow_promotion_event(candidate, forged, base_dir=tmp_path)

    forged = copy.deepcopy(status)
    forged["multiple_testing_evidence"]["thresholds"]["min_dsr"] = 0.0
    with pytest.raises(ValueError, match="thresholds"):
        build_shadow_promotion_event(candidate, forged, base_dir=tmp_path)

    forged = copy.deepcopy(status)
    forged["multiple_testing_evidence"]["sealed_result"]["checks"]["pbo_at_most_max"] = False
    with pytest.raises(ValueError, match="receipt digest"):
        build_shadow_promotion_event(candidate, forged, base_dir=tmp_path)

    forged = copy.deepcopy(status)
    forged["multiple_testing_evidence"] = None
    with pytest.raises(ValueError, match="sealed policy"):
        build_shadow_promotion_event(candidate, forged, base_dir=tmp_path)


def test_promotion_event_verifies_the_cited_receipt_from_storage(tmp_path):
    import copy
    from icarus_engine.qualification.attempts import _result_digest
    from icarus_engine.qualification_receipts import build_shadow_promotion_event

    gate = _bound_gate(tmp_path)
    store = QualificationReceiptStore(tmp_path, ("multiple_testing",))
    store.record(_gate_body(gate["receipt_sha256"]))
    status = store.candidate_status("nq-trend-v1", "reppiks490/Icarus", "a" * 40)
    candidate = {
        "candidate_id": "nq-trend-v1",
        "source_repo": "reppiks490/Icarus",
        "source_commit": "a" * 40,
        "stage": "validated",
        "regimes": ["TREND"],
        "metrics": {"validation_score": 0.9},
    }
    with pytest.raises(ValueError, match="requires base_dir"):
        build_shadow_promotion_event(candidate, status)

    forged = copy.deepcopy(status)
    policy = forged["multiple_testing_evidence"]
    sealed = policy["sealed_result"]
    sealed["thresholds"]["min_dsr"] = 0.0
    sealed["receipt_sha256"] = _result_digest(sealed)
    policy["receipt_sha256"] = sealed["receipt_sha256"]
    policy["thresholds"] = dict(sealed["thresholds"])
    for row in forged["latest_gate_receipts"]:
        if row.get("gate") == "multiple_testing":
            row["evidence_hash"] = sealed["receipt_sha256"]
    with pytest.raises(ValueError, match="no sealed"):
        build_shadow_promotion_event(candidate, forged, base_dir=tmp_path)


def test_sealed_policy_semantics_reject_out_of_range_and_authority(tmp_path):
    import copy
    from icarus_engine.qualification.attempts import _result_digest, load_gate_receipts
    from icarus_engine.qualification_receipts import _policy_from_sealed_result

    _bound_gate(tmp_path)
    receipt = load_gate_receipts(tmp_path)["receipts"][0]
    result = receipt["result"]

    def resigned(mutate):
        forged = copy.deepcopy(result)
        mutate(forged)
        forged["receipt_sha256"] = _result_digest(forged)
        return forged

    cases = (
        (lambda r: r["thresholds"].__setitem__("min_dsr", 99.0), "thresholds"),
        (lambda r: r["thresholds"].__setitem__("max_pbo", -1.0), "thresholds"),
        (lambda r: r["evidence"]["bootstrap"].__setitem__("n_boot", -5), "bootstrap"),
        (lambda r: r.__setitem__("broker_authority", True), "authority"),
        (lambda r: r["checks"].__setitem__("extra_check", True), "checks"),
    )
    for mutate, message in cases:
        with pytest.raises(ValueError, match=message):
            _policy_from_sealed_result(resigned(mutate), receipt["recorded_at"])
