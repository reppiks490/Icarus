"""Persistent attempt ledger and the fail-closed multiple-testing gate."""
from __future__ import annotations

import json

import pytest

from icarus_engine.qualification.attempts import (
    LEDGER_RELATIVE,
    AttemptLedgerError,
    load_attempts,
    multiple_testing_gate,
    record_attempt,
)

# Three genuinely different track records: A is the edge, B is noise, C loses.
_A = [0.01, 0.012, -0.002, 0.008] * 12
_B = [0.004, -0.003, 0.002, -0.001] * 12
_C = [-0.004, 0.001, -0.006, 0.002] * 12


def _file(base):
    return base / LEDGER_RELATIVE


def test_record_is_idempotent_and_chain_verified(tmp_path):
    first = record_attempt(tmp_path, hypothesis_id="S3-A-001", family="S3-A", returns=_A,
                            market="NQ", recorded_at="2026-11-01T00:00:00Z")
    second = record_attempt(tmp_path, hypothesis_id="S3-A-001", family="S3-A", returns=_A,
                            market="NQ", recorded_at="2026-11-02T00:00:00Z")
    assert first["created"] is True and second["created"] is False
    assert first["attempt"]["attempt_id"] == second["attempt"]["attempt_id"]
    assert len(_file(tmp_path).read_text().strip().splitlines()) == 1

    third = record_attempt(tmp_path, hypothesis_id="S3-A-002", family="S3-A", returns=_B,
                           market="NQ", recorded_at="2026-11-03T00:00:00Z")
    assert third["created"] is True and third["attempts"] == 2
    loaded = load_attempts(tmp_path)
    assert loaded["chain_ok"] is True and loaded["broken_at"] is None
    assert [row["hypothesis_id"] for row in loaded["attempts"]] == ["S3-A-001", "S3-A-002"]


def test_edited_row_breaks_the_chain_and_blocks_appends(tmp_path):
    record_attempt(tmp_path, hypothesis_id="S3-A-001", family="S3-A", returns=_A,
                   recorded_at="2026-11-01T00:00:00Z")
    record_attempt(tmp_path, hypothesis_id="S3-A-002", family="S3-A", returns=_B,
                   recorded_at="2026-11-02T00:00:00Z")
    rows = [json.loads(line) for line in _file(tmp_path).read_text().splitlines()]
    rows[0]["sharpe_per_period"] = 999.0
    _file(tmp_path).write_text("\n".join(json.dumps(row, sort_keys=True) for row in rows) + "\n")

    loaded = load_attempts(tmp_path)
    assert loaded["chain_ok"] is False and loaded["broken_at"] == 0
    with pytest.raises(AttemptLedgerError, match="chain is broken"):
        record_attempt(tmp_path, hypothesis_id="S3-A-003", family="S3-A", returns=_C,
                       recorded_at="2026-11-03T00:00:00Z")


def test_gate_counts_the_whole_family_and_reports_all_evidence(tmp_path):
    record_attempt(tmp_path, hypothesis_id="S3-B-001", family="S3-B", returns=_B,
                   recorded_at="2026-11-01T00:00:00Z")
    record_attempt(tmp_path, hypothesis_id="S3-B-002", family="S3-B", returns=_C,
                   recorded_at="2026-11-02T00:00:00Z")
    result = multiple_testing_gate(
        tmp_path, hypothesis_id="S3-B-003", family="S3-B", returns=_A,
        trial_returns=[_B, _C, _A], min_dsr=0.5, max_pbo=0.6,
        partitions=6, n_boot=200, seed=7, recorded_at="2026-11-03T00:00:00Z",
    )
    assert result["eligible_for_research_influence"] is True
    assert result["checks"] == {
        "at_least_two_family_trials": True,
        "dsr_at_least_min": True,
        "pbo_at_most_max": True,
        "bootstrap_defined": True,
    }
    evidence = result["evidence"]
    assert evidence["family_trials"] == 3 and evidence["ledger_trials"] == 3
    assert evidence["deflated_sharpe"]["trials"] == 3
    assert 0.0 <= evidence["pbo"]["pbo"] <= 1.0
    assert evidence["bootstrap"]["seed"] == 7
    assert result["execution_authorized"] is False
    assert result["production_decision_authorized"] is False
    # Re-running the same candidate is idempotent, not a second trial.
    again = multiple_testing_gate(
        tmp_path, hypothesis_id="S3-B-003", family="S3-B", returns=_A,
        trial_returns=[_B, _C, _A], min_dsr=0.5, max_pbo=0.6,
        partitions=6, n_boot=200, seed=7, recorded_at="2026-11-04T00:00:00Z",
    )
    assert again["evidence"]["candidate_recorded"] is False
    assert again["evidence"]["family_trials"] == 3


def test_gate_fails_closed_without_selection_context_or_ranking_evidence(tmp_path):
    lonely = multiple_testing_gate(
        tmp_path, hypothesis_id="S3-C-001", family="S3-C", returns=_A,
        min_dsr=0.0, n_boot=200, recorded_at="2026-11-01T00:00:00Z",
    )
    assert lonely["eligible_for_research_influence"] is False
    assert lonely["checks"]["at_least_two_family_trials"] is False
    assert lonely["checks"]["pbo_at_most_max"] is False
    assert "trial_returns" in lonely["evidence"]["pbo_error"]


def test_gate_rejects_a_matrix_that_is_not_the_recorded_family(tmp_path):
    record_attempt(tmp_path, hypothesis_id="S3-D-001", family="S3-D", returns=_B,
                   recorded_at="2026-11-01T00:00:00Z")
    with pytest.raises(AttemptLedgerError, match="does not match the recorded track record"):
        multiple_testing_gate(
            tmp_path, hypothesis_id="S3-D-002", family="S3-D", returns=_A,
            trial_returns=[_C, _A], partitions=4, n_boot=200,
            recorded_at="2026-11-02T00:00:00Z",
        )
    with pytest.raises(AttemptLedgerError, match="records"):
        multiple_testing_gate(
            tmp_path, hypothesis_id="S3-D-003", family="S3-D", returns=_A,
            trial_returns=[_A], partitions=4, n_boot=200,
            recorded_at="2026-11-03T00:00:00Z",
        )


def test_rejected_matrix_leaves_the_recorded_universe_unchanged(tmp_path):
    record_attempt(tmp_path, hypothesis_id="S3-G-001", family="S3-G", returns=_B,
                   recorded_at="2026-11-01T00:00:00Z")
    before = _file(tmp_path).read_bytes()
    with pytest.raises(AttemptLedgerError, match="series"):
        multiple_testing_gate(
            tmp_path, hypothesis_id="S3-G-002", family="S3-G", returns=_A,
            trial_returns=[_A], partitions=6, n_boot=200,
            recorded_at="2026-11-02T00:00:00Z",
        )
    assert _file(tmp_path).read_bytes() == before
    assert [row["hypothesis_id"] for row in load_attempts(tmp_path)["attempts"]] == ["S3-G-001"]


def test_invalid_attempts_and_future_timestamps_are_refused(tmp_path):
    with pytest.raises(AttemptLedgerError, match="future"):
        record_attempt(tmp_path, hypothesis_id="S3-E-001", family="S3-E", returns=_A,
                       recorded_at="2999-01-01T00:00:00Z")
    with pytest.raises(AttemptLedgerError, match="numeric"):
        record_attempt(tmp_path, hypothesis_id="S3-E-002", family="S3-E", returns=["a", "b"],
                       recorded_at="2026-11-01T00:00:00Z")
    with pytest.raises(AttemptLedgerError, match="zero variance"):
        record_attempt(tmp_path, hypothesis_id="S3-E-003", family="S3-E", returns=[0.01] * 10,
                       recorded_at="2026-11-01T00:00:00Z")
    with pytest.raises(AttemptLedgerError, match="family is required"):
        record_attempt(tmp_path, hypothesis_id="S3-E-004", family=" ", returns=_A,
                       recorded_at="2026-11-01T00:00:00Z")
    assert not _file(tmp_path).exists()


def test_cli_records_and_reports_gate_exit_codes(tmp_path):
    from icarus_engine.cli import main

    returns = tmp_path / "returns.json"
    returns.write_text(json.dumps(_A))
    base = str(tmp_path / "research")
    common = ["research-gate", "--hypothesis-id", "S3-F-001", "--family", "S3-F",
              "--returns", str(returns), "--base-dir", base, "--n-boot", "200"]
    assert main([*common, "--min-dsr", "0.0"]) == 1          # one trial: no selection context
    assert (tmp_path / "research" / LEDGER_RELATIVE).exists()

    record_attempt(base, hypothesis_id="S3-F-002", family="S3-F", returns=_B,
                   recorded_at="2026-11-01T00:00:00Z")
    record_attempt(base, hypothesis_id="S3-F-003", family="S3-F", returns=_C,
                   recorded_at="2026-11-02T00:00:00Z")
    trials = tmp_path / "trials.json"
    trials.write_text(json.dumps([_A, _B, _C]))
    assert main([*common, "--min-dsr", "0.5", "--max-pbo", "0.6", "--partitions", "6",
                 "--trial-returns", str(trials)]) == 0

    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"not": "a list"}))
    assert main([*common[:5], "--returns", str(bad), "--base-dir", base]) == 2
    meta = tmp_path / "meta.json"
    meta.write_text(json.dumps({"unknown_field": 1}))
    assert main([*common, "--meta", str(meta)]) == 2


def test_reusing_a_hypothesis_id_with_new_metadata_is_refused(tmp_path):
    record_attempt(tmp_path, hypothesis_id="S3-H-001", family="S3-H", returns=_A,
                   market="NQ", recorded_at="2026-11-01T00:00:00Z")
    before = _file(tmp_path).read_bytes()
    with pytest.raises(AttemptLedgerError, match="new attempt id"):
        record_attempt(tmp_path, hypothesis_id="S3-H-001", family="S3-H", returns=_A,
                       market="ES", recorded_at="2026-11-02T00:00:00Z")
    assert _file(tmp_path).read_bytes() == before


def test_last_row_tamper_is_detected_by_the_row_seal(tmp_path):
    record_attempt(tmp_path, hypothesis_id="S3-I-001", family="S3-I", returns=_A,
                   recorded_at="2026-11-01T00:00:00Z")
    record_attempt(tmp_path, hypothesis_id="S3-I-002", family="S3-I", returns=_B,
                   recorded_at="2026-11-02T00:00:00Z")
    rows = [json.loads(line) for line in _file(tmp_path).read_text().splitlines()]
    rows[-1]["recorded_at"] = "2030-01-01T00:00:00Z"
    _file(tmp_path).write_text("\n".join(json.dumps(row, sort_keys=True) for row in rows) + "\n")
    loaded = load_attempts(tmp_path)
    assert loaded["chain_ok"] is False and loaded["broken_at"] == 1
    with pytest.raises(AttemptLedgerError, match="chain is broken"):
        record_attempt(tmp_path, hypothesis_id="S3-I-003", family="S3-I", returns=_C,
                       recorded_at="2026-11-03T00:00:00Z")


def test_malformed_ledger_line_is_reported_not_raised(tmp_path):
    record_attempt(tmp_path, hypothesis_id="S3-J-001", family="S3-J", returns=_A,
                   recorded_at="2026-11-01T00:00:00Z")
    with open(_file(tmp_path), "a", encoding="utf-8") as handle:
        handle.write("not json\n")
    loaded = load_attempts(tmp_path)
    assert loaded["chain_ok"] is False and loaded["attempts"] == []
    assert "not JSON" in loaded["error"]


def test_concurrent_appends_keep_a_single_intact_chain(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    def work(index):
        series = [value + index * 0.0001 for value in _A]
        return record_attempt(tmp_path, hypothesis_id=f"S3-K-{index:03d}", family="S3-K",
                              returns=series, recorded_at="2026-11-01T00:00:00Z")

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(work, range(12)))
    assert all(result["created"] for result in results)
    loaded = load_attempts(tmp_path)
    assert loaded["chain_ok"] is True
    assert len(loaded["attempts"]) == 12
    assert len({row["attempt_id"] for row in loaded["attempts"]}) == 12


def test_identity_and_family_are_case_insensitive(tmp_path):
    first = record_attempt(tmp_path, hypothesis_id="S3-L-001", family="s3-l", returns=_A,
                           recorded_at="2026-11-01T00:00:00Z")
    again = record_attempt(tmp_path, hypothesis_id="s3-l-001", family="S3-L", returns=_A,
                           recorded_at="2026-11-02T00:00:00Z")
    assert again["created"] is False
    assert first["attempt"]["attempt_id"] == again["attempt"]["attempt_id"]
    loaded = load_attempts(tmp_path)
    assert [row["hypothesis_id"] for row in loaded["attempts"]] == ["S3-L-001"]
    assert loaded["attempts"][0]["family"] == "S3-L"

    record_attempt(tmp_path, hypothesis_id="S3-L-002", family="s3-l", returns=_B,
                   recorded_at="2026-11-03T00:00:00Z")
    auto = multiple_testing_gate(
        tmp_path, hypothesis_id="s3-l-002", family="S3-L", returns=_B,
        min_dsr=0.0, n_boot=200, recorded_at="2026-11-04T00:00:00Z",
    )
    assert auto["evidence"]["family_trials"] == 2          # one universe, not two
    assert auto["thresholds"]["partitions"] == 16         # auto: 48 observations
    eligible = multiple_testing_gate(
        tmp_path, hypothesis_id="S3-L-003", family="s3-l", returns=_A,
        trial_returns=[_A, _B, _A], min_dsr=0.5, max_pbo=0.6, partitions=6,
        n_boot=200, recorded_at="2026-11-05T00:00:00Z",
    )
    assert eligible["evidence"]["family_trials"] == 3
    assert eligible["eligible_for_research_influence"] is True


def _bound_family(tmp_path, *, candidate_id="nq-trend-v1", repo="reppiks490/Icarus", commit="a" * 40):
    record_attempt(tmp_path, hypothesis_id="S3-M-001", family="S3-M", returns=_B,
                   recorded_at="2026-11-01T00:00:00Z")
    record_attempt(tmp_path, hypothesis_id="S3-M-002", family="S3-M", returns=_C,
                   recorded_at="2026-11-02T00:00:00Z")
    return multiple_testing_gate(
        tmp_path, hypothesis_id="S3-M-003", family="S3-M", returns=_A,
        trial_returns=[_B, _C, _A], min_dsr=0.5, max_pbo=0.6, partitions=6,
        n_boot=200, recorded_at="2026-11-03T00:00:00Z",
        candidate_id=candidate_id, candidate_source_repo=repo, candidate_source_commit=commit,
    )


def test_bound_gate_result_is_sealed_and_verifiable(tmp_path):
    from icarus_engine.qualification.attempts import load_gate_receipts, verify_gate_receipt

    result = _bound_family(tmp_path)
    assert result["eligible_for_research_influence"] is True
    assert result["candidate"]["candidate_id"] == "nq-trend-v1"
    receipt = verify_gate_receipt(
        tmp_path, result["receipt_sha256"], candidate_id="nq-trend-v1",
        candidate_source_repo="reppiks490/Icarus", candidate_source_commit="a" * 40,
    )
    assert receipt["result"]["receipt_sha256"] == result["receipt_sha256"]
    loaded = load_gate_receipts(tmp_path)
    assert loaded["chain_ok"] is True and len(loaded["receipts"]) == 1

    with pytest.raises(AttemptLedgerError, match="no sealed"):
        verify_gate_receipt(
            tmp_path, result["receipt_sha256"], candidate_id="nq-trend-v1",
            candidate_source_repo="reppiks490/Icarus", candidate_source_commit="b" * 40,
        )
    record_attempt(tmp_path, hypothesis_id="S3-M-004", family="S3-M", returns=_B,
                   recorded_at="2026-11-05T00:00:00Z")
    with pytest.raises(AttemptLedgerError, match="changed"):
        verify_gate_receipt(
            tmp_path, result["receipt_sha256"], candidate_id="nq-trend-v1",
            candidate_source_repo="reppiks490/Icarus", candidate_source_commit="a" * 40,
        )


def test_tampered_gate_receipt_is_not_usable(tmp_path):
    from icarus_engine.qualification.attempts import GATE_RECEIPT_RELATIVE, verify_gate_receipt

    result = _bound_family(tmp_path)
    path = tmp_path / GATE_RECEIPT_RELATIVE
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    rows[0]["result"]["checks"]["pbo_at_most_max"] = False
    path.write_text("\n".join(json.dumps(row, sort_keys=True) for row in rows) + "\n")
    with pytest.raises(AttemptLedgerError):
        verify_gate_receipt(
            tmp_path, result["receipt_sha256"], candidate_id="nq-trend-v1",
            candidate_source_repo="reppiks490/Icarus", candidate_source_commit="a" * 40,
        )


def test_candidate_binding_requires_all_three_fields(tmp_path):
    with pytest.raises(AttemptLedgerError, match="supplied together"):
        multiple_testing_gate(
            tmp_path, hypothesis_id="S3-N-001", family="S3-N", returns=_A,
            candidate_id="nq-trend-v1",
        )
    with pytest.raises(AttemptLedgerError, match="Git SHA"):
        multiple_testing_gate(
            tmp_path, hypothesis_id="S3-N-001", family="S3-N", returns=_A,
            candidate_id="nq-trend-v1", candidate_source_repo="reppiks490/Icarus",
            candidate_source_commit="xyz",
        )


def test_cli_binds_a_gate_receipt_to_a_candidate(tmp_path):
    from icarus_engine.cli import main
    from icarus_engine.qualification.attempts import GATE_RECEIPT_RELATIVE

    base = tmp_path / "research"
    record_attempt(base, hypothesis_id="S3-O-001", family="S3-O", returns=_B,
                   recorded_at="2026-11-01T00:00:00Z")
    record_attempt(base, hypothesis_id="S3-O-002", family="S3-O", returns=_C,
                   recorded_at="2026-11-02T00:00:00Z")
    returns = tmp_path / "returns.json"
    returns.write_text(json.dumps(_A))
    trials = tmp_path / "trials.json"
    trials.write_text(json.dumps([_B, _C, _A]))
    code = main([
        "research-gate", "--hypothesis-id", "S3-O-003", "--family", "S3-O",
        "--returns", str(returns), "--trial-returns", str(trials),
        "--base-dir", str(base), "--n-boot", "200", "--partitions", "6",
        "--min-dsr", "0.5", "--max-pbo", "0.6",
        "--candidate-id", "nq-trend-v1",
        "--candidate-source-repo", "reppiks490/Icarus",
        "--candidate-source-commit", "a" * 40,
    ])
    assert code == 0
    receipts = [json.loads(line) for line in (base / GATE_RECEIPT_RELATIVE).read_text().splitlines()]
    assert len(receipts) == 1
    assert receipts[0]["result"]["candidate"]["candidate_id"] == "nq-trend-v1"
