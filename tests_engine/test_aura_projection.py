"""Read-only projections of real retained native measurements and failure states."""
from copy import deepcopy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess

import pytest

from icarus_engine.ascendancy.aura_worker import digest
from tests_engine.test_aura_campaign import run_prepared
from tests_engine.test_aura_stage_worker import setup_replay
from tests_engine.test_native_validation import source_checkout


def api():
    assert importlib.util.find_spec("icarus_engine.ascendancy.aura_projection") is not None, "read-only AURA projection is absent"
    from icarus_engine.ascendancy.aura_projection import build_projection, render_html
    return build_projection, render_html


def database_hashes(base):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (base / "research").glob("*.sqlite3")}


def retained_economic_replays(base, source_checkout, controls=("ordinary", "nonpositive_equity", "high_capital", "large_profit")):
    """Create only genuine native receipts, then remove the enrolled input files."""
    from icarus_engine.ascendancy.aura_stage_worker import AuraStageWorker
    from icarus_engine.ascendancy.aura_worker_adapter import AuraScientificWorker
    from icarus_engine.ascendancy.evaluator import EvaluatorCascade
    from icarus_engine.ascendancy.foundry import normalize_candidate
    from icarus_engine.ascendancy.native_validation import NativeContractValidator
    from tests_engine.test_aura_diagnostics import economic_replay_payload
    source, commit = source_checkout
    evaluator, cases = EvaluatorCascade(base), {}
    data = base / "enrolled-inputs"
    for control in controls:
        payload = economic_replay_payload(control)
        candidate = normalize_candidate({**payload["candidate"], "source_commit": commit, "title": control})
        evaluator.register_candidate(candidate)
        registry = {}
        for role, enrollment in payload["manifest"]["registrations"].items():
            registration = {**enrollment["registration"],
                            "relative_path": control + "/" + enrollment["registration"]["relative_path"]}
            path = data / registration["relative_path"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(payload["artifact_json"][role], encoding="utf-8")
            registry[enrollment["dataset_id"]] = registration
        cases[control] = {"candidate_id": candidate["candidate_id"], "registry": registry}
    validator = NativeContractValidator(base, evaluator=evaluator, checkout_root=source, max_candidates=len(cases))
    assert validator.run_once()["submitted_count"] == len(cases)
    for case in cases.values():
        kwargs = {"evaluator": evaluator, "data_root": data, "dataset_allowlist": case.pop("registry")}
        scientific = AuraScientificWorker(base, **kwargs)
        assert scientific.run_candidate(case["candidate_id"])["run"]["outcome"] == "PASS"
        stage = AuraStageWorker(base, **kwargs)
        result = stage.run_candidate(case["candidate_id"], stage="LOW_FIDELITY_REPLAY")
        assert result["submitted"] is True
        assert result["run"]["assessment_state"] == "measured"
        assert result["run"]["measurement_report"]["native_replays_completed"] == 8
        case["retained"] = AuraStageWorker.read_retained_run(base, case["candidate_id"], stage="LOW_FIDELITY_REPLAY")
    shutil.rmtree(data)
    assert not data.exists()
    assert evaluator.snapshot()["receipt_count"] == 3 * len(cases)
    return evaluator, cases


def forbid_native_execution(monkeypatch):
    from icarus_engine.ascendancy import aura_fitting_worker, aura_replay_worker, aura_stage_worker, aura_worker_adapter
    from icarus_engine.ascendancy.evaluator import EvaluatorCascade
    from icarus_engine.ascendancy.native_validation import NativeContractValidator
    def forbidden(*args, **kwargs):
        raise AssertionError("retained diagnostic consumers must not execute, initialize or issue receipts")
    for target, name in ((aura_replay_worker, "run_backtest"), (aura_fitting_worker.logit, "fit_newton"),
                         (aura_fitting_worker.logit, "predict_sign"), (aura_stage_worker.AuraStageWorker, "__init__"),
                         (aura_worker_adapter.AuraScientificWorker, "__init__"), (NativeContractValidator, "__init__"),
                         (EvaluatorCascade, "__init__"), (EvaluatorCascade, "record"), (subprocess, "Popen")):
        monkeypatch.setattr(target, name, forbidden)


def test_source_free_projection_preserves_all_native_economic_results(tmp_path, source_checkout, monkeypatch):
    from icarus_engine.ascendancy.aura_stage_worker import AuraStageWorker
    build, _ = api()
    evaluator, cases = retained_economic_replays(tmp_path, source_checkout)
    before, hashes = evaluator.snapshot(), database_hashes(tmp_path)
    forbid_native_execution(monkeypatch)
    result = build(tmp_path)
    assert result["status"] == "READY", result["issues"]
    assert result["sources"]["stages"]["status"] == "VERIFIED"
    assert result["summary"]["receipt_count"] == 12
    projected = {candidate["title"]: candidate for candidate in result["candidates"]}
    for control, case in cases.items():
        native = case["retained"]["run"]
        stage = next(row for row in projected[control]["stages"] if row["stage"] == "LOW_FIDELITY_REPLAY")
        assert len(stage["measurements"]) == 1
        measured = stage["measurements"][0]
        assert measured["integrity_status"] == "VERIFIED" and measured["native_receipt_verified"] is True
        assert measured["receipt_id"] == native["receipt_id"]
        assert measured["outcome"] == native["outcome"]
        assert measured["resource_usage"] == native["resource_usage"]
        assert measured["measurement_sha256"] == digest(native["measurement_report"])
        assert measured["native_replays_completed"] == 8
        for key, value in measured["metrics"].items():
            assert value == native["metrics"][key]
        assert AuraStageWorker.read_retained_run(tmp_path, case["candidate_id"], stage="LOW_FIDELITY_REPLAY") == case["retained"]
        if control == "nonpositive_equity":
            assert stage["status"] == "FAIL"
            assert measured["diagnostics"]["availability"] == "PARTIAL"
            assert measured["diagnostics"]["candidate"]["risk"]["net_change_currency"] == -7688
        else:
            assert measured["diagnostics"]["availability"] == "AVAILABLE"
    assert projected["ordinary"]["next_stage"] == "ABLATION"
    assert projected["nonpositive_equity"]["state"] == "HALTED_FAILED"
    assert evaluator.snapshot() == before
    assert database_hashes(tmp_path) == hashes


def test_missing_state_is_explicit_and_does_not_create_any_path(tmp_path):
    build, _ = api()
    base = tmp_path / "does-not-exist"
    result = build(base, clock=lambda: 1736121600)
    assert not base.exists()
    assert result["status"] == "EMPTY"
    assert result["summary"]["candidate_count"] == 0
    assert all(not result["sources"][name]["available"] for name in ("native", "contract", "smoke", "stages", "trials", "queue", "graph"))
    assert result["generated_at"] == "2025-01-06T00:00:00Z"
    assert result["read_only"] is True and result["automatic_execution_enabled"] is False
    assert result["market_performance_qualified"] is result["execution_authorized"] is result["production_decision_authorized"] is False
    assert result["projection_sha256"] == digest({k: v for k, v in result.items() if k != "projection_sha256"})


def test_connected_campaign_consumes_real_diagnostics_without_refitting_or_writes(tmp_path, source_checkout, monkeypatch):
    build, render = api()
    base = tmp_path / "campaign"
    manifest, evaluator, worker, outcomes = run_prepared(base, source_checkout[0])
    before, hashes = evaluator.snapshot(), database_hashes(base)
    from icarus_engine.ascendancy import aura_fitting_worker, aura_stage_worker, aura_worker_adapter
    def forbidden(*args, **kwargs):
        raise AssertionError("read-only projection must not execute or initialize native workers")
    monkeypatch.setattr(aura_fitting_worker.logit, "fit_newton", forbidden)
    monkeypatch.setattr(aura_fitting_worker.logit, "predict_sign", forbidden)
    monkeypatch.setattr(aura_stage_worker.AuraStageWorker, "__init__", forbidden)
    monkeypatch.setattr(aura_worker_adapter.AuraScientificWorker, "__init__", forbidden)
    result = build(base, clock=lambda: 1736121700)
    assert result["status"] == "READY", result["issues"]
    assert result["summary"]["candidate_count"] == 5
    assert result["summary"]["receipt_count"] == 16
    controls = {c["control"]: c for c in result["candidates"]}
    good = controls["positive_signal"]
    assert good["next_stage"] == "OOS"
    stages = {s["stage"]: s for s in good["stages"]}
    assert stages["LOW_FIDELITY_REPLAY"]["measurements"][0]["diagnostics"]["candidate"]["risk"]["initial_equity"] == 600000
    assert stages["WALK_FORWARD"]["measurements"][0]["diagnostics"]["augmented"]["row_count"] == 24
    assert stages["WALK_FORWARD"]["measurements"][0]["artifacts"]["model_count"] == 4
    assert stages["WALK_FORWARD"]["measurements"][0]["source"]["registrations"][0]["provenance_sha256"]
    assert stages["WALK_FORWARD"]["measurements"][0]["source"]["registrations"][0]["data_kind"] == "synthetic_fixture"
    assert stages["OOS"]["status"] == "NOT_RUN"
    assert controls["null_association"]["state"] == "HALTED_FAILED"
    assert controls["degenerate_labels"]["stages"][1]["status"] == "INCONCLUSIVE"
    duplicate = {s["stage"]: s for s in controls["duplicate_score"]["stages"]}["ABLATION"]
    assert duplicate["status"] == "FAIL"
    assert duplicate["measurements"][0]["metrics"]["additional_feature_contribution_supported"] is False
    assert duplicate["measurements"][0]["raw_fitting_outcome"] == "PASS"
    assert result["freshness"]["live_feed_verified"] is False
    assert len(json.dumps(result)) < 250000
    assert evaluator.snapshot() == before and database_hashes(base) == hashes
    assert "aura-projection-data" in render(result)


@pytest.mark.parametrize("table,sql,source", [
    ("ascendancy_evaluator.sqlite3", "UPDATE receipts SET semantic_json='{' WHERE stage='SMOKE_NULLS'", "native"),
    ("ascendancy_evaluator.sqlite3", "UPDATE candidates SET stage_index=6", "native"),
    ("aura_scientific_runs.sqlite3", "DROP TRIGGER IF EXISTS artifacts_no_update; UPDATE artifacts SET report_json='{}'", "smoke"),
    ("aura_stage_runs.sqlite3", "DROP TRIGGER IF EXISTS artifacts_no_update; UPDATE artifacts SET report_json='{}'", "stages"),
])
def test_corruption_stays_visible_without_recreating_or_repairing_state(tmp_path, source_checkout, table, sql, source):
    build, _ = api()
    worker, evaluator, candidate, _, _ = setup_replay(tmp_path, source_checkout)
    worker.run_candidate(candidate["candidate_id"], stage="LOW_FIDELITY_REPLAY")
    path = tmp_path / "research" / table
    with sqlite3.connect(path) as con:
        for row in con.execute("SELECT name FROM sqlite_master WHERE type='trigger'").fetchall():
            con.execute('DROP TRIGGER "' + row[0].replace('"', '""') + '"')
        con.executescript(sql)
    hashes = database_hashes(tmp_path)
    result = build(tmp_path)
    assert result["status"] == "DEGRADED"
    assert result["sources"][source]["status"] == "CORRUPT"
    assert result["sources"][source]["reason"]
    assert result["issues"] and database_hashes(tmp_path) == hashes


def test_pending_submission_and_running_unknown_usage_are_not_success(tmp_path, source_checkout, monkeypatch):
    build, _ = api()
    worker, evaluator, candidate, _, _ = setup_replay(tmp_path, source_checkout)
    def lost(*args, **kwargs):
        raise KeyboardInterrupt("host stopped")
    monkeypatch.setattr(worker, "_execute", lost)
    with pytest.raises(KeyboardInterrupt):
        worker.run_candidate(candidate["candidate_id"], stage="LOW_FIDELITY_REPLAY")
    first = build(tmp_path)
    run = next(s for s in first["candidates"][0]["stages"] if s["stage"] == "LOW_FIDELITY_REPLAY")["measurements"][0]
    assert run["submission_state"] == "RUNNING"
    assert run["resource_usage"]["evaluations"] is None
    assert run["resource_accounting_complete"] is False
    assert first["candidates"][0]["next_stage"] == "LOW_FIDELITY_REPLAY"
    worker.run_candidate(candidate["candidate_id"], stage="LOW_FIDELITY_REPLAY")
    second = build(tmp_path)
    run = next(s for s in second["candidates"][0]["stages"] if s["stage"] == "LOW_FIDELITY_REPLAY")["measurements"][0]
    assert run["submission_state"] == "INTERRUPTED" and run["resource_usage"]["wall_seconds"] is None
    assert second["candidates"][0]["unsubmitted_attempt_usage"]["evaluations"] is None
    assert second["candidates"][0]["resource_usage_scope"] == "native_submitted_receipts"


def test_rehashed_contract_report_cannot_change_the_native_contract_identity(tmp_path, source_checkout):
    build, _ = api()
    setup_replay(tmp_path, source_checkout)
    from icarus_engine.ascendancy.native_validation import _artifact_hash
    from icarus_engine.ascendancy.aura_worker import canonical
    with sqlite3.connect(tmp_path / "research" / "ascendancy_native_validation.sqlite3") as con:
        row = con.execute("SELECT run_id,report_json,receipt_json FROM runs").fetchone()
        report = json.loads(row[1])
        report["evaluation_contract_hash"] = "0" * 64
        raw = canonical(report)
        con.execute("UPDATE runs SET report_json=?,artifact_sha256=? WHERE run_id=?", (raw, _artifact_hash(raw, row[2]), row[0]))
    result = build(tmp_path)
    assert result["sources"]["contract"]["status"] == "CORRUPT"
    assert result["sources"]["native"]["status"] == "VERIFIED"
    assert result["status"] == "DEGRADED"


def test_retained_pending_pass_is_not_presented_as_native_progression(tmp_path, source_checkout, monkeypatch):
    build, _ = api()
    worker, evaluator, candidate, _, _ = setup_replay(tmp_path, source_checkout)
    def unavailable(*args, **kwargs):
        raise OSError("evaluator submission unavailable")
    monkeypatch.setattr(evaluator, "record", unavailable)
    with pytest.raises(OSError, match="submission unavailable"):
        worker.run_candidate(candidate["candidate_id"], stage="LOW_FIDELITY_REPLAY")
    before = database_hashes(tmp_path)
    projected = build(tmp_path)
    status = next(s for s in projected["candidates"][0]["stages"] if s["stage"] == "LOW_FIDELITY_REPLAY")
    assert status["status"] == "PENDING"
    assert status["measurements"][0]["outcome"] == "PASS"
    assert status["measurements"][0]["native_receipt_verified"] is False
    assert projected["candidates"][0]["next_stage"] == "LOW_FIDELITY_REPLAY"
    assert projected["candidates"][0]["resource_used"]["evaluations"] == 2
    assert projected["candidates"][0]["unsubmitted_attempt_usage"]["evaluations"] == 1
    assert database_hashes(tmp_path) == before


def test_bounded_candidate_listing_reports_the_retained_denominator(tmp_path, monkeypatch):
    build, _ = api()
    from icarus_engine.ascendancy.evaluator import EvaluatorCascade
    from tests_engine.test_ascendancy_evaluator import _candidate
    evaluator = EvaluatorCascade(tmp_path)
    for index in range(129):
        evaluator.register_candidate(_candidate(title=f"bounded-candidate-{index}"))
    result = build(tmp_path)
    assert len(result["candidates"]) == 128
    assert result["summary"]["candidate_count"] == 129
    assert result["sources"]["native"]["status"] == "TRUNCATED"
    assert result["sources"]["native"]["truncated"] is True
    assert result["status"] == "DEGRADED"
    from icarus_engine.ascendancy import aura_projection
    monkeypatch.setattr(aura_projection, "MAX_PROJECTION_BYTES", 50000)
    bounded = build(tmp_path)
    assert bounded["summary"]["candidate_count"] == 129
    assert bounded["summary"]["returned_candidate_count"] == 0
    assert bounded["omitted_details"]["candidate_count"] == 128
    assert len(json.dumps(bounded)) < 50000
    assert any(issue["code"] == "OUTPUT_BYTE_LIMIT" for issue in bounded["issues"])


def test_retained_read_limit_is_not_reported_as_corrupt_science(tmp_path):
    build, _ = api()
    from icarus_engine.ascendancy.aura_trial_ledger import AuraTrialLedger
    from tests_engine.test_aura_trial_ledger import protocol, proposals
    ledger = AuraTrialLedger(tmp_path)
    for index in range(33):
        ledger.freeze_study({**protocol(), "name": f"fixed-study-{index}"}, proposals(1))
    result = build(tmp_path)
    assert result["sources"]["trials"]["status"] == "LIMIT_EXCEEDED"
    assert result["sources"]["trials"]["truncated"] is True
    assert result["trials"] == [] and result["status"] == "DEGRADED"
    assert result["summary"]["planned_trial_count"] is result["summary"]["terminal_trial_count"] is None


def test_changed_database_snapshot_is_explicitly_stale(tmp_path, monkeypatch):
    build, _ = api()
    from icarus_engine.ascendancy import aura_projection
    fingerprints = iter([{"native": (100, 1)}, {"native": (200, 2)}])
    monkeypatch.setattr(aura_projection, "_fingerprint", lambda base: next(fingerprints))
    result = build(tmp_path)
    assert result["status"] == "STALE"
    assert result["freshness"]["state"] == "changed_during_read"
    assert any(row["code"] == "SNAPSHOT_CHANGED_DURING_READ" for row in result["issues"])


def test_fingerprint_records_missing_files_and_equates_only_empty_wal(tmp_path):
    from icarus_engine.ascendancy.aura_projection import FILES, _fingerprint
    base = tmp_path / "uncreated-state"
    name = FILES["native"]
    missing = _fingerprint(base)
    assert len(missing) == 2 * len(FILES)
    assert missing[name] == ("missing",)
    assert missing[name + "-wal"] == ("no_wal_frames",)
    assert not base.exists()
    research = base / "research"
    research.mkdir(parents=True)
    journal = research / (name + "-wal")
    journal.write_bytes(b"")
    assert _fingerprint(base) == missing
    journal.write_bytes(b"retained WAL bytes")
    nonempty = _fingerprint(base)
    assert nonempty[name + "-wal"][0] == "present"
    assert nonempty != missing
    journal.write_bytes(b"changed retained WAL bytes")
    assert _fingerprint(base) != nonempty
    journal.unlink()
    assert _fingerprint(base) == missing
    (research / name).write_bytes(b"")
    assert _fingerprint(base)[name][0] == "present"
    assert _fingerprint(base) != missing


def test_actual_readonly_projection_keeps_empty_wal_freshness_and_database_bytes(tmp_path):
    build, _ = api()
    from icarus_engine.ascendancy.aura_projection import _fingerprint
    from icarus_engine.ascendancy.evaluator import EvaluatorCascade
    from tests_engine.test_ascendancy_evaluator import _candidate
    EvaluatorCascade(tmp_path).register_candidate(_candidate(title="readonly-wal-control"))
    before, hashes = _fingerprint(tmp_path), database_hashes(tmp_path)
    result = build(tmp_path)
    assert result["status"] == "READY", result["issues"]
    assert result["freshness"]["state"] == "retained_snapshot"
    assert _fingerprint(tmp_path) == before
    assert database_hashes(tmp_path) == hashes


def test_queue_projection_keeps_all_trials_and_prior_usage_separate(tmp_path, source_checkout):
    build, _ = api()
    from tests_engine.test_aura_experiment_queue import environment, queue, create
    evaluator, worker, candidates, prerequisites = environment(tmp_path, source_checkout, count=2)
    q = queue(tmp_path, evaluator, worker)
    job = create(q, candidates)
    prerequisites()
    q.run_once(job["job_id"], worker_id="projection-control")
    before = database_hashes(tmp_path)
    result = build(tmp_path)
    assert result["status"] == "READY", result["issues"]
    study = result["trials"][0]
    assert study["planned_count"] == study["terminal_count"] == 2
    assert len(study["trials"]) == 2 and study["complete"] is True
    queued = result["queue"][0]
    assert queued["resources"]["evaluations"] == 2
    assert [t["prior_native_usage"]["evaluations"] for t in queued["trials"]] == [2, 2]
    assert queued["resource_scope"] == "queued_native_stages_only"
    assert database_hashes(tmp_path) == before


def test_unknown_trial_resources_and_corrupt_queue_are_explicit(tmp_path):
    build, _ = api()
    from icarus_engine.ascendancy.aura_trial_ledger import AuraTrialLedger
    from tests_engine.test_aura_trial_ledger import protocol, proposals, usage
    ledger = AuraTrialLedger(tmp_path)
    study = ledger.freeze_study(protocol(), proposals(1))
    trial = ledger.claim_trial(study["study_id"], 0, proposals(1)[0]["proposal_sha256"], worker_id="lost")
    ledger.record_event(trial["trial_id"], "RUNNING", "attempt", [], usage())
    ledger.record_event(trial["trial_id"], "INTERRUPTED", "attempt", ["reason:host-stopped"],
                        {"evaluations": None, "wall_seconds": None, "cost_units": None, "accounting_complete": False})
    ledger.close_study(study["study_id"])
    result = build(tmp_path)
    assert result["trials"][0]["resources"]["evaluations"] is None
    assert result["trials"][0]["trials"][0]["status"] == "INTERRUPTED"
    (tmp_path / "research" / "aura_experiment_queue.sqlite3").write_text("unreadable")
    bad = build(tmp_path)
    assert bad["sources"]["queue"]["status"] == "CORRUPT"
    assert bad["status"] == "DEGRADED"


def test_invalid_graph_is_an_explicit_independent_failure(tmp_path):
    build, _ = api()
    result = build(tmp_path, graph={"execution_authorized": True})
    assert result["sources"]["graph"]["status"] in {"CORRUPT", "UNAVAILABLE"}
    assert result["sources"]["native"]["status"] == "MISSING"
    assert result["execution_authorized"] is False


def test_real_source_bound_graph_is_consumed_without_promoting_inspection(tmp_path):
    build, _ = api()
    from icarus_engine.ascendancy.aura_capability_graph import build_federation_graph, analyze_gaps
    graph = build_federation_graph()
    expected = analyze_gaps(graph)
    result = build(tmp_path / "missing", graph=graph)
    assert result["sources"]["graph"]["status"] == "VERIFIED"
    assert result["graph"]["graph_sha256"] == graph["graph_sha256"]
    assert result["graph"]["gaps"] == expected
    assert result["graph"]["gaps"]["status_counts"]["integrated"] == 0
    assert result["graph"]["gaps"]["status_counts"]["qualified"] == 0
    assert not (tmp_path / "missing").exists()
    graph["nodes"][0]["status"] = "qualified"
    broken = build(tmp_path / "missing", graph=graph)
    assert broken["sources"]["graph"]["status"] == "CORRUPT"


def test_html_escapes_script_terminators_and_rejects_changed_projection(tmp_path):
    build, render = api()
    from icarus_engine.ascendancy.evaluator import EvaluatorCascade
    from tests_engine.test_ascendancy_evaluator import _candidate
    evil = '</script><img src=x onerror="globalThis.auraInjected=true">\u2028&'
    EvaluatorCascade(tmp_path).register_candidate(_candidate(title=evil))
    result = build(tmp_path)
    html = render(result)
    assert evil not in html and "\\u003c/script\\u003e" in html
    assert "innerHTML" not in html and "Content-Security-Policy" in html
    changed = deepcopy(result)
    changed["execution_authorized"] = True
    with pytest.raises(ValueError):
        render(changed)


def test_unrelated_candidate_metadata_does_not_break_the_projection(tmp_path):
    build, _ = api()
    from icarus_engine.ascendancy.evaluator import EvaluatorCascade
    from tests_engine.test_ascendancy_evaluator import _candidate
    EvaluatorCascade(tmp_path).register_candidate(_candidate(metadata={"aura_campaign": True}))
    result = build(tmp_path)
    assert result["status"] == "READY"
    assert result["candidates"][0]["control"] is None


def test_actual_rendered_campaign_filters_compares_and_never_requests_network(tmp_path, source_checkout):
    build, render = api()
    run_prepared(tmp_path / "campaign", source_checkout[0])
    result = build(tmp_path / "campaign")
    result["candidates"][0]["title"] = '</script><img src=x onerror="globalThis.auraInjected=true">'
    result["projection_sha256"] = digest({k: v for k, v in result.items() if k != "projection_sha256"})
    page = tmp_path / "aura.html"
    page.write_text(render(result), encoding="utf-8")
    driver = Path(__file__).with_name("test_aura_projection_browser.cjs")
    node = os.environ.get("CODEX_PRIMARY_RUNTIME_NODE") or shutil.which("node")
    if not node:
        if os.environ.get("ICARUS_REQUIRE_AURA_BROWSER") == "1":
            pytest.fail("required Node browser runtime is unavailable")
        pytest.skip("Node browser runtime unavailable")
    env = dict(os.environ)
    if env.get("CODEX_PRIMARY_RUNTIME_NODE_MODULES"):
        env["NODE_PATH"] = env["CODEX_PRIMARY_RUNTIME_NODE_MODULES"]
    output = subprocess.run([node, str(driver), str(page), str(tmp_path / "browser")],
                            capture_output=True, text=True, env=env, timeout=30)
    if output.returncode == 77 and os.environ.get("ICARUS_REQUIRE_AURA_BROWSER") != "1":
        pytest.skip(output.stderr.strip())
    assert output.returncode == 0, output.stdout + output.stderr
    proof = json.loads(output.stdout)
    assert proof["candidate_count"] == 5 and proof["network_requests"] == 0
    assert proof["errors"] == [] and proof["comparison_verified"] is True
    assert (tmp_path / "browser" / "aura-desktop.png").is_file()
