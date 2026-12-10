"""Actual score-removal/refit contribution and retained pairing regressions."""
from copy import deepcopy
import math
import pytest

from icarus_engine.ascendancy import aura_comparison_worker as comparison
from icarus_engine.ascendancy import aura_fitting_worker as fitting
from icarus_engine.ascendancy.aura_worker import digest
from tests_engine.test_aura_fitting_worker import _payload, _rebind


def ablation_payload(**kwargs):
    return _rebind(_payload(**kwargs), stage="ABLATION")


def test_useful_signal_runs_real_baseline_and_augmented_early_fits(monkeypatch):
    calls = []
    native = fitting.logit.fit_newton
    def counted(*args, **kwargs):
        calls.append(kwargs["keys"])
        return native(*args, **kwargs)
    monkeypatch.setattr(fitting.logit, "fit_newton", counted)
    payload = ablation_payload()
    report = comparison.evaluate_payload(payload)
    assert report["outcome"] == "PASS"
    assert len(calls) == report["work_completed"]["fits_completed"] == 2
    assert fitting.SCORE_FEATURE not in calls[0]
    assert fitting.SCORE_FEATURE in calls[1]
    assert report["metrics"]["structurally_redundant_score"] is False
    assert report["metrics"]["additional_feature_contribution_supported"] is True
    assert all(row["role"] == "ablation" for row in report["fitting_report"]["evidence_artifacts"]["models"])
    comparison.validate_report(report, payload["manifest"])


def test_duplicate_score_cannot_convert_regularization_gain_into_information():
    def duplicate(request):
        request["baseline_inputs"] = ["signal"]
        request["acceptance"]["ablation"]["minimum_mean_log_loss_gain"] = .01
    payload = _rebind(ablation_payload(), request_change=duplicate)
    report = comparison.evaluate_payload(payload)
    assert report["fitting_report"]["outcome"] == "PASS"  # Real numerical counterexample survives.
    assert report["metrics"]["mean_log_loss_gain"] > .01
    assert report["outcome"] == "FAIL"
    assert report["reason_codes"] == ["SCORE_IS_DECLARED_BASELINE_LINEAR_COMBINATION"]
    assert report["metrics"]["additional_feature_contribution_supported"] is False
    assert report["work_completed"]["fits_completed"] == 2


def test_noise_and_harmful_contribution_are_measured_failures():
    noise = comparison.evaluate_payload(ablation_payload(weights={"signal": 0, "noise": 1}))
    harmful = comparison.evaluate_payload(ablation_payload(mode="harmful"))
    assert noise["outcome"] == harmful["outcome"] == "FAIL"
    assert noise["assessment_state"] == harmful["assessment_state"] == "measured"


def test_future_walk_forward_labels_cannot_change_early_ablation():
    from icarus_engine.ascendancy.aura_worker import strict_json
    payload = ablation_payload()
    first = comparison.evaluate_payload(payload)
    dataset = strict_json(payload["artifact_json"]["signal_dataset"])
    later = payload["manifest"]["request"]["folds"][1]["train"]["end_at"]
    for row in dataset["rows"]:
        if row["decision_at"] >= later:
            row["label"] = -row["label"] * 100
    second = comparison.evaluate_payload(_rebind(payload, dataset=dataset))
    assert first["metrics"]["mean_log_loss_gain"] == second["metrics"]["mean_log_loss_gain"]
    assert [r["model"] for r in first["fitting_report"]["evidence_artifacts"]["models"]] == [
        r["model"] for r in second["fitting_report"]["evidence_artifacts"]["models"]]


def test_ablation_rejects_mismatched_stage_and_changed_baseline_recipe():
    with pytest.raises(ValueError):
        comparison.evaluate_payload(_payload())
    payload = ablation_payload()
    report = comparison.evaluate_payload(payload)
    report["candidate_definition"]["metadata"]["aura_fitting"]["baseline_inputs"] = ["signal"]
    with pytest.raises(ValueError):
        comparison.validate_report(report, payload["manifest"])


@pytest.mark.parametrize("kind", ["pairing", "outcome", "authority", "witness"])
def test_retained_tampering_does_not_refit(kind, monkeypatch):
    payload = ablation_payload()
    report = comparison.evaluate_payload(payload)
    if kind == "pairing":
        report["ablation_witness"]["sample_count"] += 1
        report["ablation_witness"]["witness_sha256"] = digest({k: v for k, v in report["ablation_witness"].items() if k != "witness_sha256"})
    elif kind == "outcome":
        report["outcome"] = "FAIL"
    elif kind == "authority":
        report["execution_authorized"] = True
    else:
        report["ablation_witness"]["mechanism_sha256"] = "0" * 64
    def forbidden(*args, **kwargs):
        raise AssertionError("retained ablation verification must not fit or infer")
    monkeypatch.setattr(fitting.logit, "fit_newton", forbidden)
    monkeypatch.setattr(fitting.logit, "predict_sign", forbidden)
    with pytest.raises(ValueError):
        comparison.validate_report(report, payload["manifest"])
