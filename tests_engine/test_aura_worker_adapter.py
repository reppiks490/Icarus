from __future__ import annotations

from copy import deepcopy
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from types import SimpleNamespace

import pytest

from icarus_engine.ascendancy.aura_worker_adapter import AuraScientificWorker
from icarus_engine.ascendancy.evaluator import EvaluatorCascade
from tests_engine.test_ascendancy_evaluator import _candidate, _receipt


FIXTURE = Path(__file__).parent / "fixtures" / "aura" / "worker"


def _setup(tmp_path, *, weights=None, mutation=None, request_changes=None,
           mechanism_changes=None, pass_contract=True, worker_timeout=5.0,
           max_rows=4096, max_evaluations=100, relative_path="signal_fixture.json"):
    data_root = tmp_path / "data"
    data_root.mkdir()
    dataset = json.loads((FIXTURE / "signal_fixture.json").read_text())
    if mutation:
        mutation(dataset)
    raw = (json.dumps(dataset, sort_keys=True, indent=2) + "\n").encode()
    path = data_root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    sha = hashlib.sha256(raw).hexdigest()
    entry = {
        "relative_path": relative_path, "sha256": sha, "partition": "development",
        "data_kind": "synthetic_fixture", "evaluation_as_of": dataset["evaluation_as_of"],
    }
    registry = {dataset["dataset_id"]: entry}
    mechanism = {
        "type": "aura_cross_sectional_signal_v1", "operator": "weighted_sum",
        "inputs": ["signal", "noise"], "weights": weights or {"signal": 1.0, "noise": 0.0},
        "outputs": ["score"],
    }
    mechanism.update(mechanism_changes or {})
    request = {
        "schema_version": "icarus-aura-smoke-request-v1",
        "dataset_id": dataset["dataset_id"], "dataset_sha256": sha,
        "seed": 17, "permutations": 99, "minimum_effect": .1, "embargo_seconds": 0,
    }
    request.update(request_changes or {})
    candidate = _candidate(
        mechanism=mechanism, metadata={"aura_smoke_nulls": request},
        resource_budget={"max_evaluations": max_evaluations, "max_wall_seconds": 1000, "max_cost_units": 0},
    )
    cascade = EvaluatorCascade(tmp_path)
    cascade.register_candidate(candidate)
    if pass_contract:
        cascade.record(_receipt(candidate, "CONTRACT_VALIDATION", resource_usage={
            "evaluations": 1, "wall_seconds": .001, "cost_units": 0,
        }, metrics={"scientific_performance_evaluated": False}))
    worker = AuraScientificWorker(
        tmp_path, evaluator=cascade, data_root=data_root,
        dataset_allowlist=registry, worker_timeout=worker_timeout, max_rows=max_rows,
    )
    return worker, cascade, candidate, path, registry


def _run(worker, candidate):
    return worker.run_candidate(candidate["candidate_id"])


@pytest.mark.parametrize("cpu_clock", ["native", "same_tick"])
def test_executes_actual_bound_mechanism_and_records_scoped_scientific_receipt(
    tmp_path, monkeypatch, cpu_clock,
):
    if cpu_clock == "same_tick":
        real_run = subprocess.run
        def run_with_equal_cpu_ticks(command, **kwargs):
            assert command == [sys.executable, "-s", "-E", "-m", "icarus_engine.ascendancy.aura_worker"]
            # Keep the real child, computation and receipt path; control only its CPU clock.
            bootstrap = ("import runpy, time; time.process_time = lambda: 12.5; "
                         "runpy.run_module('icarus_engine.ascendancy.aura_worker', run_name='__main__')")
            return real_run([sys.executable, "-s", "-E", "-c", bootstrap], **kwargs)
        monkeypatch.setattr(subprocess, "run", run_with_equal_cpu_ticks)
    worker, cascade, candidate, _, _ = _setup(tmp_path)
    result = _run(worker, candidate)
    run = result["run"]
    assert result["submitted"] is True
    assert run["outcome"] == "PASS"
    assert run["submission_state"] == "SUBMITTED"
    assert run["metrics"]["mean_rank_ic"] == pytest.approx(1.0)
    assert run["metrics"]["permutation_p_value"] == pytest.approx(.01)
    # Independent Pearson calculation for the eight known synthetic pairs.
    x = [i - 3.5 for i in range(8)]
    y = [round(value * .01 + (i % 3 - 1) * .0001, 6) for i, value in enumerate(x)]
    mx, my = sum(x) / 8, sum(y) / 8
    expected = sum((a - mx) * (b - my) for a, b in zip(x, y)) / (
        sum((a - mx) ** 2 for a in x) * sum((b - my) ** 2 for b in y)
    ) ** .5
    assert run["metrics"]["mean_ic"] == pytest.approx(expected)
    assert run["metrics"]["mechanism_executed"] is True
    assert run["metrics"]["scientific_performance_evaluated"] is True
    assert run["metrics"]["market_performance_evaluated"] is False
    assert run["metrics"]["row_count"] == 64
    assert run["metrics"]["decision_group_count"] == 8
    assert run["metrics"]["timing_witness"]["execution_authorized"] is False
    assert run["resource_usage"]["wall_seconds"] > 0
    if cpu_clock == "same_tick":
        assert run["worker_resources"]["cpu_seconds"] == 0.0
    # A short run can begin and end on the same process-accounting tick.
    assert run["worker_resources"]["cpu_seconds"] >= 0
    assert run["artifact_bytes"] > 0
    assert len(run["metrics"]["computed_scores_sha256"]) == 64
    assert cascade.candidate(candidate["candidate_id"])["next_stage"] == "LOW_FIDELITY_REPLAY"
    assert cascade.snapshot()["holdout_exposure_count"] == 0
    assert result["execution_authorized"] is False
    assert result["production_decision_authorized"] is False


@pytest.mark.parametrize("weights,expected_ic", [
    ({"signal": 0.0, "noise": 1.0}, 0.0),
    ({"signal": -1.0, "noise": 0.0}, -1.0),
])
def test_negative_null_or_reversed_mechanism_is_retained_and_halts(tmp_path, weights, expected_ic):
    worker, cascade, candidate, _, _ = _setup(tmp_path, weights=weights)
    result = _run(worker, candidate)
    assert result["run"]["outcome"] == "FAIL"
    assert result["run"]["metrics"]["mean_rank_ic"] == pytest.approx(expected_ic)
    assert result["run"]["verdict"] == "negative_result"
    assert cascade.candidate(candidate["candidate_id"])["state"] == "HALTED_FAILED"
    assert worker.snapshot()["run_count"] == 1


@pytest.mark.parametrize("change", [
    {"operator": "eval"}, {"type": "unreviewed_model"},
    {"code": "raise RuntimeError('must never execute')"},
    {"weights": {"signal": 1.0}}, {"outputs": ["orders"]},
])
def test_unsupported_or_unbound_candidate_cannot_receive_smoke_pass(tmp_path, change):
    worker, cascade, candidate, _, _ = _setup(tmp_path, mechanism_changes=change)
    result = _run(worker, candidate)
    assert result["run"]["state"] == "blocked"
    assert result["run"]["metrics"] == {}
    assert result["submitted"] is False
    assert cascade.snapshot()["receipt_count"] == 1
    assert cascade.candidate(candidate["candidate_id"])["next_stage"] == "SMOKE_NULLS"


@pytest.mark.parametrize("change", [
    {"permutations": 200}, {"permutations": True}, {"seed": -1},
    {"minimum_effect": 0}, {"dataset_id": "not-enrolled"},
    {"dataset_sha256": "f" * 64}, {"worker_command": "arbitrary"},
])
def test_untrusted_request_cannot_bypass_allowlist_or_bounds(tmp_path, change):
    worker, cascade, candidate, _, _ = _setup(tmp_path, request_changes=change)
    assert _run(worker, candidate)["run"]["state"] == "blocked"
    assert cascade.snapshot()["receipt_count"] == 1


@pytest.mark.parametrize("mutation", [
    lambda d: d["rows"][0].update(local_received_at=d["rows"][0]["decision_at"] + 1),
    lambda d: d["rows"][0].update(label_received_at=d["evaluation_as_of"] + 1),
    lambda d: d["rows"][0].update(label_end_at=d["rows"][0]["decision_at"] + 61),
    lambda d: d["rows"][1].update(sample_id=d["rows"][0]["sample_id"]),
    lambda d: d["rows"][0].update(features={"signal": True, "noise": 0}),
    lambda d: d["rows"][0].update(label=float("nan")),
    lambda d: d.update(partition="protected_holdout"),
])
def test_bad_empirical_input_is_retained_without_stage_advance(tmp_path, mutation):
    worker, cascade, candidate, _, _ = _setup(tmp_path, mutation=mutation)
    result = _run(worker, candidate)
    assert result["run"]["outcome"] != "PASS"
    assert result["run"]["assessment_state"] in {"blocked", "invalid"}
    assert cascade.candidate(candidate["candidate_id"])["next_stage"] == "SMOKE_NULLS"
    assert cascade.snapshot()["holdout_exposure_count"] == 0
    assert worker.snapshot()["run_count"] == 1


def test_future_evaluation_cutoff_cannot_admit_future_labels(tmp_path):
    worker, cascade, candidate, _, _ = _setup(
        tmp_path, mutation=lambda d: d.update(evaluation_as_of=7258118400),
    )
    result = _run(worker, candidate)
    assert result["run"]["state"] == "blocked"
    assert result["submitted"] is False
    assert cascade.snapshot()["receipt_count"] == 1


@pytest.mark.parametrize("action", ["missing", "altered", "symlink", "oversized"])
def test_dataset_file_identity_and_containment_fail_closed(tmp_path, action):
    worker, cascade, candidate, path, _ = _setup(tmp_path)
    if action == "missing":
        path.unlink()
    elif action == "altered":
        path.write_bytes(path.read_bytes() + b" ")
    elif action == "oversized":
        path.write_bytes(b" " * (2_097_152 + 1))
    else:
        outside = tmp_path / "outside.json"
        path.replace(outside)
        try:
            path.symlink_to(outside)
        except OSError:
            pytest.skip("symlink creation unavailable on this runner")
    result = _run(worker, candidate)
    assert result["run"]["state"] == "blocked"
    assert result["run"]["metrics"] == {}
    assert cascade.snapshot()["receipt_count"] == 1


@pytest.mark.parametrize("path", ["../secret.json", "/absolute.json", "a/../../x", r"..\secret.json"])
def test_operator_registry_path_escape_is_rejected_at_configuration(tmp_path, path):
    worker, cascade, _, _, registry = _setup(tmp_path)
    bad = deepcopy(registry)
    next(iter(bad.values()))["relative_path"] = path
    with pytest.raises(ValueError, match="relative|path|contained"):
        AuraScientificWorker(tmp_path, evaluator=cascade, data_root=worker.data_root, dataset_allowlist=bad)


def test_row_budget_and_embargo_cannot_be_bypassed(tmp_path):
    worker, cascade, candidate, _, _ = _setup(tmp_path, max_rows=32)
    assert _run(worker, candidate)["run"]["outcome"] != "PASS"
    assert cascade.candidate(candidate["candidate_id"])["next_stage"] == "SMOKE_NULLS"


def test_wrong_stage_and_exhausted_budget_never_start_worker(tmp_path):
    worker, cascade, candidate, _, _ = _setup(tmp_path, pass_contract=False)
    with pytest.raises(ValueError, match="SMOKE_NULLS"):
        _run(worker, candidate)
    assert worker.snapshot()["run_count"] == 0
    cascade.record(_receipt(candidate, "CONTRACT_VALIDATION", resource_usage={
        "evaluations": 100, "wall_seconds": .001, "cost_units": 0,
    }))
    result = _run(worker, candidate)
    assert result["run"]["state"] == "blocked"
    assert cascade.snapshot()["receipt_count"] == 1


def test_exact_retry_reuses_result_without_dataset_or_second_budget_charge(tmp_path, monkeypatch):
    worker, cascade, candidate, path, registry = _setup(tmp_path)
    original = _run(worker, candidate)
    usage = cascade.candidate(candidate["candidate_id"])["resource_used"]
    path.unlink()
    restarted = AuraScientificWorker(tmp_path, evaluator=cascade, data_root=worker.data_root, dataset_allowlist=registry)
    monkeypatch.setattr(restarted, "_execute", lambda *a: pytest.fail("must not execute on retry"))
    retried = _run(restarted, candidate)
    assert retried["idempotent"] is True
    assert retried["run"]["run_id"] == original["run"]["run_id"]
    assert retried["run"]["metrics"] == original["run"]["metrics"]
    assert cascade.candidate(candidate["candidate_id"])["resource_used"] == usage
    assert cascade.snapshot()["receipt_count"] == 2


@pytest.mark.parametrize("ledger_committed", [False, True])
def test_crash_between_artifact_and_ack_retries_exact_receipt(tmp_path, monkeypatch, ledger_committed):
    worker, cascade, candidate, _, registry = _setup(tmp_path)
    real_record = cascade.record
    def outage(body):
        if ledger_committed:
            real_record(body)
        raise RuntimeError("submission interrupted")
    monkeypatch.setattr(cascade, "record", outage)
    with pytest.raises(RuntimeError, match="submission interrupted"):
        _run(worker, candidate)
    pending = worker.snapshot()["runs"][0]
    assert pending["submission_state"] == "PENDING"
    monkeypatch.setattr(cascade, "record", real_record)
    restarted = AuraScientificWorker(tmp_path, evaluator=cascade, data_root=worker.data_root, dataset_allowlist=registry)
    monkeypatch.setattr(restarted, "_execute", lambda *a: pytest.fail("must not execute during recovery"))
    result = _run(restarted, candidate)
    assert result["run"]["resource_usage"] == pending["resource_usage"]
    assert result["run"]["submission_state"] == "SUBMITTED"
    assert cascade.snapshot()["receipt_count"] == 2
    assert cascade.candidate(candidate["candidate_id"])["resource_used"]["evaluations"] == 2


def test_killed_before_artifact_is_retained_as_interrupted_without_success(tmp_path, monkeypatch):
    worker, cascade, candidate, _, registry = _setup(tmp_path)
    def kill(*args):
        raise KeyboardInterrupt("worker host killed")
    monkeypatch.setattr(worker, "_execute", kill)
    with pytest.raises(KeyboardInterrupt):
        _run(worker, candidate)
    restarted = AuraScientificWorker(tmp_path, evaluator=cascade, data_root=worker.data_root, dataset_allowlist=registry)
    result = _run(restarted, candidate)
    assert result["run"]["state"] == "interrupted"
    assert result["run"]["metrics"] == {}
    assert result["submitted"] is False
    assert cascade.snapshot()["receipt_count"] == 1
    assert cascade.candidate(candidate["candidate_id"])["next_stage"] == "SMOKE_NULLS"


def test_timeout_records_actual_attempt_and_never_passes(tmp_path, monkeypatch):
    worker, cascade, candidate, _, _ = _setup(tmp_path)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(subprocess.TimeoutExpired("worker", .01)))
    result = _run(worker, candidate)
    assert result["run"]["state"] == "interrupted"
    assert result["run"]["outcome"] == "INCONCLUSIVE"
    assert result["run"]["metrics"] == {}
    assert cascade.candidate(candidate["candidate_id"])["next_stage"] == "SMOKE_NULLS"


def test_corrupted_artifact_cannot_be_submitted(tmp_path, monkeypatch):
    worker, cascade, candidate, _, _ = _setup(tmp_path)
    real_record = cascade.record
    monkeypatch.setattr(cascade, "record", lambda body: (_ for _ in ()).throw(RuntimeError("outage")))
    with pytest.raises(RuntimeError):
        _run(worker, candidate)
    with sqlite3.connect(worker.path) as con:
        con.execute("DROP TRIGGER IF EXISTS aura_artifact_update")
        con.execute("UPDATE artifacts SET report_json='{}'")
    monkeypatch.setattr(cascade, "record", real_record)
    with pytest.raises(RuntimeError, match="integrity"):
        _run(worker, candidate)
    assert cascade.snapshot()["receipt_count"] == 1


def test_tie_ranks_are_average_and_constant_input_is_undefined():
    from icarus_engine.ascendancy.aura_worker import _average_ranks, _pearson
    assert _average_ranks([5, 1, 1, 9]) == [3.0, 1.5, 1.5, 4.0]
    assert _pearson([1, 1, 1], [0, 1, 2]) is None
    assert _pearson([1, 2, 3], [9, 5, 1]) == pytest.approx(-1.0)


def test_worker_rechecks_implementation_hash_in_the_actual_child(tmp_path, monkeypatch):
    from icarus_engine.ascendancy import aura_worker_adapter
    worker, cascade, candidate, _, _ = _setup(tmp_path)
    monkeypatch.setattr(aura_worker_adapter, "implementation_hash", lambda: "f" * 64)
    result = _run(worker, candidate)
    assert result["run"]["outcome"] == "INCONCLUSIVE"
    assert "identity mismatch" in result["run"]["error"]["message"]
    assert cascade.candidate(candidate["candidate_id"])["next_stage"] == "SMOKE_NULLS"


def test_native_receipt_preserves_null_assumption_limits(tmp_path):
    worker, cascade, candidate, _, _ = _setup(tmp_path)
    _run(worker, candidate)
    receipt = next(row for row in cascade.snapshot()["receipts"] if row["stage"] == "SMOKE_NULLS")
    assert receipt["metrics"]["null_model_assumption_verified"] is False
    assert "joint invariance" in receipt["metrics"]["null_model_assumption"].lower()
    assert "independence" in receipt["metrics"]["null_model_assumption"]


def test_forged_pass_without_computation_is_not_imported_as_pass(tmp_path, monkeypatch):
    from icarus_engine.ascendancy.aura_worker import canonical, report_base
    worker, cascade, candidate, _, _ = _setup(tmp_path)
    def fake_process(*args, **kwargs):
        payload = json.loads(kwargs["input"])
        forged = report_base(payload["manifest"])
        forged.update(outcome="PASS", metrics={"signal": 1.0})
        return subprocess.CompletedProcess(args[0], 0, canonical(forged), "")
    monkeypatch.setattr(subprocess, "run", fake_process)
    result = _run(worker, candidate)
    assert result["run"]["outcome"] == "INCONCLUSIVE"
    assert cascade.candidate(candidate["candidate_id"])["next_stage"] == "SMOKE_NULLS"


def test_immutable_artifacts_reject_overwrite(tmp_path):
    worker, _, candidate, _, _ = _setup(tmp_path)
    _run(worker, candidate)
    with sqlite3.connect(worker.path) as con:
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            con.execute("UPDATE artifacts SET report_json='{}'")


def test_repeated_processes_produce_identical_scores_and_null_diagnostics(tmp_path):
    left_root, right_root = tmp_path / "left", tmp_path / "right"
    left_root.mkdir()
    right_root.mkdir()
    left, _, left_candidate, _, _ = _setup(left_root)
    right, _, right_candidate, _, _ = _setup(right_root)
    first, second = _run(left, left_candidate)["run"], _run(right, right_candidate)["run"]
    assert first["run_id"] == second["run_id"]
    assert first["metrics"] == second["metrics"]
    assert first["diagnostics"] == second["diagnostics"]


def test_protected_stage_and_operator_partition_are_refused(tmp_path):
    worker, cascade, candidate, _, registry = _setup(tmp_path)
    for stage in ("SMOKE_NULLS", "LOW_FIDELITY_REPLAY", "ABLATION", "WALK_FORWARD", "OOS"):
        cascade.record(_receipt(candidate, stage, resource_usage={"evaluations": 1, "wall_seconds": .001, "cost_units": 0}))
    with pytest.raises(ValueError, match="SMOKE_NULLS"):
        _run(worker, candidate)
    assert worker.snapshot()["run_count"] == 0
    next(iter(registry.values()))["partition"] = "protected_holdout"
    with pytest.raises(ValueError, match="development"):
        AuraScientificWorker(tmp_path, evaluator=cascade, data_root=worker.data_root, dataset_allowlist=registry)


class _NativeHandleWalkModel:
    """Exercise the Windows adapter protocol with real POSIX pinned descriptors.

    This verifies adapter ordering and recovery, not Windows kernel behavior.
    Windows-specific integration below runs only on an actual Windows runner.
    """
    @contextmanager
    def open_root(self, path):
        handle = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            yield handle
        finally:
            os.close(handle)

    @contextmanager
    def open_relative(self, parent, component, *, directory):
        flags = os.O_RDONLY | os.O_NOFOLLOW | (os.O_DIRECTORY if directory else 0)
        handle = os.open(component, flags, dir_fd=parent)
        try:
            yield handle
        finally:
            os.close(handle)

    @staticmethod
    def identity(handle):
        info = os.fstat(handle)
        return info.st_dev, info.st_ino

    @staticmethod
    def read(handle, max_bytes):
        return os.read(handle, max_bytes)


@pytest.mark.parametrize("replacement", ["root", "intermediate"])
@pytest.mark.parametrize("reader", ["platform", "without_dir_fd", "native_handle_model"])
def test_directory_replacement_after_check_never_reads_outside_or_advances(tmp_path, monkeypatch, replacement, reader):
    relative = "nested/signal_fixture.json" if replacement == "intermediate" else "signal_fixture.json"
    worker, cascade, candidate, path, _ = _setup(tmp_path, relative_path=relative)
    if reader == "native_handle_model":
        if os.name == "nt" or os.open not in os.supports_dir_fd or not hasattr(os, "O_NOFOLLOW"):
            pytest.skip("POSIX descriptor model unavailable; native Windows case covers that platform")
        worker._windows_handles = _NativeHandleWalkModel()
        worker._windows_root_identity = worker._data_root_identity
    if reader != "platform":
        monkeypatch.setattr(os, "supports_dir_fd", set())
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "signal_fixture.json").write_bytes(path.read_bytes())
    admitted = path.resolve()
    replace_dir = path.parent
    retained = tmp_path / "original-directory"
    original_is_file = Path.is_file
    swapped = False
    def swap_after_check(value):
        nonlocal swapped
        valid = original_is_file(value)
        if value == admitted and valid and not swapped:
            replace_dir.rename(retained)
            try:
                replace_dir.symlink_to(outside, target_is_directory=True)
            except OSError:
                retained.rename(replace_dir)
                pytest.skip("directory symlink creation unavailable on this runner")
            swapped = True
        return valid
    monkeypatch.setattr(Path, "is_file", swap_after_check)
    monkeypatch.setattr(worker, "_execute", lambda *args: pytest.fail("outside data must not reach worker execution"))
    if worker._windows_handles is not None:
        monkeypatch.setattr(worker._windows_handles, "read", lambda *args: pytest.fail("outside file must not be read"))
    else:
        monkeypatch.setattr(os, "fdopen", lambda *args: pytest.fail("outside file must not be read"))
    result = _run(worker, candidate)
    assert swapped is True
    assert result["run"]["state"] == "blocked"
    assert result["run"]["metrics"] == {}
    assert result["submitted"] is False
    assert cascade.snapshot()["receipt_count"] == 1
    assert cascade.candidate(candidate["candidate_id"])["next_stage"] == "SMOKE_NULLS"


def test_native_handle_walk_model_reads_an_enrolled_nested_file(tmp_path, monkeypatch):
    if os.name == "nt" or os.open not in os.supports_dir_fd or not hasattr(os, "O_NOFOLLOW"):
        pytest.skip("POSIX descriptor model unavailable")
    worker, _, candidate, _, _ = _setup(tmp_path, relative_path="nested/signal_fixture.json")
    worker._windows_handles = _NativeHandleWalkModel()
    worker._windows_root_identity = worker._data_root_identity
    monkeypatch.setattr(os, "supports_dir_fd", set())
    assert _run(worker, candidate)["run"]["outcome"] == "PASS"


@pytest.mark.skipif(os.name != "nt", reason="requires the actual Windows native handle APIs")
def test_windows_native_handle_reader_executes_an_enrolled_nested_fixture(tmp_path):
    worker, _, candidate, _, _ = _setup(tmp_path, relative_path="nested/signal_fixture.json")
    assert worker._windows_handles is not None
    result = _run(worker, candidate)
    assert result["run"]["outcome"] == "PASS"
    assert result["run"]["submission_state"] == "SUBMITTED"


def test_memory_enforcement_failure_retains_a_bounded_reason(monkeypatch):
    from icarus_engine.ascendancy.aura_worker import _memory_controls
    def unavailable(*args):
        raise OSError("not supported " * 100)
    resource = SimpleNamespace(RLIMIT_AS=1, getrlimit=lambda key: (-1, -1), setrlimit=unavailable)
    monkeypatch.setitem(sys.modules, "resource", resource)
    limit, module, reason = _memory_controls()
    assert limit is None and module is resource
    assert reason.startswith("OSError: not supported") and len(reason) <= 240


def test_missing_resource_api_retains_an_explicit_reason(monkeypatch):
    from icarus_engine.ascendancy.aura_worker import _memory_controls, _peak_rss
    monkeypatch.setitem(sys.modules, "resource", None)
    limit, module, reason = _memory_controls()
    assert limit is None and module is None
    assert reason and len(reason) <= 240
    assert _peak_rss(module) == (None, "resource module unavailable")


def test_peak_rss_failure_retains_a_bounded_reason():
    from icarus_engine.ascendancy.aura_worker import _peak_rss
    def unavailable(*args):
        raise ValueError("RSS unavailable " * 100)
    peak, reason = _peak_rss(SimpleNamespace(RUSAGE_SELF=0, getrusage=unavailable))
    assert peak is None
    assert reason.startswith("ValueError: RSS unavailable") and len(reason) <= 240


def _source_setup(tmp_path, *, variant="positive", actual_contract=True):
    from icarus_engine.ascendancy.foundry import CandidateFoundry
    from icarus_engine.ascendancy.native_validation import NativeContractValidator
    from tests_engine.test_aura_source_adapter import export
    exported, bundle, roots = export(tmp_path / "sources", variant=variant)
    data_root = tmp_path / "data"
    data_root.mkdir()
    entry = exported["enrollment_proposal"]
    (data_root / entry["relative_path"]).write_text(exported["dataset_json"], encoding="utf-8")
    (data_root / entry["provenance"]["relative_path"]).write_text(exported["provenance_json"], encoding="utf-8")
    checkout = Path(__file__).resolve().parents[1]
    commit = subprocess.run(["git", "-C", str(checkout), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    candidate = _candidate(source_commit=commit, title="Bound source " + variant,
        mechanism={"type": "aura_cross_sectional_signal_v1", "operator": "weighted_sum",
                   "inputs": ["realized_vol_20d_pct"], "weights": {"realized_vol_20d_pct": 1.0}, "outputs": ["score"]},
        metadata={"aura_smoke_nulls": {"schema_version": "icarus-aura-smoke-request-v1",
                  "dataset_id": exported["dataset_id"], "dataset_sha256": exported["dataset_sha256"],
                  "seed": 17, "permutations": 99, "minimum_effect": .1, "embargo_seconds": 300}})
    CandidateFoundry(tmp_path).register(candidate)
    cascade = EvaluatorCascade(tmp_path)
    cascade.register_candidate(candidate)
    if actual_contract:
        validator = NativeContractValidator(tmp_path, evaluator=cascade, checkout_root=checkout)
        assert validator.run_once()["submitted_count"] == 1
        assert cascade.candidate(candidate["candidate_id"])["next_stage"] == "SMOKE_NULLS"
    else:
        cascade.record(_receipt(candidate, "CONTRACT_VALIDATION", metrics={"scientific_performance_evaluated": False}))
    worker = AuraScientificWorker(tmp_path, evaluator=cascade, data_root=data_root,
                                  dataset_allowlist={exported["dataset_id"]: entry})
    return worker, cascade, candidate, exported, roots


@pytest.mark.parametrize("variant,outcome", [("positive", "PASS"), ("null", "FAIL"), ("degenerate", "INCONCLUSIVE")])
def test_source_export_real_foundry_contract_child_and_retained_receipt(tmp_path, variant, outcome):
    worker, cascade, candidate, exported, _ = _source_setup(tmp_path, variant=variant)
    result = worker.run_candidate(candidate["candidate_id"])
    run = result["run"]
    assert run["outcome"] == outcome
    assert run["assessment_state"] == "measured"
    assert run["provenance_json"] == exported["provenance_json"]
    assert run["metrics"]["source_binding"]["source_binding_verified"] is True
    assert run["metrics"]["row_count"] == 24
    assert run["metrics"]["decision_group_count"] == 4
    if variant == "null": assert run["metrics"]["mean_rank_ic"] == pytest.approx(-1.0)
    if variant == "degenerate": assert run["metrics"]["undefined_group_count"] == 4
    with worker._connect() as con:
        receipt = json.loads(con.execute("SELECT receipt_json FROM artifacts").fetchone()[0])
    assert "source-provenance-sha256:" + exported["provenance_sha256"] in receipt["evidence"]
    assert receipt["metrics"]["source_binding"] == run["metrics"]["source_binding"]
    assert cascade.snapshot()["holdout_exposure_count"] == 0


@pytest.mark.parametrize("change", ["missing", "tampered", "source-binding"])
def test_v2_sidecar_or_admission_failure_blocks_before_scientific_child(tmp_path, monkeypatch, change):
    worker, cascade, candidate, exported, _ = _source_setup(tmp_path, actual_contract=False)
    entry = worker.dataset_allowlist[exported["dataset_id"]]
    path = worker.data_root / entry["provenance"]["relative_path"]
    if change == "missing": path.unlink()
    elif change == "tampered": path.write_text(exported["provenance_json"] + "\n")
    else: entry["admission"]["transform_sha256"] = "0" * 64
    monkeypatch.setattr(worker, "_execute", lambda *a, **kw: pytest.fail("bad provenance reached scientific child"))
    before = cascade.candidate(candidate["candidate_id"])["resource_used"]["evaluations"]
    result = worker.run_candidate(candidate["candidate_id"])
    assert result["submitted"] is False
    assert result["run"]["assessment_state"] == "blocked"
    assert result["run"]["resource_usage"]["evaluations"] == 0
    assert cascade.candidate(candidate["candidate_id"])["resource_used"]["evaluations"] == before


@pytest.mark.parametrize("change", ["missing", "tampered", "semantic-forgery"])
def test_actual_child_revalidates_v2_provenance_without_host_admission(tmp_path, change):
    from icarus_engine.ascendancy.aura_worker import canonical, implementation_hash, run_manifest
    worker, _, candidate, exported, _ = _source_setup(tmp_path, actual_contract=False)
    entry = deepcopy(exported["enrollment_proposal"])
    provenance = exported["provenance_json"]
    if change == "tampered": provenance += "\n"
    if change == "semantic-forgery":
        parsed = json.loads(provenance)
        parsed["clock_contract"]["receiver"] = "present_process_ingestion_v1"
        provenance = canonical(parsed)
        entry["provenance"]["sha256"] = hashlib.sha256(provenance.encode()).hexdigest()
    manifest = run_manifest(candidate, candidate["metadata"]["aura_smoke_nulls"], entry,
                            code_hash=implementation_hash(), max_rows=4096, worker_timeout=5.0)
    payload = {"candidate": candidate, "manifest": manifest, "dataset_json": exported["dataset_json"],
               "evaluation_clock": 1_800_000_000}
    if change != "missing": payload["provenance_json"] = provenance
    completed = subprocess.run([sys.executable, "-s", "-E", "-m", "icarus_engine.ascendancy.aura_worker"],
                               input=canonical(payload), capture_output=True, text=True, encoding="utf-8", check=True,
                               cwd=worker.package_root, timeout=5)
    report = json.loads(completed.stdout)
    assert report["assessment_state"] == "invalid"
    assert report["evaluation_kind"] == "none"
    assert report["outcome"] == "INCONCLUSIVE"
    assert report["metrics"] == {}
    assert "provenance" in report["error"]["message"] or "receiver" in report["error"]["message"]


def test_v2_exact_retry_retains_source_after_all_original_files_are_removed(tmp_path, monkeypatch):
    import shutil
    worker, cascade, candidate, exported, roots = _source_setup(tmp_path, actual_contract=False)
    result = worker.run_candidate(candidate["candidate_id"])
    with worker._connect() as con:
        receipt = con.execute("SELECT receipt_json FROM artifacts").fetchone()[0]
    budget = cascade.candidate(candidate["candidate_id"])["resource_used"]
    for root in roots:
        shutil.rmtree(root)
    for path in worker.data_root.iterdir(): path.unlink()
    monkeypatch.setattr(worker._dataset_reader, "read", lambda *a: pytest.fail("retry reopened source sidecar"))
    monkeypatch.setattr(worker, "_execute", lambda *a, **kw: pytest.fail("retry spent evaluation"))
    again = worker.run_candidate(candidate["candidate_id"])
    assert again["idempotent"] is True
    assert again["run"]["provenance_json"] == result["run"]["provenance_json"]
    assert again["run"]["metrics"] == result["run"]["metrics"]
    assert cascade.candidate(candidate["candidate_id"])["resource_used"] == budget
    with worker._connect() as con:
        assert con.execute("SELECT receipt_json FROM artifacts").fetchone()[0] == receipt


def test_v2_retained_provenance_tamper_refuses_even_with_rehashed_outer_artifact(tmp_path):
    from icarus_engine.ascendancy.aura_worker import canonical
    from icarus_engine.ascendancy.aura_worker_adapter import _artifact_hash
    worker, _, candidate, _, _ = _source_setup(tmp_path, actual_contract=False)
    worker.run_candidate(candidate["candidate_id"])
    with worker._connect() as con:
        row = con.execute("SELECT * FROM artifacts").fetchone()
        report = json.loads(row["report_json"])
        report["provenance_json"] += "\n"
        raw = canonical(report)
        con.execute("DROP TRIGGER aura_artifact_update")
        con.execute("UPDATE artifacts SET report_json=?,artifact_sha256=?,artifact_bytes=?",
                    (raw, _artifact_hash(raw, row["receipt_json"]), len(raw.encode()) + len(row["receipt_json"].encode())))
    with pytest.raises(RuntimeError, match="integrity"):
        worker.run_candidate(candidate["candidate_id"])


def test_nested_v2_provenance_is_durably_blocked_with_zero_evaluations_on_retry(tmp_path, monkeypatch):
    worker, cascade, candidate, exported, _ = _source_setup(tmp_path, actual_contract=False)
    entry = worker.dataset_allowlist[exported["dataset_id"]]
    raw = "[" * 12_000 + "0" + "]" * 12_000
    assert len(raw.encode()) == 24_001 < 65_536
    entry["provenance"]["sha256"] = hashlib.sha256(raw.encode()).hexdigest()
    sidecar = worker.data_root / entry["provenance"]["relative_path"]
    sidecar.write_text(raw, encoding="utf-8")
    before = cascade.candidate(candidate["candidate_id"])
    monkeypatch.setattr(worker, "_execute", lambda *a, **kw: pytest.fail("malformed sidecar reached scientific child"))

    first = worker.run_candidate(candidate["candidate_id"])
    assert first["submitted"] is False
    assert first["run"]["submission_state"] == "BLOCKED"
    assert first["run"]["assessment_state"] == "blocked"
    assert first["run"]["resource_usage"]["evaluations"] == 0
    assert first["run"]["resource_usage"]["wall_seconds"] >= 0
    assert first["run"]["error"] == {"type": "ValueError", "message": "JSON nesting exceeds parser limit"}
    assert cascade.candidate(candidate["candidate_id"]) == before
    with worker._connect() as con:
        artifact = tuple(con.execute("SELECT * FROM artifacts").fetchone())
        assert con.execute("SELECT state FROM runs").fetchone()[0] == "BLOCKED"
        assert con.execute("SELECT receipt_json FROM artifacts").fetchone()[0] is None

    sidecar.unlink()
    restarted = AuraScientificWorker(tmp_path, evaluator=cascade, data_root=worker.data_root,
                                      dataset_allowlist=worker.dataset_allowlist)
    monkeypatch.setattr(restarted._dataset_reader, "read", lambda *a: pytest.fail("blocked retry reopened input"))
    monkeypatch.setattr(restarted, "_execute", lambda *a, **kw: pytest.fail("blocked retry executed science"))
    retried = restarted.run_candidate(candidate["candidate_id"])
    assert retried["idempotent"] is True
    assert retried["submitted"] is False
    assert retried["run"] == first["run"]
    assert cascade.candidate(candidate["candidate_id"]) == before
    with restarted._connect() as con:
        assert tuple(con.execute("SELECT * FROM artifacts").fetchone()) == artifact


def test_actual_child_returns_bounded_report_for_excessively_nested_payload():
    raw = "[" * 12_000 + "0" + "]" * 12_000
    completed = subprocess.run([sys.executable, "-s", "-E", "-m", "icarus_engine.ascendancy.aura_worker"],
                               input=raw, capture_output=True, text=True, encoding="utf-8", check=True,
                               cwd=Path(__file__).resolve().parents[1], timeout=5)
    report = json.loads(completed.stdout)
    assert len(completed.stdout.encode()) < 262_144
    assert completed.stderr == ""
    assert report["assessment_state"] == "invalid"
    assert report["evaluation_kind"] == "none"
    assert report["metrics"] == {}
    assert report["error"] == {"type": "ValueError", "message": "JSON nesting exceeds parser limit"}
    assert report["worker_resources"]["payload_bytes"] == 24_001


def test_actual_child_rejects_enrolled_nested_provenance_before_computation(tmp_path):
    from icarus_engine.ascendancy.aura_worker import canonical, implementation_hash, run_manifest
    worker, _, candidate, exported, _ = _source_setup(tmp_path, actual_contract=False)
    entry = deepcopy(exported["enrollment_proposal"])
    raw = "[" * 12_000 + "0" + "]" * 12_000
    entry["provenance"]["sha256"] = hashlib.sha256(raw.encode()).hexdigest()
    manifest = run_manifest(candidate, candidate["metadata"]["aura_smoke_nulls"], entry,
                            code_hash=implementation_hash(), max_rows=4096, worker_timeout=5.0)
    payload = {"candidate": candidate, "manifest": manifest, "dataset_json": exported["dataset_json"],
               "evaluation_clock": 1_800_000_000, "provenance_json": raw}
    completed = subprocess.run([sys.executable, "-s", "-E", "-m", "icarus_engine.ascendancy.aura_worker"],
                               input=canonical(payload), capture_output=True, text=True, encoding="utf-8", check=True,
                               cwd=worker.package_root, timeout=5)
    report = json.loads(completed.stdout)
    assert report["assessment_state"] == "invalid"
    assert report["evaluation_kind"] == "none"
    assert report["metrics"] == {}
    assert report["error"] == {"type": "ValueError", "message": "JSON nesting exceeds parser limit"}
