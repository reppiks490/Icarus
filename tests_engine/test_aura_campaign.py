"""Connected source export, native measurement and negative-control campaign."""
from pathlib import Path
from types import SimpleNamespace
import pytest

from icarus_engine.ascendancy.aura_cli import prepare_campaign
from icarus_engine.ascendancy.aura_stage_worker import AuraStageWorker
from icarus_engine.ascendancy.aura_worker_adapter import AuraScientificWorker
from icarus_engine.ascendancy.evaluator import EvaluatorCascade
from icarus_engine.ascendancy.native_validation import NativeContractValidator
from tests_engine.test_native_validation import source_checkout


def run_prepared(base, source):
    manifest = prepare_campaign(base, checkout_root=source)
    evaluator = EvaluatorCascade(base)
    for candidate in manifest["candidates"]:
        evaluator.register_candidate(candidate)
    validator = NativeContractValidator(base, evaluator=evaluator, checkout_root=source, max_candidates=16)
    validator.run_once()
    smoke = AuraScientificWorker(base, evaluator=evaluator, data_root=base / "inputs", dataset_allowlist=manifest["registry"])
    stage = AuraStageWorker(base, evaluator=evaluator, data_root=base / "inputs", dataset_allowlist=manifest["registry"])
    outcomes = {}
    for candidate in manifest["candidates"]:
        control = candidate["metadata"]["aura_campaign"]["control"]
        measured = [smoke.run_candidate(candidate["candidate_id"])]
        for name in ("LOW_FIDELITY_REPLAY", "ABLATION", "WALK_FORWARD"):
            current = evaluator.candidate(candidate["candidate_id"])
            if current["next_stage"] != name or measured[-1]["run"]["outcome"] != "PASS":
                break
            result = stage.run_candidate(candidate["candidate_id"], stage=name)
            measured.append(result)
            if result["run"]["outcome"] != "PASS":
                break
        outcomes[control] = measured
    return manifest, evaluator, stage, outcomes


def test_five_fixed_controls_reach_truthful_native_stages_and_keep_all_receipts(tmp_path, source_checkout):
    source, _ = source_checkout
    manifest, evaluator, stage, outcomes = run_prepared(tmp_path / "campaign", source)
    assert len(manifest["candidates"]) == 5
    positive = outcomes["positive_signal"]
    assert [row["run"]["outcome"] for row in positive] == ["PASS"] * 4, positive[-1]["run"].get("error")
    assert positive[-1]["candidate"]["next_stage"] == "OOS"
    assert positive[-1]["candidate"]["resource_used"]["evaluations"] == 5
    assert outcomes["null_association"][-1]["run"]["outcome"] == "FAIL"
    assert outcomes["degenerate_labels"][-1]["run"]["outcome"] == "INCONCLUSIVE"
    assert outcomes["adverse_prices"][-1]["run"]["stage"] == "LOW_FIDELITY_REPLAY"
    assert outcomes["adverse_prices"][-1]["run"]["outcome"] == "FAIL"
    duplicate = outcomes["duplicate_score"][-1]["run"]
    assert duplicate["stage"] == "ABLATION" and duplicate["outcome"] == "FAIL"
    assert duplicate["measurement_report"]["fitting_report"]["outcome"] == "PASS"
    assert evaluator.snapshot()["receipt_count"] == 16
    assert all(row["qualified_shadow"] is False for row in evaluator.snapshot()["candidates"])
    assert all(row["stage"] != "OOS" for row in evaluator.snapshot()["receipts"])
    for result in positive[1:]:
        report = result["run"]["measurement_report"]
        if result["run"]["stage"] == "ABLATION":
            report = report["fitting_report"]
        if "evidence_artifacts" in report:
            assert report["diagnostics"]["source_provenance"]["source_binding_verified"] is True
            assert report["diagnostics"]["provenance_json"]


def test_fitting_retained_host_retry_survives_source_removal_and_preserves_budget(tmp_path, source_checkout):
    source, _ = source_checkout
    base = tmp_path / "campaign"
    manifest, evaluator, stage, outcomes = run_prepared(base, source)
    positive = next(c for c in manifest["candidates"] if c["metadata"]["aura_campaign"]["control"] == "positive_signal")
    before = evaluator.snapshot()
    for path in (base / "inputs").rglob("*.json"):
        path.unlink()
    for name in ("LOW_FIDELITY_REPLAY", "ABLATION", "WALK_FORWARD"):
        retried = stage.run_candidate(positive["candidate_id"], stage=name)
        assert retried["idempotent"] is True and retried["submitted"] is False
        assert retried["run"]["outcome"] == "PASS"
    assert evaluator.snapshot() == before


def test_campaign_preparation_is_exact_and_refuses_overwrite(tmp_path, source_checkout):
    source, _ = source_checkout
    base = tmp_path / "campaign"
    first = prepare_campaign(base, checkout_root=source)
    assert prepare_campaign(base, checkout_root=source) == first
    path = base / "aura_campaign.json"
    path.write_text(path.read_text().replace("positive_signal", "modified_signal"))
    with pytest.raises(ValueError, match="identity|manifest"):
        prepare_campaign(base, checkout_root=source)


def test_queue_campaign_freezes_every_control_before_any_native_measurement(tmp_path, source_checkout, monkeypatch):
    from icarus_engine.ascendancy.aura_cli import run_campaign
    from icarus_engine.ascendancy.aura_trial_ledger import AuraTrialLedger
    from icarus_engine.ascendancy.aura_experiment_queue import AuraExperimentQueue
    source, _ = source_checkout
    base = tmp_path / "queued"
    original = NativeContractValidator.run_once
    frozen = []
    def observe_frozen(self):
        study = AuraTrialLedger.read_snapshot(base)["studies"][0]
        job = AuraExperimentQueue.read_snapshot(base)["jobs"][0]
        assert study["planned_count"] == len(job["trials"]) == 5
        assert study["terminal_count"] == 0
        assert EvaluatorCascade(base).snapshot()["receipt_count"] == 0
        frozen.append(study["study_id"])
        return original(self)
    monkeypatch.setattr(NativeContractValidator, "run_once", observe_frozen)
    result = run_campaign(base, checkout_root=source)
    assert result["status"] == "DEMONSTRATED", result
    assert len(frozen) == 1 and result["study_id"] == frozen[0]
    assert result["evaluator_receipt_count"] == 16
    assert result["trial_inventory"]["complete"] is True
    assert result["trial_inventory"]["planned_count"] == result["trial_inventory"]["terminal_count"] == 5
    assert result["family_adjustments"]["family_size"] == 5
    assert result["family_adjustments"]["formal_error_control_established"] is False
    controls = {row["control"]: row for row in result["controls"]}
    assert controls["positive_signal"]["queue_state"] == "COMPLETED_PASS"
    assert controls["null_association"]["smoke"]["outcome"] == "FAIL"
    assert controls["degenerate_labels"]["smoke"]["outcome"] == "INCONCLUSIVE"
    assert controls["duplicate_score"]["queue_state"] == "COMPLETED_FAIL"
    assert controls["positive_signal"]["prior_native_usage"]["evaluations"] == 2
    assert result["queue_resources"]["evaluations"] == 6
    diagnostics = controls["positive_signal"]["stages"][-1]["diagnostics"]
    assert diagnostics["augmented"]["row_weighted"]["log_loss"] < diagnostics["baseline"]["row_weighted"]["log_loss"]
    assert diagnostics["gain_resampling"]["coverage_guarantee_established"] is False
    assert all(row["qualified_shadow"] is False for row in result["controls"])


def test_queued_campaign_retry_uses_retained_evidence_after_source_removal(tmp_path, source_checkout, monkeypatch):
    from icarus_engine.ascendancy.aura_cli import run_campaign
    source, _ = source_checkout
    base = tmp_path / "queued"
    first = run_campaign(base, checkout_root=source)
    before = EvaluatorCascade(base).snapshot()
    for path in (base / "inputs").rglob("*.json"):
        path.unlink()
    monkeypatch.setattr(AuraStageWorker, "_execute", lambda *a, **k: pytest.fail("retained retry executed a new stage"))
    second = run_campaign(base, checkout_root=source)
    assert second["status"] == first["status"] == "DEMONSTRATED"
    assert second["campaign_id"] == first["campaign_id"]
    assert second["trial_inventory"]["closure_sha256"] == first["trial_inventory"]["closure_sha256"]
    assert second["queue_resources"] == first["queue_resources"]
    assert EvaluatorCascade(base).snapshot() == before


def test_campaign_preparation_refuses_an_unrelated_nonempty_directory(tmp_path, source_checkout):
    source, _ = source_checkout
    base = tmp_path / "existing"
    base.mkdir()
    sentinel = base / "existing.txt"
    sentinel.write_text("keep")
    with pytest.raises(ValueError, match="empty|unrelated"):
        prepare_campaign(base, checkout_root=source)
    assert sorted(path.name for path in base.iterdir()) == ["existing.txt"]
