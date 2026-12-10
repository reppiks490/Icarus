"""Real stage execution, retained evidence and failure-boundary regressions."""
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import subprocess

import pytest

from icarus_engine.ascendancy.aura_stage_worker import AuraStageWorker, implementation_hash
from icarus_engine.ascendancy.aura_worker import canonical, digest
from icarus_engine.ascendancy.aura_worker_adapter import AuraScientificWorker
from icarus_engine.ascendancy.evaluator import EvaluatorCascade
from icarus_engine.ascendancy.foundry import normalize_candidate
from icarus_engine.ascendancy.native_validation import NativeContractValidator
from tests_engine.test_aura_replay_worker import replay_payload
from tests_engine.test_native_validation import source_checkout

STAGE = "LOW_FIDELITY_REPLAY"


def setup_replay(tmp_path, source_checkout, *, smoke=True, **kwargs):
    source, commit = source_checkout
    payload = replay_payload()
    body = deepcopy(payload["candidate"])
    body.update(source_commit=commit)
    candidate = normalize_candidate(body)
    data = tmp_path / "data"
    data.mkdir()
    registry = {}
    for role, enrollment in payload["manifest"]["registrations"].items():
        registry[enrollment["dataset_id"]] = enrollment["registration"]
        (data / enrollment["registration"]["relative_path"]).write_text(payload["artifact_json"][role])
    evaluator = EvaluatorCascade(tmp_path)
    evaluator.register_candidate(candidate)
    validator = NativeContractValidator(tmp_path, evaluator=evaluator, checkout_root=source)
    validator.run_once()
    assert evaluator.candidate(candidate["candidate_id"])["next_stage"] == "SMOKE_NULLS"
    if smoke:
        scientific = AuraScientificWorker(tmp_path, evaluator=evaluator, data_root=data, dataset_allowlist=registry)
        assert scientific.run_candidate(candidate["candidate_id"])["run"]["outcome"] == "PASS"
    worker = AuraStageWorker(tmp_path, evaluator=evaluator, data_root=data, dataset_allowlist=registry, **kwargs)
    return worker, evaluator, candidate, data, registry


def test_actual_native_replay_receipt_then_source_free_exact_retry(tmp_path, source_checkout):
    worker, evaluator, candidate, data, registry = setup_replay(tmp_path, source_checkout)
    first = worker.run_candidate(candidate["candidate_id"], stage=STAGE)
    assert first["submitted"] is True
    assert first["run"]["submission_state"] == "SUBMITTED"
    assert first["run"]["outcome"] == "PASS"
    measured = first["run"]["measurement_report"]
    assert measured["native_replays_started"] == measured["native_replays_completed"] == 8
    assert measured["metrics"]["candidate_net_profit"] == 304
    assert first["candidate"]["next_stage"] == "ABLATION"
    assert first["candidate"]["resource_used"]["evaluations"] == 3
    for path in data.iterdir():
        path.unlink()
    data.rmdir()
    before = evaluator.snapshot()
    # Retry deliberately needs neither an existing data root nor a fresh registry.
    retry = AuraStageWorker(tmp_path, evaluator=evaluator, data_root=data, dataset_allowlist={})
    again = retry.run_candidate(candidate["candidate_id"], stage=STAGE)
    assert again["idempotent"] is True and again["submitted"] is False
    assert again["run"]["measurement_report"] == measured
    assert evaluator.snapshot() == before


def test_native_stage_cannot_skip_smoke_or_use_manually_faked_pass(tmp_path, source_checkout):
    worker, evaluator, candidate, data, registry = setup_replay(tmp_path, source_checkout, smoke=False)
    with pytest.raises(ValueError, match="stage"):
        worker.run_candidate(candidate["candidate_id"], stage=STAGE)
    from tests_engine.test_ascendancy_evaluator import _receipt
    evaluator.record(_receipt(candidate, "SMOKE_NULLS"))
    result = worker.run_candidate(candidate["candidate_id"], stage=STAGE)
    assert result["run"]["state"] == "blocked"
    assert result["run"]["outcome"] is None
    assert result["run"]["measurement_report"] is None
    assert result["run"]["resource_usage"]["evaluations"] == 0
    assert "retained" in result["run"]["error"]["message"]


def test_commit_before_ack_recovers_identical_receipt_without_second_execution(tmp_path, source_checkout, monkeypatch):
    worker, evaluator, candidate, _, _ = setup_replay(tmp_path, source_checkout)
    real_record = evaluator.record
    def lost_ack(body):
        real_record(body)
        raise OSError("lost acknowledgement after evaluator commit")
    monkeypatch.setattr(evaluator, "record", lost_ack)
    with pytest.raises(OSError, match="lost acknowledgement"):
        worker.run_candidate(candidate["candidate_id"], stage=STAGE)
    before = evaluator.snapshot()
    monkeypatch.setattr(evaluator, "record", real_record)
    def forbidden(*args, **kwargs):
        raise AssertionError("retained pending result must not rerun native computation")
    monkeypatch.setattr(worker, "_execute", forbidden)
    result = worker.run_candidate(candidate["candidate_id"], stage=STAGE)
    assert result["idempotent"] is True
    assert result["run"]["submission_state"] == "SUBMITTED"
    assert evaluator.snapshot() == before


def test_lost_host_claim_becomes_unknown_interruption_not_rerun(tmp_path, source_checkout, monkeypatch):
    worker, evaluator, candidate, _, _ = setup_replay(tmp_path, source_checkout)
    def died(*args, **kwargs):
        raise KeyboardInterrupt("host gone before retaining child evidence")
    monkeypatch.setattr(worker, "_execute", died)
    with pytest.raises(KeyboardInterrupt):
        worker.run_candidate(candidate["candidate_id"], stage=STAGE)
    result = worker.run_candidate(candidate["candidate_id"], stage=STAGE)
    assert result["run"]["submission_state"] == "INTERRUPTED"
    assert result["run"]["measurement_report"] is None
    assert result["run"]["resource_accounting_complete"] is False
    assert result["run"]["resource_usage"]["wall_seconds"] is None
    assert evaluator.candidate(candidate["candidate_id"])["receipt_count"] == 2


def test_timeout_is_operational_inconclusive_with_known_attempt_and_unknown_native_work(tmp_path, source_checkout):
    worker, evaluator, candidate, _, _ = setup_replay(tmp_path, source_checkout, worker_timeout=.001)
    result = worker.run_candidate(candidate["candidate_id"], stage=STAGE)
    assert result["run"]["state"] in {"blocked", "interrupted"}
    assert result["run"]["outcome"] in {None, "INCONCLUSIVE"}
    assert result["run"]["measurement_report"] is None
    assert result["candidate"]["state"] != "HALTED_FAILED"
    assert result["run"]["resource_usage"]["wall_seconds"] > 0


def test_registered_byte_tamper_is_retained_preflight_refusal(tmp_path, source_checkout):
    worker, evaluator, candidate, data, _ = setup_replay(tmp_path, source_checkout)
    (data / "replay-prices-v1.json").write_text("{}")
    result = worker.run_candidate(candidate["candidate_id"], stage=STAGE)
    assert result["run"]["state"] == "blocked"
    assert result["run"]["resource_usage"]["evaluations"] == 0
    assert result["candidate"]["receipt_count"] == 2


def test_corrupt_native_prerequisite_is_retained_zero_evaluation_refusal(tmp_path, source_checkout, monkeypatch):
    worker, evaluator, candidate, data, _ = setup_replay(tmp_path, source_checkout)
    before = evaluator.candidate(candidate["candidate_id"])
    with sqlite3.connect(evaluator.path) as con:
        con.execute("UPDATE receipts SET semantic_json='{' WHERE stage='SMOKE_NULLS'")
    def forbidden(*args, **kwargs):
        raise AssertionError("corrupt prerequisites must not execute a scientific child")
    monkeypatch.setattr(worker, "_execute", forbidden)
    first = worker.run_candidate(candidate["candidate_id"], stage=STAGE)
    assert first["run"]["submission_state"] == "BLOCKED"
    assert first["run"]["outcome"] is None
    assert first["run"]["measurement_report"] is None
    assert first["run"]["resource_accounting_complete"] is True
    assert first["run"]["resource_usage"]["evaluations"] == 0
    assert first["run"]["resource_usage"]["wall_seconds"] > 0
    assert "corruption" in first["run"]["error"]["message"]
    assert first["candidate"] == before
    for path in data.iterdir():
        path.unlink()
    data.rmdir()
    again = worker.run_candidate(candidate["candidate_id"], stage=STAGE)
    assert again["idempotent"] is True
    assert again["run"] == first["run"]
    assert again["candidate"] == before
    with sqlite3.connect(evaluator.path) as con:
        assert con.execute("SELECT COUNT(*) FROM receipts").fetchone()[0] == 2


def test_os_claim_excludes_same_candidate_while_allowing_other_ids(tmp_path, source_checkout):
    worker, _, candidate, _, _ = setup_replay(tmp_path, source_checkout)
    with worker._exclusive(candidate["candidate_id"]):
        with pytest.raises(ValueError, match="active"):
            worker.run_candidate(candidate["candidate_id"], stage=STAGE)
        with worker._exclusive("f" * 64):
            pass


def test_retained_artifact_mutation_is_detected_after_trigger_bypass(tmp_path, source_checkout):
    worker, _, candidate, _, _ = setup_replay(tmp_path, source_checkout)
    worker.run_candidate(candidate["candidate_id"], stage=STAGE)
    with sqlite3.connect(worker.path) as con:
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            con.execute("UPDATE artifacts SET report_json='{}'")
        con.execute("DROP TRIGGER aura_stage_artifact_update")
        con.execute("UPDATE artifacts SET report_json='{}'")
    with pytest.raises(RuntimeError, match="integrity"):
        worker.run_candidate(candidate["candidate_id"], stage=STAGE)


def test_readonly_missing_stage_snapshot_does_not_create_any_state(tmp_path):
    before = set(tmp_path.rglob("*"))
    result = AuraStageWorker.read_snapshot(tmp_path)
    assert result["available"] is False
    assert set(tmp_path.rglob("*")) == before


def test_readonly_exact_missing_stage_does_not_create_any_state(tmp_path):
    before = set(tmp_path.rglob("*"))
    assert AuraStageWorker.read_retained_run(tmp_path, "a" * 64, stage=STAGE) is None
    with pytest.raises(ValueError, match="digest"):
        AuraStageWorker.read_retained_run(tmp_path, "invalid", stage=STAGE)
    with pytest.raises(ValueError, match="stage"):
        AuraStageWorker.read_retained_run(tmp_path, "a" * 64, stage="ARBITRARY")
    assert set(tmp_path.rglob("*")) == before


def test_readonly_exact_stage_verifies_retained_identity_without_constructor_or_inputs(tmp_path, source_checkout, monkeypatch):
    worker, evaluator, candidate, data, _ = setup_replay(tmp_path, source_checkout)
    actual = worker.run_candidate(candidate["candidate_id"], stage=STAGE)
    expected = worker.retained_run(candidate["candidate_id"], stage=STAGE)
    for path in data.iterdir():
        path.unlink()
    data.rmdir()
    def forbidden(*args, **kwargs):
        raise AssertionError("read-only identity lookup cannot initialize or execute a worker")
    monkeypatch.setattr(AuraStageWorker, "__init__", forbidden)
    monkeypatch.setattr(AuraStageWorker, "run_candidate", forbidden)
    before = evaluator.snapshot()
    retained = AuraStageWorker.read_retained_run(tmp_path, candidate["candidate_id"], stage=STAGE)
    assert retained == expected
    assert retained["run"] == actual["run"]
    assert AuraStageWorker.read_retained_run(tmp_path, "b" * 64, stage=STAGE) is None
    assert evaluator.snapshot() == before
    with sqlite3.connect(worker.path) as con:
        con.execute("DROP TRIGGER aura_stage_artifact_update")
        con.execute("UPDATE artifacts SET report_json='{}'")
    with pytest.raises(RuntimeError, match="integrity"):
        AuraStageWorker.read_retained_run(tmp_path, candidate["candidate_id"], stage=STAGE)


@pytest.mark.parametrize("limit", [True, 0, -1, 129, 1.5])
def test_readonly_stage_snapshot_refuses_invalid_limit_without_creating_state(tmp_path, limit):
    before = set(tmp_path.rglob("*"))
    with pytest.raises(ValueError, match="limit"):
        AuraStageWorker.read_snapshot(tmp_path, limit=limit)
    assert set(tmp_path.rglob("*")) == before


def test_readonly_stage_snapshot_limit_exposes_omitted_runs_without_mutation(tmp_path, source_checkout):
    worker, evaluator, candidate, data, registry = setup_replay(tmp_path, source_checkout)
    worker.run_candidate(candidate["candidate_id"], stage=STAGE)
    second = normalize_candidate({**candidate, "title": "Second bounded snapshot candidate"})
    evaluator.register_candidate(second)
    NativeContractValidator(tmp_path, evaluator=evaluator, checkout_root=source_checkout[0]).run_once()
    scientific = AuraScientificWorker(tmp_path, evaluator=evaluator, data_root=data, dataset_allowlist=registry)
    assert scientific.run_candidate(second["candidate_id"])["run"]["outcome"] == "PASS"
    worker.run_candidate(second["candidate_id"], stage=STAGE)
    with sqlite3.connect(worker.path) as con:
        before = con.execute("SELECT * FROM runs ORDER BY run_id").fetchall()
    bounded = AuraStageWorker.read_snapshot(tmp_path, limit=1)
    assert bounded["available"] is True
    assert bounded["run_count"] == 2
    assert bounded["returned_count"] == len(bounded["runs"]) == 1
    assert bounded["truncated"] is True
    assert bounded["runs"][0]["submission_state"] == "SUBMITTED"
    full = AuraStageWorker.read_snapshot(tmp_path, limit=2)
    assert full["run_count"] == full["returned_count"] == 2
    assert full["truncated"] is False
    assert {run["candidate_id"] for run in full["runs"]} == {candidate["candidate_id"], second["candidate_id"]}
    with sqlite3.connect(worker.path) as con:
        assert con.execute("SELECT * FROM runs ORDER BY run_id").fetchall() == before


def test_implementation_hash_covers_native_dependency_bytes(tmp_path):
    package = tmp_path / "icarus_engine"
    package.mkdir()
    (package / "runtime.py").write_text("original")
    (package / "backtest.py").write_text("original")
    first = implementation_hash(package)
    (package / "runtime.py").write_text("changed")
    assert implementation_hash(package) != first
