"""Bounded queue behavior against real native receipts and injected interruptions."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading
import time

import pytest

from icarus_engine.ascendancy.aura_stage_worker import AuraStageWorker
from icarus_engine.ascendancy.aura_worker import canonical
from icarus_engine.ascendancy.aura_worker_adapter import AuraScientificWorker
from icarus_engine.ascendancy.evaluator import EvaluatorCascade
from icarus_engine.ascendancy.foundry import normalize_candidate
from icarus_engine.ascendancy.native_validation import NativeContractValidator
from tests_engine.test_aura_replay_worker import replay_payload
from tests_engine.test_native_validation import source_checkout

STAGE = "LOW_FIDELITY_REPLAY"


def queue(base, evaluator, worker=None):
    assert importlib.util.find_spec("icarus_engine.ascendancy.aura_experiment_queue") is not None, "durable native queue is absent"
    from icarus_engine.ascendancy.aura_experiment_queue import AuraExperimentQueue
    return AuraExperimentQueue(base, evaluator=evaluator, stage_worker=worker)


def environment(base, source_checkout, *, count=1, declining=False, smoke_weights=None, native_budget=100,
                worker_timeout=20.0):
    source, commit = source_checkout
    payload = replay_payload(declining=declining, candidate_weights=smoke_weights)
    data = base / "data"
    data.mkdir(parents=True)
    registry = {}
    for role, enrollment in payload["manifest"]["registrations"].items():
        registry[enrollment["dataset_id"]] = enrollment["registration"]
        (data / enrollment["registration"]["relative_path"]).write_text(payload["artifact_json"][role])
    evaluator = EvaluatorCascade(base)
    candidates = []
    for number in range(count):
        body = deepcopy(payload["candidate"])
        body.update(source_commit=commit, title=f"queue-controlled-candidate-{number}")
        body["resource_budget"]["max_evaluations"] = native_budget
        candidate = normalize_candidate(body)
        evaluator.register_candidate(candidate)
        candidates.append(candidate)
    worker = AuraStageWorker(base, evaluator=evaluator, data_root=data, dataset_allowlist=registry,
                             worker_timeout=worker_timeout)
    def prerequisites():
        NativeContractValidator(base, evaluator=evaluator, checkout_root=source).run_once()
        science = AuraScientificWorker(base, evaluator=evaluator, data_root=data, dataset_allowlist=registry)
        return [science.run_candidate(candidate["candidate_id"]) for candidate in candidates]
    return evaluator, worker, candidates, prerequisites


def protocol(candidate, *, evaluations=40, wall=120.0, name="queue-controlled-study"):
    return {"schema_version": "icarus-aura-fixed-study-v1", "name": name,
            "source_repo": candidate["source_repo"], "source_commit": candidate["source_commit"],
            "dataset_sha256": candidate["metadata"]["aura_smoke_nulls"]["dataset_sha256"],
            "alpha": .05, "history_scope": "prospective_controlled_runner",
            "stopping_rule": "all_planned_or_resource_cap",
            "maximum_evaluations": evaluations, "maximum_wall_seconds": wall}


def create(q, candidates, **kwargs):
    controls = {"stop_after_stage": STAGE, **kwargs.pop("controls", {})}
    return q.create(protocol(candidates[0], **kwargs), [c["candidate_id"] for c in candidates], **controls)


@pytest.mark.parametrize("declining,status,outcome", [(False, "COMPLETED_PASS", "PASS"),
                                                      (True, "COMPLETED_FAIL", "FAIL")])
def test_actual_native_replay_and_complete_trial_inventory(tmp_path, source_checkout, declining, status, outcome):
    evaluator, worker, candidates, prerequisites = environment(tmp_path, source_checkout, declining=declining)
    q = queue(tmp_path, evaluator, worker)
    job = create(q, candidates)
    assert job["trials"][0]["state"] == "PLANNED"
    assert evaluator.candidate(candidates[0]["candidate_id"])["receipt_count"] == 0
    prerequisites()
    result = q.run_once(job["job_id"], worker_id="worker-one")
    snap = result["snapshot"]
    assert snap["state"] == "COMPLETE"
    trial = snap["trials"][0]
    assert trial["state"] == status
    assert trial["prior_native_usage"]["evaluations"] == 2
    assert trial["terminal_result"]["resource_usage"]["evaluations"] == 1
    assert trial["stage_results"][0]["outcome"] == outcome
    assert trial["stage_results"][0]["native_replays_completed"] == 8
    assert snap["trial_inventory"]["complete"] is True
    assert snap["trial_inventory"]["resources"]["evaluations"] == 1
    assert evaluator.candidate(candidates[0]["candidate_id"])["resource_used"]["evaluations"] == 3
    assert snap["automatic_execution_enabled"] is False
    assert snap["execution_authorized"] is snap["production_decision_authorized"] is False
    before = evaluator.snapshot()
    retried = q.run_once(job["job_id"], worker_id="worker-two")
    assert retried["idempotent"] is True
    assert retried["snapshot"] == snap
    assert evaluator.snapshot() == before
    without_runner = queue(tmp_path, evaluator)
    assert without_runner.run_once(job["job_id"], worker_id="receipt-only")["snapshot"] == snap


def test_fixed_queue_identity_and_duplicate_candidate_protection(tmp_path, source_checkout):
    evaluator, worker, candidates, _ = environment(tmp_path, source_checkout)
    q = queue(tmp_path, evaluator, worker)
    first = create(q, candidates)
    assert create(q, candidates)["job_id"] == first["job_id"]
    with pytest.raises(ValueError, match="study|different"):
        create(q, candidates, controls={"max_trials_per_invocation": 2})
    with pytest.raises(ValueError, match="candidate"):
        create(q, candidates, name="duplicate-job")


def test_three_prerequisite_empty_invocations_disable_without_faking_failure(tmp_path, source_checkout):
    evaluator, worker, candidates, _ = environment(tmp_path, source_checkout)
    q = queue(tmp_path, evaluator, worker)
    job = create(q, candidates)
    for index in range(3):
        result = q.run_once(job["job_id"], worker_id=f"idle-{index}")
        assert result["processed_count"] == 0
        assert result["snapshot"]["empty_attempts"] == index + 1
    snap = result["snapshot"]
    assert snap["state"] == "DISABLED"
    assert snap["disabled_reason"] == "THREE_EMPTY_INVOCATIONS"
    assert snap["trials"][0]["state"] == "PLANNED"
    assert snap["trial_inventory"]["complete"] is False
    assert evaluator.candidate(candidates[0]["candidate_id"])["receipt_count"] == 0
    assert q.run_once(job["job_id"], worker_id="later")["snapshot"] == snap


def test_failed_smoke_is_visible_as_prerequisite_refusal_with_separate_prior_usage(tmp_path, source_checkout):
    evaluator, worker, candidates, prerequisites = environment(
        tmp_path, source_checkout, smoke_weights={"signal": -1.0, "noise": 0.0})
    q = queue(tmp_path, evaluator, worker)
    job = create(q, candidates)
    assert prerequisites()[0]["run"]["outcome"] == "FAIL"
    snap = q.run_once(job["job_id"], worker_id="screen-reader")["snapshot"]
    trial = snap["trials"][0]
    assert trial["state"] == "REFUSED"
    assert trial["terminal_result"]["reason"] == "PREREQUISITE_FAILED"
    assert trial["prior_native_usage"]["evaluations"] == 2
    assert trial["terminal_result"]["resource_usage"]["evaluations"] == 0
    assert snap["trial_inventory"]["resources"]["evaluations"] == 0


@pytest.mark.parametrize("native_budget,study_budget,reason", [(2, 40, "CANDIDATE_RESOURCE_CAP"),
                                                             (100, 0, "STUDY_RESOURCE_CAP")])
def test_exhausted_budget_cancels_before_native_attempt(tmp_path, source_checkout, native_budget, study_budget, reason):
    evaluator, worker, candidates, prerequisites = environment(tmp_path, source_checkout, native_budget=native_budget)
    prerequisites()
    q = queue(tmp_path, evaluator, worker)
    job = create(q, candidates, evaluations=study_budget)
    snap = q.run_once(job["job_id"], worker_id="bounded")["snapshot"]
    trial = snap["trials"][0]
    assert trial["state"] == "CANCELLED_RESOURCE_CAP"
    assert trial["terminal_result"]["reason"] == reason
    assert worker.retained_run(candidates[0]["candidate_id"], stage=STAGE) is None
    assert evaluator.candidate(candidates[0]["candidate_id"])["resource_used"]["evaluations"] == 2


def test_multi_candidate_invocation_cannot_spend_beyond_fixed_evaluation_cap(tmp_path, source_checkout):
    evaluator, worker, candidates, prerequisites = environment(tmp_path, source_checkout, count=2)
    prerequisites()
    q = queue(tmp_path, evaluator, worker)
    job = create(q, candidates, evaluations=1)
    snap = q.run_once(job["job_id"], worker_id="budgeted")["snapshot"]
    assert [trial["state"] for trial in snap["trials"]] == ["COMPLETED_PASS", "CANCELLED_RESOURCE_CAP"]
    assert snap["resources"]["known_evaluations"] == 1
    assert [evaluator.candidate(c["candidate_id"])["resource_used"]["evaluations"] for c in candidates] == [3, 2]


def test_abandoned_inflight_stage_is_unknown_and_never_recomputed(tmp_path, source_checkout, monkeypatch):
    evaluator, worker, candidates, prerequisites = environment(tmp_path, source_checkout)
    prerequisites()
    q = queue(tmp_path, evaluator, worker)
    job = create(q, candidates)
    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt("host gone after durable stage claim")
    monkeypatch.setattr(worker, "_execute", interrupted)
    with pytest.raises(KeyboardInterrupt):
        q.run_once(job["job_id"], worker_id="lost")
    assert q.snapshot(job["job_id"])["trials"][0]["state"] == "RUNNING"
    snap = q.run_once(job["job_id"], worker_id="recover")["snapshot"]
    assert snap["trials"][0]["state"] == "INTERRUPTED"
    assert snap["trials"][0]["terminal_result"]["resource_usage"]["wall_seconds"] is None
    assert snap["resources"]["accounting_complete"] is False
    assert snap["resources"]["evaluations"] is None
    assert snap["state"] == "DISABLED"
    assert snap["disabled_reason"] == "UNKNOWN_ACCOUNTING"
    assert evaluator.candidate(candidates[0]["candidate_id"])["receipt_count"] == 2


def test_os_owned_stage_survives_contenders_then_hard_stop_without_recomputation(tmp_path, source_checkout, monkeypatch):
    evaluator, worker, candidates, prerequisites = environment(tmp_path, source_checkout)
    prerequisites()
    q = queue(tmp_path, evaluator, worker)
    job = create(q, candidates)
    marker, config = tmp_path / "owner-entered.txt", tmp_path / "child-config.json"
    config.write_text(canonical({"base": str(tmp_path), "data": str(worker.data_root),
                                "registry": worker.dataset_allowlist, "job_id": job["job_id"],
                                "marker": str(marker)}))
    child = """
import json, sys
from pathlib import Path
from icarus_engine.ascendancy.aura_experiment_queue import AuraExperimentQueue
from icarus_engine.ascendancy.aura_stage_worker import AuraStageWorker
from icarus_engine.ascendancy.evaluator import EvaluatorCascade
config = json.loads(Path(sys.argv[1]).read_text())
evaluator = EvaluatorCascade(config['base'])
worker = AuraStageWorker(config['base'], evaluator=evaluator, data_root=config['data'],
                         dataset_allowlist=config['registry'])
def hold_after_durable_claim(*args, **kwargs):
    Path(config['marker']).write_text('actual native claim held by this process')
    sys.stdin.read()
    raise AssertionError('the hard-stopped owner must not resume')
worker._execute = hold_after_durable_claim
queue = AuraExperimentQueue(config['base'], evaluator=evaluator, stage_worker=worker)
queue.run_once(config['job_id'], worker_id='child-owner')
"""
    process = subprocess.Popen([sys.executable, "-c", child, str(config)],
                               cwd=Path(__file__).resolve().parents[1], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        deadline = time.monotonic() + 10
        while not marker.is_file() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(.01)
        assert marker.is_file(), "child did not reach the durable native claim"
        for index in range(3):
            waiting = q.run_once(job["job_id"], worker_id=f"process-contender-{index}")
            assert waiting["processed_count"] == 0
            assert waiting["snapshot"]["empty_attempts"] == 0
            assert waiting["snapshot"]["trials"][0]["owner_id"] == "child-owner"
        process.kill()
        process.communicate(timeout=5)
        def forbidden(*args, **kwargs):
            raise AssertionError("unknown interrupted work cannot be recomputed")
        monkeypatch.setattr(worker, "_execute", forbidden)
        recovered = q.run_once(job["job_id"], worker_id="after-process-death")["snapshot"]
        assert recovered["trials"][0]["state"] == "INTERRUPTED"
        assert recovered["resources"]["accounting_complete"] is False
        assert recovered["resources"]["evaluations"] is None
        assert recovered["disabled_reason"] == "UNKNOWN_ACCOUNTING"
        assert evaluator.candidate(candidates[0]["candidate_id"])["receipt_count"] == 2
    finally:
        if process.poll() is None:
            process.kill()
        process.communicate(timeout=5)


def test_lost_native_ack_recovers_only_retained_receipt(tmp_path, source_checkout, monkeypatch):
    evaluator, worker, candidates, prerequisites = environment(tmp_path, source_checkout)
    prerequisites()
    q = queue(tmp_path, evaluator, worker)
    job = create(q, candidates)
    original = evaluator.record
    def lost_ack(body):
        original(body)
        raise OSError("native receipt committed; acknowledgement lost")
    monkeypatch.setattr(evaluator, "record", lost_ack)
    result = q.run_once(job["job_id"], worker_id="lost-ack")
    assert result["snapshot"]["trials"][0]["state"] == "RUNNING"
    assert evaluator.candidate(candidates[0]["candidate_id"])["receipt_count"] == 3
    monkeypatch.setattr(evaluator, "record", original)
    def must_not_compute(*args, **kwargs):
        raise AssertionError("pending native receipt must not rerun scientific work")
    monkeypatch.setattr(worker, "_execute", must_not_compute)
    recovered = q.run_once(job["job_id"], worker_id="receipt-recovery")["snapshot"]
    assert recovered["trials"][0]["state"] == "COMPLETED_PASS"
    assert recovered["resources"]["evaluations"] == 1
    assert evaluator.candidate(candidates[0]["candidate_id"])["receipt_count"] == 3


def test_native_result_survives_queue_crash_before_retention(tmp_path, source_checkout, monkeypatch):
    evaluator, worker, candidates, prerequisites = environment(tmp_path, source_checkout)
    prerequisites()
    q = queue(tmp_path, evaluator, worker)
    job = create(q, candidates)
    original = q._retain_stage
    def lost(*args, **kwargs):
        raise KeyboardInterrupt("native returned before queue retained its reference")
    monkeypatch.setattr(q, "_retain_stage", lost)
    with pytest.raises(KeyboardInterrupt):
        q.run_once(job["job_id"], worker_id="lost")
    monkeypatch.setattr(q, "_retain_stage", original)
    def forbidden(*args, **kwargs):
        raise AssertionError("submitted stage must be read without invoking the runner")
    monkeypatch.setattr(worker, "run_candidate", forbidden)
    recovered = q.run_once(job["job_id"], worker_id="recover")["snapshot"]
    assert recovered["trials"][0]["state"] == "COMPLETED_PASS"
    assert recovered["resources"]["evaluations"] == 1
    assert evaluator.candidate(candidates[0]["candidate_id"])["receipt_count"] == 3


def test_trial_ledger_commit_before_ack_is_exactly_idempotent(tmp_path, source_checkout, monkeypatch):
    evaluator, worker, candidates, prerequisites = environment(tmp_path, source_checkout)
    prerequisites()
    q = queue(tmp_path, evaluator, worker)
    job = create(q, candidates)
    original = q.ledger.record_event
    def lost_ack(trial_id, event, *args, **kwargs):
        result = original(trial_id, event, *args, **kwargs)
        if event == "COMPLETED_PASS":
            raise OSError("trial ledger committed; queue did not see acknowledgement")
        return result
    monkeypatch.setattr(q.ledger, "record_event", lost_ack)
    with pytest.raises(OSError, match="trial ledger committed"):
        q.run_once(job["job_id"], worker_id="lost")
    monkeypatch.setattr(q.ledger, "record_event", original)
    recovered = q.run_once(job["job_id"], worker_id="recover")["snapshot"]
    assert recovered["state"] == "COMPLETE"
    assert recovered["trial_inventory"]["resources"]["evaluations"] == 1
    assert len([event for event in recovered["trial_inventory"]["trials"][0]["events"]
                if event["event"] == "COMPLETED_PASS"]) == 1


def test_concurrent_workers_claim_distinct_candidates_without_duplicate_native_work(tmp_path, source_checkout, monkeypatch):
    evaluator, worker, candidates, prerequisites = environment(tmp_path, source_checkout, count=2)
    prerequisites()
    q = queue(tmp_path, evaluator, worker)
    job = create(q, candidates, evaluations=2, controls={"max_concurrent_trials": 2})
    barrier = threading.Barrier(2)
    original = worker._execute
    def overlap(*args, **kwargs):
        barrier.wait(timeout=10)
        return original(*args, **kwargs)
    monkeypatch.setattr(worker, "_execute", overlap)
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda owner: q.run_once(job["job_id"], worker_id=owner, max_trials=1), ["one", "two"]))
    snap = q.snapshot(job["job_id"])
    assert [trial["state"] for trial in snap["trials"]] == ["COMPLETED_PASS", "COMPLETED_PASS"]
    assert snap["resources"]["evaluations"] == 2
    assert snap["trial_inventory"]["resources"]["evaluations"] == 2
    assert [evaluator.candidate(c["candidate_id"])["receipt_count"] for c in candidates] == [3, 3]


def test_busy_reservations_do_not_disable_or_preempt_an_active_worker(tmp_path, source_checkout, monkeypatch):
    evaluator, worker, candidates, prerequisites = environment(tmp_path, source_checkout, count=2)
    prerequisites()
    q = queue(tmp_path, evaluator, worker)
    job = create(q, candidates, evaluations=1)
    entered, release = threading.Event(), threading.Event()
    original = worker._execute
    def held(*args, **kwargs):
        entered.set()
        assert release.wait(10)
        return original(*args, **kwargs)
    monkeypatch.setattr(worker, "_execute", held)
    with ThreadPoolExecutor(max_workers=1) as pool:
        active = pool.submit(q.run_once, job["job_id"], worker_id="active", max_trials=1)
        assert entered.wait(10)
        for index in range(3):
            waiting = q.run_once(job["job_id"], worker_id=f"contender-{index}", max_trials=1)
            assert waiting["processed_count"] == 0
            assert waiting["snapshot"]["empty_attempts"] == 0
            assert waiting["snapshot"]["state"] == "ACTIVE"
            assert waiting["snapshot"]["trials"][1]["state"] == "PLANNED"
            assert waiting["snapshot"]["resources"]["accounting_complete"] is False
            assert waiting["snapshot"]["resources"]["evaluations"] is None
            assert waiting["snapshot"]["resources"]["known_evaluations"] == 0
        release.set()
        active.result(timeout=10)
    snap = q.run_once(job["job_id"], worker_id="after")["snapshot"]
    assert [trial["state"] for trial in snap["trials"]] == ["COMPLETED_PASS", "CANCELLED_RESOURCE_CAP"]


def test_operator_cancellation_retains_all_unstarted_trials(tmp_path, source_checkout):
    evaluator, worker, candidates, prerequisites = environment(tmp_path, source_checkout, count=2)
    prerequisites()
    q = queue(tmp_path, evaluator, worker)
    job = create(q, candidates)
    snap = q.cancel(job["job_id"], reason="operator ended this fixed study")
    assert snap["state"] == "CANCELLED"
    assert [trial["state"] for trial in snap["trials"]] == ["REFUSED", "REFUSED"]
    assert all(trial["terminal_result"]["reason"] == "OPERATOR_CANCELLED" for trial in snap["trials"])
    assert snap["trial_inventory"]["complete"] is True
    assert snap["resources"]["evaluations"] == 0
    assert q.run_once(job["job_id"], worker_id="after")["snapshot"] == snap


def test_actual_wall_overrun_is_recorded_without_clamping(tmp_path, source_checkout):
    evaluator, worker, candidates, prerequisites = environment(tmp_path, source_checkout, worker_timeout=.001)
    prerequisites()
    q = queue(tmp_path, evaluator, worker)
    job = create(q, candidates, wall=.001, controls={"stage_wall_seconds": .001})
    snap = q.run_once(job["job_id"], worker_id="short-deadline")["snapshot"]
    assert snap["resources"]["wall_seconds"] > .001
    assert snap["resource_overrun"] is True
    assert snap["state"] == "DISABLED"
    assert snap["disabled_reason"] == "RESOURCE_OVERRUN"


def test_incompatible_or_arbitrary_runner_cannot_dispatch(tmp_path, source_checkout):
    evaluator, worker, candidates, prerequisites = environment(tmp_path, source_checkout)
    prerequisites()
    with pytest.raises(ValueError, match="native"):
        queue(tmp_path, evaluator, object())
    q = queue(tmp_path, evaluator, worker)
    job = create(q, candidates, controls={"stage_wall_seconds": 1})
    with pytest.raises(ValueError, match="timeout"):
        q.run_once(job["job_id"], worker_id="too-slow")
    assert q.snapshot(job["job_id"])["trials"][0]["state"] == "PLANNED"


def test_event_chain_corruption_cannot_be_used_as_a_new_dispatch(tmp_path, source_checkout):
    evaluator, worker, candidates, prerequisites = environment(tmp_path, source_checkout)
    prerequisites()
    q = queue(tmp_path, evaluator, worker)
    job = create(q, candidates)
    q.run_once(job["job_id"], worker_id="done")
    with sqlite3.connect(q.path) as con:
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            con.execute("UPDATE events SET payload_json='{}'")
        con.execute("DROP TRIGGER aura_queue_event_update")
        con.execute("UPDATE events SET payload_json='{}' WHERE sequence=1")
    with pytest.raises(RuntimeError, match="integrity"):
        q.run_once(job["job_id"], worker_id="tampered")


def test_missing_retained_native_evidence_cannot_be_projected_as_verified(tmp_path, source_checkout):
    evaluator, worker, candidates, prerequisites = environment(tmp_path, source_checkout)
    prerequisites()
    q = queue(tmp_path, evaluator, worker)
    job = create(q, candidates)
    q.run_once(job["job_id"], worker_id="finished")
    worker.path.rename(worker.path.with_suffix(".missing"))
    with pytest.raises(RuntimeError, match="native.*integrity|integrity.*native"):
        q.snapshot(job["job_id"])
    from icarus_engine.ascendancy.aura_experiment_queue import AuraExperimentQueue
    with pytest.raises(RuntimeError, match="native.*integrity|integrity.*native"):
        AuraExperimentQueue.read_snapshot(tmp_path)


def test_readonly_missing_queue_does_not_create_files(tmp_path):
    assert importlib.util.find_spec("icarus_engine.ascendancy.aura_experiment_queue") is not None
    from icarus_engine.ascendancy.aura_experiment_queue import AuraExperimentQueue
    before = set(tmp_path.rglob("*"))
    assert AuraExperimentQueue.read_snapshot(tmp_path)["available"] is False
    assert set(tmp_path.rglob("*")) == before


def test_exact_native_lookup_after_128_actual_preflight_refusals(tmp_path, source_checkout):
    evaluator, worker, candidates, _ = environment(tmp_path, source_checkout, count=129)
    q = queue(tmp_path, evaluator, worker)
    job = create(q, [candidates[-1]])
    validator = NativeContractValidator(tmp_path, evaluator=evaluator, checkout_root=source_checkout[0],
                                        max_candidates=16)
    for _ in range(9):
        validator.run_once()
    smoke = AuraScientificWorker(tmp_path, evaluator=evaluator, data_root=worker.data_root,
                                 dataset_allowlist=worker.dataset_allowlist)
    for candidate in candidates:
        assert smoke.run_candidate(candidate["candidate_id"])["run"]["outcome"] == "PASS"
    signal = worker.data_root / "replay-signals-v1.json"
    absent = signal.with_suffix(".temporarily-absent")
    signal.rename(absent)
    try:
        for candidate in candidates[:-1]:
            refused = worker.run_candidate(candidate["candidate_id"], stage=STAGE)["run"]
            assert refused["submission_state"] == "BLOCKED"
            assert refused["resource_usage"]["evaluations"] == 0
    finally:
        absent.rename(signal)
    result = q.run_once(job["job_id"], worker_id="after-bounded-display-history")
    snap = result["snapshot"]
    bounded = AuraStageWorker.read_snapshot(tmp_path)
    assert (bounded["run_count"], bounded["returned_count"], bounded["truncated"]) == (129, 128, True)
    actual = AuraStageWorker.read_retained_run(tmp_path, candidates[-1]["candidate_id"], stage=STAGE)
    assert actual["run"]["outcome"] == "PASS"
    assert actual["run"]["run_id"] not in {row["run_id"] for row in bounded["runs"]}
    assert snap["state"] == "COMPLETE"
    assert evaluator.candidate(candidates[-1]["candidate_id"])["receipt_count"] == 3
    assert q.snapshot(job["job_id"]) == snap
    assert type(q).read_snapshot(tmp_path)["jobs"] == [snap]
    before = evaluator.snapshot()
    assert q.run_once(job["job_id"], worker_id="exact-completed-retry")["snapshot"] == snap
    assert evaluator.snapshot() == before


def test_retained_unknown_result_before_terminal_is_incomplete_and_blocks_new_claims(tmp_path, source_checkout, monkeypatch):
    evaluator, worker, candidates, prerequisites = environment(tmp_path, source_checkout, count=2)
    prerequisites()
    q = queue(tmp_path, evaluator, worker)
    job = create(q, candidates)
    def lost_host(*args, **kwargs):
        raise KeyboardInterrupt("after durable native claim")
    monkeypatch.setattr(worker, "_execute", lost_host)
    with pytest.raises(KeyboardInterrupt):
        q.run_once(job["job_id"], worker_id="original-owner", max_trials=1)
    recovered = worker.run_candidate(candidates[0]["candidate_id"], stage=STAGE)["run"]
    assert recovered["submission_state"] == "INTERRUPTED"
    assert recovered["resource_accounting_complete"] is False
    assert all(value is None for value in recovered["resource_usage"].values())
    retain = q._retain_stage
    def lost_after_result(*args, **kwargs):
        retain(*args, **kwargs)
        raise KeyboardInterrupt("after durable RESULT before TERMINAL")
    monkeypatch.setattr(q, "_retain_stage", lost_after_result)
    with pytest.raises(KeyboardInterrupt):
        q.run_once(job["job_id"], worker_id="retaining-owner", max_trials=1)
    observed = q.snapshot(job["job_id"])
    trial = observed["trials"][0]
    assert trial["inflight"] is None and trial["terminal_result"] is None
    assert trial["stage_results"][0]["resource_accounting_complete"] is False
    assert observed["resources"]["accounting_complete"] is False
    assert all(observed["resources"][key] is None for key in ("evaluations", "wall_seconds", "cost_units"))
    assert observed["resources"]["known_evaluations"] == 0
    assert observed["disabled_reason"] == "UNKNOWN_ACCOUNTING"
    assert type(q).read_snapshot(tmp_path)["jobs"][0] == observed
    # Hold the interrupted slot so a competing invocation cannot repair its
    # TERMINAL first. The already-retained unknown RESULT must gate claims.
    with q._owned(trial["trial_id"]):
        contender = q.run_once(job["job_id"], worker_id="other-candidate")
    assert contender["processed_count"] == 0
    assert contender["snapshot"]["trials"][1]["state"] == "PLANNED"
    assert worker.retained_run(candidates[1]["candidate_id"], stage=STAGE) is None
    assert [evaluator.candidate(candidate["candidate_id"])["receipt_count"] for candidate in candidates] == [2, 2]
    monkeypatch.setattr(q, "_retain_stage", retain)
    closed_attempt = q.run_once(job["job_id"], worker_id="terminal-recovery")["snapshot"]
    assert closed_attempt["trials"][0]["state"] == "INTERRUPTED"
    assert closed_attempt["resources"]["accounting_complete"] is False


def test_five_control_queue_closes_known_inconclusive_prerequisite_without_new_charge(tmp_path, source_checkout):
    from icarus_engine.ascendancy.aura_cli import prepare_campaign
    base = tmp_path / "campaign"
    manifest = prepare_campaign(base, checkout_root=source_checkout[0])
    evaluator = EvaluatorCascade(base)
    for candidate in manifest["candidates"]:
        evaluator.register_candidate(candidate)
    host = AuraStageWorker(base, evaluator=evaluator, data_root=base / "inputs",
                           dataset_allowlist=manifest["registry"])
    q = queue(base, evaluator, host)
    job = q.create(manifest["study_protocol"], [candidate["candidate_id"] for candidate in manifest["candidates"]],
                   max_trials_per_invocation=16)
    assert evaluator.snapshot()["receipt_count"] == 0
    NativeContractValidator(base, evaluator=evaluator, checkout_root=source_checkout[0], max_candidates=16).run_once()
    smoke = AuraScientificWorker(base, evaluator=evaluator, data_root=base / "inputs",
                                 dataset_allowlist=manifest["registry"])
    prior = {candidate["candidate_id"]: smoke.run_candidate(candidate["candidate_id"])["run"]
             for candidate in manifest["candidates"]}
    snap = q.run_once(job["job_id"], worker_id="five-actual-controls")["snapshot"]
    assert snap["state"] == "COMPLETE"
    assert snap["trial_inventory"]["complete"] is True
    assert [trial["state"] for trial in snap["trials"]] == [
        "COMPLETED_PASS", "REFUSED", "REFUSED", "COMPLETED_FAIL", "COMPLETED_FAIL"]
    assert snap["resources"]["evaluations"] == snap["trial_inventory"]["resources"]["evaluations"] == 6
    assert sum(trial["prior_native_usage"]["evaluations"] for trial in snap["trials"]) == 10
    assert evaluator.snapshot()["receipt_count"] == 16
    inconclusive = snap["trials"][2]
    actual = prior[inconclusive["candidate_id"]]
    assert actual["submission_state"] == "SUBMITTED" and actual["outcome"] == "INCONCLUSIVE"
    assert inconclusive["stage_results"] == []
    terminal = inconclusive["terminal_result"]
    assert terminal["reason"] == "PREREQUISITE_INCONCLUSIVE"
    assert terminal["resource_usage"]["evaluations"] == 0
    evidence = terminal["prerequisite_evidence"]
    for key in ("run_id", "candidate_id", "stage", "outcome", "receipt_id", "resource_usage"):
        assert evidence[key] == actual[key]
    assert evidence["submission_state"] == "SUBMITTED"
    assert snap["trial_inventory"]["trials"][2]["status"] == "REFUSED"
    assert type(q).read_snapshot(base)["jobs"][0] == snap
    before = evaluator.snapshot()
    for index in range(3):
        retried = q.run_once(job["job_id"], worker_id=f"known-screen-followup-{index}")
        assert retried["idempotent"] is True
        assert retried["snapshot"] == snap
    assert evaluator.snapshot() == before
    # An immutable terminal reference must not keep claiming verified prior
    # evidence if the actual retained prerequisite disappears.
    smoke.path.rename(smoke.path.with_suffix(".missing"))
    with pytest.raises(RuntimeError, match="prerequisite.*integrity|integrity.*prerequisite"):
        q.snapshot(job["job_id"])


_I45_SUBPROCESS = """
import json, os, sys
from pathlib import Path
from icarus_engine.ascendancy.aura_experiment_queue import AuraExperimentQueue
from icarus_engine.ascendancy.aura_stage_worker import AuraStageWorker
from icarus_engine.ascendancy.evaluator import EvaluatorCascade
config=json.loads(Path(sys.argv[1]).read_text())
evaluator=EvaluatorCascade(config['base'])
worker=AuraStageWorker(config['base'],evaluator=evaluator,data_root=config['data'],dataset_allowlist=config['registry'])
queue=AuraExperimentQueue(config['base'],evaluator=evaluator,stage_worker=worker)
if sys.argv[2]=='crash':
    def stop_before_queue_ack(job_id, ordinal, run):
        durable=worker.retained_run(config['cid'], stage=config['stage'])
        assert durable is not None and durable['run']==run
        assert queue._raw_snapshot(job_id)['trials'][ordinal]['stage_results']==[]
        path=Path(config['marker'])
        with path.open('w') as out:
            json.dump(run,out,sort_keys=True)
            out.flush()
            os.fsync(out.fileno())
        os._exit(71)
    queue._retain_stage=stop_before_queue_ack
else:
    def forbid(*a,**k):
        raise AssertionError('Native replay must not be started during recovery')
    worker._execute=forbid
    worker.run_candidate=forbid
snapshot=queue.run_once(config['job_id'],worker_id=sys.argv[2])['snapshot']
Path(config['recovery']).write_text(json.dumps(snapshot,sort_keys=True))
"""

def test_durable_publication_recovers_after_hard_exit(tmp_path, source_checkout):
    e,w,c,prerequisites=environment(tmp_path,source_checkout)
    prerequisites()
    q=queue(tmp_path,e,w)
    job=create(q,c)
    cid=c[0]['candidate_id']
    marker,recovery,cfg=(tmp_path/name for name in ('marker.json','recovered.json','child.json'))
    cfg.write_text(canonical(dict(base=str(tmp_path),data=str(w.data_root),registry=w.dataset_allowlist,
        job_id=job['job_id'],cid=cid,stage=STAGE,marker=str(marker),recovery=str(recovery))))
    proc=subprocess.run([sys.executable,'-c',_I45_SUBPROCESS,str(cfg),'crash'],capture_output=True,text=True,timeout=60)
    assert proc.returncode==71,(proc.returncode,proc.stderr,proc.stdout)
    original=json.loads(marker.read_text())
    assert original['receipt_id'] and original['submission_state']!='RUNNING'
    assert e.candidate(cid)['receipt_count']==3
    proc=subprocess.run([sys.executable,'-c',_I45_SUBPROCESS,str(cfg),'recover'],capture_output=True,text=True,timeout=60)
    assert proc.returncode==0,(proc.returncode,proc.stderr,proc.stdout)
    snap=json.loads(recovery.read_text())
    trial=snap['trials'][0]
    assert snap['state']=='COMPLETE' and trial['state']=='COMPLETED_PASS'
    assert len(trial['stage_results'])==1
    assert trial['stage_results'][0]['run_id']==original['run_id']
    assert trial['stage_results'][0]['receipt_id']==original['receipt_id']
    assert snap['resources']['accounting_complete'] and snap['resources']['evaluations']==1
    assert len([ev for ev in snap['trial_inventory']['trials'][0]['events'] if ev['event']=='COMPLETED_PASS'])==1
    assert e.candidate(cid)['receipt_count']==3
    assert w.retained_run(cid,stage=STAGE)['run']==original
    assert snap['execution_authorized'] is False
