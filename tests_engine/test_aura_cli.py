from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys

import pytest

from icarus_engine.ascendancy.evaluator import EvaluatorCascade
from icarus_engine.ascendancy.foundry import CandidateFoundry
from tests_engine.test_ascendancy_evaluator import _candidate
from tests_engine.test_native_validation import source_checkout


FIXTURES = Path(__file__).parent / "fixtures" / "aura" / "worker"


def _invoke(*args):
    result = subprocess.run(
        [sys.executable, "-m", "icarus_engine.ascendancy.aura_cli", *map(str, args)],
        capture_output=True, text=True, timeout=30,
    )
    try:
        body = json.loads(result.stdout)
    except ValueError:
        pytest.fail(f"CLI did not return JSON: {result.stdout!r}; stderr={result.stderr!r}")
    assert "Traceback (most recent call last)" not in result.stderr
    return result.returncode, body


def _demo(base, source):
    return _invoke("demo", "--base-dir", base, "--checkout-root", source,
                   "--data-root", FIXTURES)


def test_source_free_cli_diagnostics_preserve_economic_domains_and_reject_tampering(
    tmp_path, source_checkout, monkeypatch, capsys,
):
    from icarus_engine.ascendancy.aura_cli import main
    from icarus_engine.ascendancy.aura_projection import build_projection
    from icarus_engine.ascendancy.aura_stage_worker import AuraStageWorker
    from tests_engine.test_aura_projection import database_hashes, forbid_native_execution, retained_economic_replays
    evaluator, cases = retained_economic_replays(tmp_path, source_checkout)
    before, hashes = evaluator.snapshot(), database_hashes(tmp_path)
    forbid_native_execution(monkeypatch)
    capsys.readouterr()
    for control in ("nonpositive_equity", "ordinary", "high_capital", "large_profit"):
        case = cases[control]
        code = main(["diagnostics", "--base-dir", str(tmp_path), "--candidate-id", case["candidate_id"],
                     "--stage", "LOW_FIDELITY_REPLAY"])
        body = json.loads(capsys.readouterr().out)
        assert code == 0 and body["status"] == "READ", body
        diagnostics = body["diagnostics"]
        assert diagnostics["availability"] == ("PARTIAL" if control == "nonpositive_equity" else "AVAILABLE")
        assert diagnostics["candidate"]["cost_sensitivity"]["base_net_profit"] == case["retained"]["run"]["metrics"]["candidate_net_profit"]
        assert diagnostics["execution_authorized"] is False
        if control == "nonpositive_equity":
            risk = diagnostics["candidate"]["risk"]
            assert risk["net_change_currency"] == -7688
            assert risk["empirical_upper_tail_mean_loss"] is None
            assert risk["unavailable_quantities"]["empirical_upper_tail_mean_loss"]["code"] == "NONPOSITIVE_INCREMENT_BASE"
        assert AuraStageWorker.read_retained_run(tmp_path, case["candidate_id"], stage="LOW_FIDELITY_REPLAY") == case["retained"]
    assert evaluator.snapshot() == before and database_hashes(tmp_path) == hashes

    # A genuine alteration of the native artifact still fails retained integrity.
    selected = cases["nonpositive_equity"]
    with sqlite3.connect(tmp_path / "research" / "aura_stage_runs.sqlite3") as con:
        con.execute("DROP TRIGGER aura_stage_artifact_update")
        con.execute("UPDATE artifacts SET report_json='{}' WHERE run_id=?", (selected["retained"]["run"]["run_id"],))
    tampered_hashes = database_hashes(tmp_path)
    code = main(["diagnostics", "--base-dir", str(tmp_path), "--candidate-id", selected["candidate_id"],
                 "--stage", "LOW_FIDELITY_REPLAY"])
    body = json.loads(capsys.readouterr().out)
    assert code == 2 and body["status"] == "ERROR"
    assert "artifact" in body["error"]
    assert build_projection(tmp_path)["sources"]["stages"]["status"] == "CORRUPT"
    assert evaluator.snapshot() == before and database_hashes(tmp_path) == tampered_hashes


def test_demo_executes_native_contract_and_science_with_positive_and_null_controls(
    tmp_path, source_checkout,
):
    source, _ = source_checkout
    base = tmp_path / "experiment"
    code, result = _demo(base, source)
    assert code == 0, result
    assert result["status"] == "DEMONSTRATED"
    assert result["synthetic_fixture"] is True
    assert result["execution_authorized"] is False
    assert result["production_decision_authorized"] is False
    assert len(result["experiments"]) == 2
    observed = {x["control"]: x for x in result["experiments"]}
    assert observed["positive_signal"]["candidate"]["next_stage"] == "LOW_FIDELITY_REPLAY"
    assert observed["null_feature"]["candidate"]["state"] == "HALTED_FAILED"
    cascade = EvaluatorCascade(base)
    assert cascade.snapshot()["receipt_count"] == 4
    assert all(x["candidate"]["resource_used"]["evaluations"] == 2 for x in observed.values())
    assert all(x["candidate"]["qualified_shadow"] is False for x in observed.values())


def test_demo_retry_recovers_same_candidates_without_duplicate_evaluations(tmp_path, source_checkout):
    source, _ = source_checkout
    base = tmp_path / "experiment"
    first_code, first = _demo(base, source)
    second_code, second = _demo(base, source)
    assert first_code == second_code == 0, (first, second)
    assert [x["candidate"]["candidate_id"] for x in first["experiments"]] == [
        x["candidate"]["candidate_id"] for x in second["experiments"]
    ]
    assert EvaluatorCascade(base).snapshot()["receipt_count"] == 4
    assert all(x["idempotent"] for x in second["experiments"])


@pytest.mark.parametrize("registration", ["cli", "foundry", "evaluator"])
def test_demo_retry_refuses_unrelated_native_candidates_without_mutation(
    tmp_path, source_checkout, registration,
):
    source, commit = source_checkout
    base = tmp_path / "experiment"
    code, first = _demo(base, source)
    assert code == 0, first
    unrelated = _candidate(source_commit=commit, title="Independent registered research")
    if registration == "cli":
        candidate_file = tmp_path / "unrelated.json"
        candidate_file.write_text(json.dumps(unrelated))
        code, registered = _invoke("register", "--base-dir", base, candidate_file)
        assert code == 0, registered
    elif registration == "foundry":
        CandidateFoundry(base).register(unrelated)
    else:
        EvaluatorCascade(base).register_candidate(unrelated)
    foundry = CandidateFoundry(base)
    evaluator = EvaluatorCascade(base)
    before_foundry = foundry.snapshot()
    before_evaluator = evaluator.snapshot()
    if registration != "foundry":
        before_candidate = evaluator.candidate(unrelated["candidate_id"])
        assert before_candidate["next_stage"] == "CONTRACT_VALIDATION"
        assert before_candidate["receipt_count"] == 0
        assert before_candidate["resource_used"]["evaluations"] == 0

    code, result = _demo(base, source)

    assert code == 2, result
    assert result["status"] == "ERROR"
    assert "unrelated" in result["error"].lower()
    assert result["execution_authorized"] is False
    assert result["production_decision_authorized"] is False
    assert foundry.snapshot() == before_foundry
    assert evaluator.snapshot() == before_evaluator
    if registration != "foundry":
        assert evaluator.candidate(unrelated["candidate_id"]) == before_candidate


def test_partial_demo_with_unrelated_candidates_refuses_before_registering_controls(
    tmp_path, source_checkout,
):
    source, commit = source_checkout
    complete = tmp_path / "complete"
    code, result = _demo(complete, source)
    assert code == 0, result
    partial = tmp_path / "partial"
    partial.mkdir()
    (partial / "aura_demo_manifest.json").write_bytes(
        (complete / "aura_demo_manifest.json").read_bytes()
    )
    candidate_file = tmp_path / "unrelated.json"
    candidate_file.write_text(json.dumps(_candidate(source_commit=commit)))
    code, registered = _invoke("register", "--base-dir", partial, candidate_file)
    assert code == 0, registered
    foundry = CandidateFoundry(partial)
    evaluator = EvaluatorCascade(partial)
    before_foundry = foundry.snapshot()
    before_evaluator = evaluator.snapshot()
    before_files = sorted(path.relative_to(partial) for path in partial.rglob("*"))

    code, result = _demo(partial, source)

    assert code == 2, result
    assert result["status"] == "ERROR"
    assert "unrelated" in result["error"].lower()
    assert foundry.snapshot() == before_foundry
    assert evaluator.snapshot() == before_evaluator
    assert sorted(path.relative_to(partial) for path in partial.rglob("*")) == before_files


@pytest.mark.parametrize("interruption", [
    "manifest", "empty_databases", "foundry", "registered", "contract_validated",
])
def test_demo_resumes_legitimate_partial_native_state(tmp_path, source_checkout, interruption):
    source, _ = source_checkout
    complete = tmp_path / "complete"
    code, first = _demo(complete, source)
    assert code == 0, first
    candidate = EvaluatorCascade(complete).candidate_definition(
        first["experiments"][0]["candidate"]["candidate_id"]
    )
    partial = tmp_path / "partial"
    partial.mkdir()
    (partial / "aura_demo_manifest.json").write_bytes(
        (complete / "aura_demo_manifest.json").read_bytes()
    )
    if interruption == "empty_databases":
        (partial / "research").mkdir()
        for filename in ("ascendancy_candidates.sqlite3", "ascendancy_evaluator.sqlite3"):
            (partial / "research" / filename).touch()
    elif interruption == "foundry":
        CandidateFoundry(partial).register(candidate)
    elif interruption in {"registered", "contract_validated"}:
        candidate_file = tmp_path / "candidate.json"
        candidate_file.write_text(json.dumps(candidate))
        code, registered = _invoke("register", "--base-dir", partial, candidate_file)
        assert code == 0, registered
        if interruption == "contract_validated":
            code, checked = _invoke("validate-contracts", "--base-dir", partial,
                                    "--checkout-root", source)
            assert code == 0, checked
            assert checked["submitted_count"] == 1

    code, result = _demo(partial, source)

    assert code == 0, result
    assert result["status"] == "DEMONSTRATED"
    assert result["evaluator_receipt_count"] == 4
    assert all(x["candidate"]["resource_used"]["evaluations"] == 2
               for x in result["experiments"])
    assert CandidateFoundry(partial).snapshot()["candidate_count"] == 2


def test_demo_refuses_existing_unrelated_runtime_directory(tmp_path, source_checkout):
    source, _ = source_checkout
    base = tmp_path / "runtime"
    base.mkdir()
    sentinel = base / "existing.txt"
    sentinel.write_text("keep")
    code, result = _demo(base, source)
    assert code == 2
    assert result["status"] == "ERROR"
    assert sentinel.read_text() == "keep"
    assert not (base / "research").exists()


def test_operator_run_requires_independent_registry_and_preserves_stage(tmp_path, source_checkout):
    source, _ = source_checkout
    base = tmp_path / "experiment"
    code, demo = _demo(base, source)
    assert code == 0, demo
    candidate_id = demo["experiments"][0]["candidate"]["candidate_id"]
    registry = tmp_path / "empty_registry.json"
    registry.write_text("{}")
    code, result = _invoke("run", "--base-dir", base, "--data-root", FIXTURES,
                           "--registry", registry, "--candidate-id", candidate_id)
    assert code == 2
    assert result["status"] in {"BLOCKED", "ERROR"}
    assert EvaluatorCascade(base).snapshot()["receipt_count"] == 4


def test_registration_rejects_duplicate_json_fields_without_creating_ledgers(tmp_path):
    body = tmp_path / "candidate.json"
    body.write_text('{"origin":"human","origin":"foreign_lens"}')
    base = tmp_path / "state"
    code, result = _invoke("register", "--base-dir", base, body)
    assert code == 2
    assert "duplicate" in result["error"].lower()
    assert not (base / "research").exists()


def test_registration_reports_oversized_numeric_budget_without_creating_ledgers(tmp_path):
    candidate = _candidate()
    candidate["resource_budget"]["max_cost_units"] = 10 ** 400
    body = tmp_path / "candidate.json"
    body.write_text(json.dumps(candidate), encoding="utf-8")
    base = tmp_path / "state"

    code, result = _invoke("register", "--base-dir", base, body)

    assert code == 2
    assert result["schema_version"] == "icarus-aura-command-v1"
    assert result["status"] == "ERROR"
    assert result["error_type"] == "OverflowError"
    assert result["error"]
    assert result["execution_authorized"] is False
    assert result["production_decision_authorized"] is False
    assert not base.exists()


def test_enrolled_fixture_bytes_survive_fresh_autocrlf_checkout(tmp_path, source_checkout):
    source, _ = source_checkout
    relative = Path("tests_engine/fixtures/aura")
    shutil.copytree(FIXTURES.parent, source / relative)
    def git(*args):
        return subprocess.run(["git", *map(str, args)], check=True, capture_output=True,
                              text=True, encoding="utf-8", timeout=10)
    git("-C", source, "add", relative)
    git("-C", source, "commit", "-qm", "enrolled fixture")
    checkout = tmp_path / "autocrlf-checkout"
    git("clone", "-q", "-c", "core.autocrlf=true", "--no-local", source, checkout)
    data_root = checkout / relative / "worker"
    registry = json.loads((data_root / "dataset_registry.json").read_text(encoding="utf-8"))

    # An unprotected control proves that this checkout really converts line endings.
    assert (checkout / "README.md").read_bytes().endswith(b"\r\n")
    dataset = (data_root / "signal_fixture.json").read_bytes()
    assert hashlib.sha256(dataset).hexdigest() == registry["aura-synthetic-signal-v1"]["sha256"]


def test_demo_declares_remaining_gates_and_source(tmp_path, source_checkout):
    source, commit = source_checkout
    code, result = _demo(tmp_path / "experiment", source)
    assert code == 0, result
    assert result["source_commit"] == commit
    assert "PROTECTED_HOLDOUT" in result["remaining_gates"]
    assert result["market_performance_evaluated"] is False
    assert result["data_kind"] == "synthetic_fixture"


def test_status_reads_real_evaluator_state_and_missing_state_is_explicit(tmp_path):
    base = tmp_path / "unknown"
    code, result = _invoke("status", "--base-dir", base)
    assert code == 2
    assert result["status"] == "ERROR"
    assert not base.exists()


def test_status_reports_corrupt_evaluator_as_structured_error(tmp_path):
    base = tmp_path / "corrupt"
    database = base / "research" / "ascendancy_evaluator.sqlite3"
    database.parent.mkdir(parents=True)
    corrupt = b"corrupt sqlite database"
    database.write_bytes(corrupt)

    code, result = _invoke("status", "--base-dir", base)

    assert code == 2
    assert result["schema_version"] == "icarus-aura-command-v1"
    assert result["status"] == "ERROR"
    assert result["error_type"] == "DatabaseError"
    assert result["error"]
    assert result["execution_authorized"] is False
    assert result["production_decision_authorized"] is False
    assert database.read_bytes() == corrupt


def test_status_does_not_initialize_or_write_native_state(tmp_path, monkeypatch, capsys):
    from icarus_engine.ascendancy.aura_cli import main
    base = tmp_path / "state"
    evaluator = EvaluatorCascade(base)
    expected = evaluator.snapshot()
    before = evaluator.path.read_bytes()
    monkeypatch.setattr(EvaluatorCascade, "_init", lambda self: pytest.fail("status initialized native state"))
    assert main(["status", "--base-dir", str(base)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["evaluator"] == expected
    assert evaluator.path.read_bytes() == before


def test_source_export_command_preserves_exact_bytes_without_enrolling_a_dataset(tmp_path):
    from icarus_engine.ascendancy.aura_source_adapter import fixture_source_bundle
    bundle = fixture_source_bundle()
    for kind in ("snapshots", "cache"):
        for relative, raw in bundle[kind].items():
            path = tmp_path / kind / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
    plan, admission = tmp_path / "plan.json", tmp_path / "admission.json"
    plan.write_text(json.dumps(bundle["plan"]))
    admission.write_text(json.dumps(bundle["fixture_admission"]))
    out = tmp_path / "export"
    code, result = _invoke("export-fixture", "--plan", plan, "--snapshots-root", tmp_path / "snapshots",
                           "--cache-root", tmp_path / "cache", "--admission", admission, "--output-dir", out)
    assert code == 0, result
    assert result["status"] == "EXPORTED"
    assert result["export"]["dataset_enrolled"] is False
    assert result["export"]["scientific_evaluation_performed"] is False
    assert hashlib.sha256((out / "dataset.json").read_bytes()).hexdigest() == result["export"]["dataset_sha256"]
    assert hashlib.sha256((out / "source-provenance.json").read_bytes()).hexdigest() == result["export"]["provenance_sha256"]
    assert sorted(path.name for path in out.iterdir()) == ["dataset.json", "enrollment-proposal.json", "source-provenance.json"]


def test_nested_json_is_a_structured_error_before_any_registration(tmp_path):
    candidate_file = tmp_path / "deep.json"
    candidate_file.write_text('{"x":' + '[' * 12000 + '0' + ']' * 12000 + '}')
    base = tmp_path / "state"
    code, result = _invoke("register", "--base-dir", base, candidate_file)
    assert code == 2 and result["error_type"] == "ValueError"
    assert "nesting" in result["error"]
    assert not base.exists()


def test_idempotent_blocked_worker_is_not_reported_as_recorded(tmp_path, source_checkout):
    source, commit = source_checkout
    registry = json.loads((FIXTURES / "dataset_registry.json").read_text())
    dataset_id, entry = next(iter(registry.items()))
    candidate = _candidate(source_commit=commit, metadata={"aura_smoke_nulls": {
        "schema_version": "icarus-aura-smoke-request-v1", "dataset_id": dataset_id,
        "dataset_sha256": entry["sha256"], "seed": 1729, "permutations": 99,
        "minimum_effect": 0.25, "embargo_seconds": 30,
    }})  # This existing generic mechanism is valid intake but unsupported by AURA.
    candidate_file = tmp_path / "candidate.json"
    candidate_file.write_text(json.dumps(candidate))
    base = tmp_path / "state"
    code, registered = _invoke("register", "--base-dir", base, candidate_file)
    assert code == 0, registered
    code, checked = _invoke("validate-contracts", "--base-dir", base,
                            "--checkout-root", source)
    assert code == 0, checked
    for _ in range(2):
        code, result = _invoke("run", "--base-dir", base, "--data-root", FIXTURES,
                              "--registry", FIXTURES / "dataset_registry.json",
                              "--candidate-id", candidate["candidate_id"])
        assert code == 2, result
        assert result["status"] == "BLOCKED"
    assert result["idempotent"] is True
    assert EvaluatorCascade(base).candidate(candidate["candidate_id"])["next_stage"] == "SMOKE_NULLS"
    assert EvaluatorCascade(base).snapshot()["receipt_count"] == 1
