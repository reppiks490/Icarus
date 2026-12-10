"""Independent numerical and chronological checks for native AURA fitting."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import random

import pytest

from icarus_engine.ascendancy import aura_fitting_worker as fitting
from icarus_engine.ascendancy.aura_worker import canonical, digest
from icarus_engine.ascendancy.foundry import normalize_candidate
from icarus_engine.trainers import logit
from tests_engine.test_ascendancy_evaluator import _candidate


BASE = 1_700_000_000


def _dataset(*, mode="signal"):
    # Features arrive before the decision. The binary outcome is a distinct
    # later synthetic event generated with a frozen innovation sequence.
    rng = random.Random(314159)
    rows = []
    for group in range(24):
        for instrument, signal in enumerate((-2.0, -1.0, 1.0, 2.0)):
            decision = BASE + group * 60
            innovation = rng.uniform(-.35, .35)
            label = signal * .1 + innovation * .1
            if mode == "harmful" and group >= 8:
                label = -label
            rows.append({
                "sample_id": f"g{group:02d}-i{instrument}",
                "instrument": f"SYNTH{instrument}",
                "observed_at": decision - 3,
                "available_at": decision - 2,
                "local_received_at": decision - 1,
                "decision_at": decision,
                "label_end_at": decision + 30,
                "label_available_at": decision + 31,
                "label_received_at": decision + 32,
                "features": {"signal": signal, "noise": (-1.0, 1.0, -1.0, 1.0)[instrument],
                             "constant": 7.0},
                "label": label,
            })
    return {"schema_version": "icarus-aura-signal-dataset-v1", "dataset_id": "causal-fit-fixture",
            "partition": "development", "data_kind": "synthetic_fixture",
            "evaluation_as_of": BASE + 24 * 60, "rows": rows}


def _request(dataset, sha, registration):
    def window(start, end):
        return {"start_at": BASE + start * 60, "end_at": BASE + end * 60}
    folds = []
    for name, role, start in (("early", "ablation", 8), ("later-1", "walk_forward", 12),
                               ("later-2", "walk_forward", 16)):
        folds.append({"fold_id": name, "role": role, "train": window(0, start),
                      "validation": window(start, start + 1), "test": window(start + 1, start + 3),
                      "fit_as_of": BASE + start * 60})
    criteria = {"minimum_rows": 8, "minimum_groups": 2,
                "minimum_mean_log_loss_gain": .05, "minimum_positive_fold_fraction": 1.0}
    return {"schema_version": "icarus-aura-fitting-request-v1", "dataset_id": dataset["dataset_id"],
            "dataset_sha256": sha, "source_admission_sha256": digest(registration),
            "score_operator": "candidate_weighted_sum_v1", "baseline_inputs": ["constant"],
            "target": {"key": "label", "transform": "label_gt_zero_v1", "horizon_seconds": 30},
            "learner": {"name": "native_logit_newton_v1", "l2": .02, "max_iterations": 100,
                        "tolerance": 1e-10, "max_gradient_residual": 1e-6},
            "preprocessor": "train_mean_population_std_v1", "folds": folds,
            "embargo_seconds": 0, "selection_policy": "fixed_recipe_no_validation_selection_v1",
            "rolling_policy": "expanding_received_labels_v1", "seed": None,
            "acceptance": {"ablation": dict(criteria), "walk_forward": dict(criteria)}}


def _rebind(payload, *, dataset=None, request_change=None, stage=None):
    payload = deepcopy(payload)
    candidate = payload["candidate"]
    request = candidate["metadata"]["aura_fitting"]
    if dataset is not None:
        raw = canonical(dataset)
        payload["artifact_json"]["signal_dataset"] = raw
        registration = payload["manifest"]["registrations"]["signal_dataset"]["registration"]
        registration["sha256"] = hashlib.sha256(raw.encode()).hexdigest()
        registration["evaluation_as_of"] = dataset["evaluation_as_of"]
        request["dataset_sha256"] = registration["sha256"]
        request["source_admission_sha256"] = digest(registration)
    if request_change:
        request_change(request)
    candidate = normalize_candidate(candidate)
    payload["candidate"] = candidate
    request = candidate["metadata"]["aura_fitting"]
    manifest = payload["manifest"]
    manifest.update(candidate_id=candidate["candidate_id"],
                    evaluation_contract_hash=candidate["evaluation_contract"]["contract_hash"],
                    mechanism_sha256=digest(candidate["mechanism"]), request=deepcopy(request),
                    parameters_sha256=digest(request), protocol_sha256=digest(request),
                    registration_sha256=digest(manifest["registrations"]))
    if stage:
        manifest["stage"] = stage
    manifest.pop("run_id", None)
    manifest["run_id"] = digest(manifest)
    return payload


def _payload(*, mode="signal", weights=None):
    dataset = _dataset(mode=mode)
    raw = canonical(dataset)
    sha = hashlib.sha256(raw.encode()).hexdigest()
    registration = {"relative_path": "causal-fit-fixture.json", "sha256": sha,
                    "partition": "development", "data_kind": "synthetic_fixture",
                    "evaluation_as_of": dataset["evaluation_as_of"]}
    request = _request(dataset, sha, registration)
    candidate = _candidate(
        mechanism={"type": "aura_cross_sectional_signal_v1", "operator": "weighted_sum",
                   "inputs": ["signal", "noise"], "weights": weights or {"signal": 1.0, "noise": 0.0},
                   "outputs": ["score"]}, metadata={"aura_fitting": request})
    manifest = {"schema_version": "icarus-aura-stage-manifest-v1", "stage": "WALK_FORWARD",
                "source_repo": candidate["source_repo"], "source_commit": candidate["source_commit"],
                "implementation_sha256": "c" * 64,
                "registrations": {"signal_dataset": {"dataset_id": dataset["dataset_id"],
                                                     "registration": registration}},
                "bounds": {"max_rows": 4096}}
    return _rebind({"candidate": candidate, "manifest": manifest,
                    "artifact_json": {"signal_dataset": raw},
                    "artifact_provenance_json": {"signal_dataset": None},
                    "evaluation_clock": BASE + 25 * 60})


def _models(report):
    return {(item["fold_id"], item["arm"]): item for item in report["evidence_artifacts"]["models"]}


def test_actual_native_pair_fitting_has_independent_predictions_and_loss_oracle(monkeypatch):
    payload = _payload()
    immutable = deepcopy(payload["candidate"]["mechanism"])
    calls = []
    native_fit = logit.fit_newton

    def observed_fit(rows, **kwargs):
        calls.append((deepcopy(rows), dict(kwargs)))
        return native_fit(rows, **kwargs)

    monkeypatch.setattr(logit, "fit_newton", observed_fit)
    report = fitting.evaluate_payload(payload)
    assert report["outcome"] == "PASS"
    assert report["state"] == "completed" and report["assessment_state"] == "measured"
    assert len(calls) == 4
    assert report["work_completed"]["fits_started"] == report["work_completed"]["fits_completed"] == 4
    assert report["work_completed"]["evaluations"] == 1
    assert payload["candidate"]["mechanism"] == immutable
    models = _models(report)
    assert abs(models["later-1", "augmented"]["model"]["w"][-1]) > .1
    for trained, native_call in zip(report["evidence_artifacts"]["models"], calls):
        native = trained["model"]
        train, config = native_call
        assert config["keys"] == native["features"]
        assert len(train) >= 20
        assert {row["y"] for row in train} == {0, 1}
        n = len(train)
        means = [sum(row["x"][name] for row in train) / n for name in native["features"]]
        scales = [math.sqrt(sum((row["x"][name] - mean) ** 2 for row in train) / n)
                  for name, mean in zip(native["features"], means)]
        scales = [value if value > 1e-12 else 1.0 for value in scales]
        assert native["mu"] == pytest.approx(means)
        assert native["sd"] == pytest.approx(scales)
        # The numerical oracle does not call either native fit or predict.
        gradients = [0.0] * len(native["w"])
        for row in train:
            vector = [1.0] + [(row["x"][key] - mean) / scale
                              for key, mean, scale in zip(native["features"], means, scales)]
            z = sum(w * x for w, x in zip(native["w"], vector))
            p = 1.0 / (1.0 + math.exp(-z))
            for i, value in enumerate(vector):
                gradients[i] += (p - row["y"]) * value / n
        gradients = [g + (1e-9 if i == 0 else .02) * native["w"][i]
                     for i, g in enumerate(gradients)]
        assert max(map(abs, gradients)) < 1e-6
        assert trained["numerical"]["gradient_linf"] == pytest.approx(max(map(abs, gradients)), abs=1e-12)
    raw_rows = {row["sample_id"]: row for row in _dataset()["rows"]}
    outcomes = {item["outcome_sha256"]: item for item in report["evidence_artifacts"]["outcome_cohorts"]}
    predictions = {item["prediction_sha256"]: item for item in report["evidence_artifacts"]["prediction_batches"]}
    for batch in predictions.values():
        model = models[batch["fold_id"], batch["arm"]]["model"]
        for prediction in batch["rows"]:
            features = dict(raw_rows[prediction["sample_id"]]["features"])
            features[fitting.SCORE_FEATURE] = features["signal"]
            z = model["w"][0] + sum(w * (features[name] - mean) / scale
                                      for w, name, mean, scale in zip(model["w"][1:], model["features"],
                                                                      model["mu"], model["sd"]))
            assert prediction["probability"] == pytest.approx(1.0 / (1.0 + math.exp(-z)))
    for score in report["evidence_artifacts"]["scoring_cohorts"]:
        labels = outcomes[score["outcome_sha256"]]["rows"]
        per_arm = {}
        for arm in ("baseline", "augmented"):
            batch = predictions[score[f"{arm}_prediction_sha256"]]
            losses = []
            for pred, label in zip(batch["rows"], labels):
                p = min(1 - 1e-9, max(1e-9, pred["probability"]))
                losses.append(-math.log(p if label["target"] else 1 - p))
            per_arm[arm] = sum(losses) / len(losses)
        assert score["metrics"]["mean_log_loss_gain"] == pytest.approx(per_arm["baseline"] - per_arm["augmented"])
    fitting.validate_report(report, payload["manifest"])
    assert report["execution_authorized"] is report["production_decision_authorized"] is False


def test_early_ablation_never_fits_or_predicts_later_walk_forward(monkeypatch):
    payload = _rebind(_payload(), stage="ABLATION")
    calls = []
    predict = logit.predict_sign
    def observed_predict(model, row):
        assert "y" not in row and "label" not in row
        calls.append(deepcopy(row))
        return predict(model, row)
    monkeypatch.setattr(logit, "predict_sign", observed_predict)
    report = fitting.evaluate_fitting(payload, measurement_role="ablation")
    assert report["stage"] == "ABLATION"
    assert {model["fold_id"] for model in report["evidence_artifacts"]["models"]} == {"early"}
    assert report["work_completed"]["fits_completed"] == 2
    assert len(calls) == 24  # two arms, four validation + eight test rows
    assert all(row["decision_at"] < BASE + 12 * 60
               for batch in report["evidence_artifacts"]["prediction_batches"] for row in batch["rows"])
    later = _dataset()
    for row in later["rows"]:
        if row["decision_at"] >= BASE + 12 * 60:
            row["features"]["signal"] *= 10_000
            row["label"] *= -1_000
            row["label_received_at"] = later["evaluation_as_of"]
    changed = fitting.evaluate_fitting(_rebind(payload, dataset=later), measurement_role="ablation")
    assert [m["model"] for m in report["evidence_artifacts"]["models"]] == [m["model"] for m in changed["evidence_artifacts"]["models"]]
    assert [p["rows"] for p in report["evidence_artifacts"]["prediction_batches"]] == [p["rows"] for p in changed["evidence_artifacts"]["prediction_batches"]]
    assert report["evidence_artifacts"]["models"][0]["model_sha256"] != changed["evidence_artifacts"]["models"][0]["model_sha256"]


def test_future_labels_and_features_do_not_enter_the_first_walk_forward_fit():
    payload = _payload()
    original = fitting.evaluate_payload(payload)
    dataset = _dataset()
    for row in dataset["rows"]:
        if row["decision_at"] >= BASE + 12 * 60:
            row["features"]["signal"] += 777
            row["label"] = -row["label"]
    changed = fitting.evaluate_payload(_rebind(payload, dataset=dataset))
    for arm in ("baseline", "augmented"):
        before, after = _models(original)["later-1", arm], _models(changed)["later-1", arm]
        assert before["model"] == after["model"]
        assert before["train_rows_sha256"] == after["train_rows_sha256"]
        assert before["model_sha256"] != after["model_sha256"]


def test_training_labels_really_change_coefficients_and_inference():
    payload = _rebind(_payload(), stage="ABLATION")
    initial = fitting.evaluate_fitting(payload, measurement_role="ablation")
    dataset = _dataset()
    for row in dataset["rows"]:
        if row["decision_at"] < BASE + 8 * 60:
            row["label"] *= -1
    changed = fitting.evaluate_fitting(_rebind(payload, dataset=dataset), measurement_role="ablation")
    assert _models(initial)["early", "augmented"]["model"]["w"][-1] > .1
    assert _models(changed)["early", "augmented"]["model"]["w"][-1] < -.1
    assert initial["evidence_artifacts"]["prediction_batches"][-1]["rows"] != changed["evidence_artifacts"]["prediction_batches"][-1]["rows"]
    assert changed["outcome"] == "FAIL"


def test_noise_and_distribution_reversal_are_measured_negative_results():
    noise = fitting.evaluate_payload(_payload(weights={"signal": 0.0, "noise": 1.0}))
    assert noise["outcome"] == "FAIL"
    assert noise["metrics"]["mean_log_loss_gain"] == pytest.approx(0, abs=1e-12)
    harmful = fitting.evaluate_fitting(_rebind(_payload(mode="harmful"), stage="ABLATION"), measurement_role="ablation")
    assert harmful["outcome"] == "FAIL"
    assert harmful["metrics"]["mean_log_loss_gain"] < 0
    assert harmful["assessment_state"] == noise["assessment_state"] == "measured"


def test_replay_of_stored_model_is_deterministic_and_feature_only():
    native_rows = [{"x": {"a": float(i - 15)}, "y": int(i >= 15)} for i in range(30)]
    config = _payload()["manifest"]["request"]["learner"]
    fitted = fitting.fit_model(native_rows, ["a"], config)
    features = [{"sample_id": "one", "instrument": "X", "decision_at": BASE,
                 "x": {"a": 3.5}}]
    first = fitting.predict_model(fitted["model"], features)
    assert first == fitting.predict_model(deepcopy(fitted["model"]), deepcopy(features))
    with pytest.raises(ValueError, match="feature|label|keys"):
        fitting.predict_model(fitted["model"], [{**features[0], "y": 1}])


def test_grouped_cutoff_and_embargo_exclusions_are_preserved_for_both_arms():
    payload = _payload()
    dataset = _dataset()
    dataset["rows"][11 * 4]["label_received_at"] = BASE + 12 * 60 + 1
    changed = _rebind(payload, dataset=dataset)
    report = fitting.evaluate_payload(changed)
    split = report["evidence_artifacts"]["split_witnesses"][0]
    excluded = split["excluded_training_groups"]
    assert excluded[0]["sample_ids"] == [f"g11-i{i}" for i in range(4)]
    assert "label_not_received_by_fit_as_of" in excluded[0]["reasons"]
    models = _models(report)
    assert models["later-1", "baseline"]["train_rows_sha256"] == models["later-1", "augmented"]["train_rows_sha256"]
    embargoed = fitting.evaluate_payload(_rebind(payload, request_change=lambda r: r.update(embargo_seconds=40)))
    assert "split_embargo" in embargoed["evidence_artifacts"]["split_witnesses"][0]["excluded_training_groups"][-1]["reasons"]
    assert report["evidence_artifacts"]["split_witnesses"][1]["reused_evaluation_sample_ids"]


@pytest.mark.parametrize("change,match", [
    (lambda r: r["folds"][1]["test"].update(start_at=BASE + 10 * 60), "chronolog|overlap|follow"),
    (lambda r: r["folds"][1].update(fit_as_of=BASE + 12 * 60 + 1), "fit_as_of"),
    (lambda r: r["folds"][0].update(role="walk_forward"), "ablation"),
    (lambda r: r.update(rolling_policy="fixed_train_no_reuse_v1"), "reuse"),
    (lambda r: r.update(seed=123), "seed"),
    (lambda r: r.update(baseline_inputs=["signal"] * 8), "feature|unique|baseline"),
    (lambda r: r["target"].update(horizon_seconds=31), "horizon"),
    (lambda r: r["learner"].update(max_iterations=101), "iterations"),
])
def test_frozen_protocol_boundary_refusals(change, match):
    with pytest.raises(ValueError, match=match):
        fitting.evaluate_payload(_rebind(_payload(), request_change=change))


@pytest.mark.parametrize("mutation,match", [
    (lambda d: d["rows"][0]["features"].pop("signal"), "missing|feature"),
    (lambda d: d["rows"][0].update(label_end_at=d["rows"][0]["decision_at"] + 61,
                                 label_available_at=d["rows"][0]["decision_at"] + 62,
                                 label_received_at=d["rows"][0]["decision_at"] + 63), "overlap|horizon"),
    (lambda d: d["rows"][0].update(label_received_at=d["evaluation_as_of"] + 1), "timestamp|label"),
    (lambda d: d["rows"][1].update(sample_id=d["rows"][0]["sample_id"]), "duplicate"),
    (lambda d: d.update(partition="protected_holdout"), "partition|registration"),
])
def test_invalid_source_is_operational_refusal_before_native_fit(monkeypatch, mutation, match):
    dataset = _dataset()
    mutation(dataset)
    monkeypatch.setattr(logit, "fit_newton", lambda *a, **k: pytest.fail("invalid source reached fitting"))
    with pytest.raises(ValueError, match=match):
        fitting.evaluate_payload(_rebind(_payload(), dataset=dataset))


@pytest.mark.parametrize("condition", ["few", "one_class", "nonconvergence"])
def test_training_support_and_nonconvergence_are_refusals(condition):
    payload = _rebind(_payload(), stage="ABLATION")
    if condition == "few":
        def shrink_training(request):
            for fold in request["folds"]:
                fold["train"]["start_at"] = BASE + 4 * 60
        payload = _rebind(payload, request_change=shrink_training)
    elif condition == "one_class":
        dataset = _dataset()
        for row in dataset["rows"]:
            if row["decision_at"] < BASE + 8 * 60:
                row["label"] = 1.0
        payload = _rebind(payload, dataset=dataset)
    else:
        payload = _rebind(payload, request_change=lambda r: r["learner"].update(max_iterations=1, max_gradient_residual=1e-12))
    with pytest.raises(fitting.FittingRefusal, match="20|classes|converg") as exc:
        fitting.evaluate_fitting(payload, measurement_role="ablation")
    if condition == "nonconvergence":
        assert exc.value.work_completed["fits_started"] == 2
        assert exc.value.work_completed["fits_completed"] == 1


def test_frozen_threshold_target_and_insufficient_test_support_are_explicit():
    dataset = _dataset()
    for row in dataset["rows"]:
        row["label"] += 3.0
    payload = _rebind(_payload(), dataset=dataset, request_change=lambda r: r["target"].update(
        transform="label_gt_threshold_v1", threshold=3.0))
    assert fitting.evaluate_payload(payload)["outcome"] == "PASS"
    small = _rebind(payload, request_change=lambda r: r["acceptance"]["walk_forward"].update(minimum_rows=9))
    report = fitting.evaluate_payload(small)
    assert report["outcome"] == "INCONCLUSIVE"
    assert report["assessment_state"] == "measured"
    assert report["work_completed"]["fits_completed"] == 4


@pytest.mark.parametrize("tamper", ["model", "prediction", "outcome", "split", "score", "metrics", "parity"])
def test_report_validator_rejects_corruption_and_rehashed_arithmetic_forgery(tamper):
    payload = _payload()
    report = fitting.evaluate_payload(payload)
    if tamper == "model":
        report["evidence_artifacts"]["models"][0]["model"]["w"][0] += .1
    elif tamper == "prediction":
        report["evidence_artifacts"]["prediction_batches"][0]["rows"][0]["probability"] += .01
    elif tamper == "outcome":
        report["evidence_artifacts"]["outcome_cohorts"][0]["rows"][0]["target"] ^= 1
    elif tamper == "split":
        report["evidence_artifacts"]["split_witnesses"][0]["train_sample_ids"].pop()
    elif tamper == "score":
        score = report["evidence_artifacts"]["scoring_cohorts"][0]
        score["metrics"]["mean_log_loss_gain"] += .1
        score["scoring_sha256"] = digest({k: v for k, v in score.items() if k != "scoring_sha256"})
    elif tamper == "metrics":
        report["metrics"]["mean_log_loss_gain"] += .1
    else:
        batch = report["evidence_artifacts"]["prediction_batches"][0]
        batch["rows"].pop()
        batch["prediction_sha256"] = digest({k: v for k, v in batch.items() if k != "prediction_sha256"})
    with pytest.raises(ValueError):
        fitting.validate_report(report, payload["manifest"])


@pytest.mark.parametrize("field", ["run_id", "candidate_id", "mechanism_sha256", "parameters_sha256",
                                   "registration_sha256", "protocol_sha256"])
def test_manifest_hashes_are_semantically_bound_before_fitting(monkeypatch, field):
    payload = _payload()
    payload["manifest"][field] = "e" * 64
    monkeypatch.setattr(logit, "fit_newton", lambda *a, **k: pytest.fail("unbound manifest reached fitting"))
    with pytest.raises(ValueError, match="manifest|identity|hash|binding"):
        fitting.evaluate_payload(payload)


def test_exact_input_bytes_and_independent_admission_digest_are_required():
    payload = _payload()
    payload["artifact_json"]["signal_dataset"] += " "
    with pytest.raises(ValueError, match="hash"):
        fitting.evaluate_payload(payload)
    payload = _rebind(_payload(), request_change=lambda r: r.update(source_admission_sha256="0" * 64))
    with pytest.raises(ValueError, match="admission"):
        fitting.evaluate_payload(payload)


def test_required_artifacts_and_bounds_are_closed_declarative_contracts():
    payload = _payload()
    request = fitting.normalize_request(payload["manifest"]["request"])
    assert fitting.required_artifacts(payload["candidate"], request) == {
        "signal_dataset": {"dataset_id": request["dataset_id"], "sha256": request["dataset_sha256"]}}
    with pytest.raises(ValueError, match="fields|keys|request"):
        fitting.normalize_request({**request, "callback": "arbitrary_module"})


def test_intercept_only_baseline_is_actually_fitted_and_empty_validation_is_declared(monkeypatch):
    def intercept_protocol(request):
        request["baseline_inputs"] = []
        for fold in request["folds"]:
            fold["validation"] = None
    payload = _rebind(_payload(), request_change=intercept_protocol)
    calls = []
    native_fit = logit.fit_newton
    def fitted(rows, **kwargs):
        calls.append(kwargs["keys"])
        return native_fit(rows, **kwargs)
    monkeypatch.setattr(logit, "fit_newton", fitted)
    report = fitting.evaluate_payload(payload)
    assert calls == [[], [fitting.SCORE_FEATURE], [], [fitting.SCORE_FEATURE]]
    for model in report["evidence_artifacts"]["models"]:
        if model["arm"] == "baseline":
            assert model["model"]["mu"] == model["model"]["sd"] == []
            assert model["model"]["w"] == [0.0]
    assert {batch["partition"] for batch in report["evidence_artifacts"]["prediction_batches"]} == {"test"}
    assert report["work_completed"]["predictions_scored"] == 32


def test_unequal_cross_sections_are_weighted_by_decision_group_not_by_rows():
    dataset = _dataset()
    # Keep an entire declared cohort with a smaller second cross section.
    # The producer must not silently remove any additional unfavorable rows.
    dataset["rows"] = [row for row in dataset["rows"] if not (
        row["decision_at"] == BASE + 14 * 60 and row["instrument"] in {"SYNTH0", "SYNTH3"})]
    payload = _rebind(_payload(), dataset=dataset,
                      request_change=lambda r: r["acceptance"]["walk_forward"].update(minimum_rows=6))
    report = fitting.evaluate_payload(payload)
    cohort = next(score for score in report["evidence_artifacts"]["scoring_cohorts"]
                  if score["fold_id"] == "later-1" and score["partition"] == "test")
    gains = [row["log_loss_gain"] for row in cohort["row_scores"]]
    group_means = [sum(row["log_loss_gain"] for row in cohort["row_scores"] if row["decision_at"] == decision) / count
                   for decision, count in ((BASE + 13 * 60, 4), (BASE + 14 * 60, 2))]
    assert cohort["metrics"]["mean_log_loss_gain"] == pytest.approx(sum(group_means) / 2)
    assert cohort["metrics"]["mean_log_loss_gain"] != pytest.approx(sum(gains) / 6)
    assert cohort["metrics"]["row_count"] == 6


def test_prediction_numerical_refusal_retains_actual_invocation_count(monkeypatch):
    payload = _rebind(_payload(), stage="ABLATION")
    real_predict = logit.predict_sign
    calls = []
    def fail_third(model, row):
        calls.append(row)
        if len(calls) == 3:
            raise OverflowError("deliberate native numeric failure")
        return real_predict(model, row)
    monkeypatch.setattr(logit, "predict_sign", fail_third)
    with pytest.raises(fitting.FittingRefusal, match="numerical") as exc:
        fitting.evaluate_fitting(payload, measurement_role="ablation")
    assert len(calls) == exc.value.work_completed["native_predict_invocations"] == 3
    assert exc.value.work_completed["fits_started"] == exc.value.work_completed["fits_completed"] == 2
    assert exc.value.work_completed["predictions_scored"] == 0


def test_validate_report_never_refits_models(monkeypatch):
    payload = _payload()
    report = fitting.evaluate_payload(payload)
    monkeypatch.setattr(logit, "fit_newton", lambda *a, **k: pytest.fail("report validation must not fit"))
    monkeypatch.setattr(logit, "predict_sign", lambda *a, **k: pytest.fail("report validation must not infer"))
    assert fitting.validate_report(report, payload["manifest"])["outcome"] == "PASS"


def _rehash_retained_models(report):
    """Preserve all downstream references when challenging semantic checks."""
    changed = {}
    for model in report["evidence_artifacts"]["models"]:
        previous = model.pop("model_sha256")
        model["model_sha256"] = digest(model)
        changed[previous] = model["model_sha256"]
    prediction_hashes = {}
    for batch in report["evidence_artifacts"]["prediction_batches"]:
        previous = batch.pop("prediction_sha256")
        batch["model_sha256"] = changed[batch["model_sha256"]]
        batch["prediction_sha256"] = digest(batch)
        prediction_hashes[previous] = batch["prediction_sha256"]
    for score in report["evidence_artifacts"]["scoring_cohorts"]:
        score.pop("scoring_sha256")
        for arm in ("baseline", "augmented"):
            score[arm + "_model_sha256"] = changed[score[arm + "_model_sha256"]]
            score[arm + "_prediction_sha256"] = prediction_hashes[score[arm + "_prediction_sha256"]]
        score["scoring_sha256"] = digest(score)
    for name, key in (("models", "model_sha256"), ("prediction_batches", "prediction_sha256"),
                      ("scoring_cohorts", "scoring_sha256")):
        report["metrics"]["evidence_artifact_hashes"][name] = [a[key] for a in report["evidence_artifacts"][name]]


@pytest.mark.parametrize("mutation", ["paired_classes", "numerical_config", "artifact_schema", "timing_witness", "bool_work"])
def test_report_checks_semantics_after_content_hashes_are_consistently_rebuilt(mutation):
    payload = _payload()
    report = fitting.evaluate_payload(payload)
    model = report["evidence_artifacts"]["models"][0]
    if mutation == "paired_classes":
        model["class_counts"]["0"] += 1
        model["class_counts"]["1"] -= 1
    elif mutation == "numerical_config":
        model["numerical"]["configured_iteration_cap"] = 42
    elif mutation == "artifact_schema":
        model["schema_version"] = "unknown-fitted-model-v2"
    elif mutation == "timing_witness":
        report["diagnostics"]["timing_witness"]["row_count"] += 1
    else:
        report["work_completed"]["evaluations"] = True
    _rehash_retained_models(report)
    with pytest.raises(ValueError):
        fitting.validate_report(report, payload["manifest"])


@pytest.mark.parametrize("binding", ["not a binding", {"source_binding_verified": True,
    "source_authenticity_verified": True, "execution_authorized": True}])
def test_legacy_retained_source_binding_must_be_null(binding):
    payload = _payload()
    report = fitting.evaluate_payload(payload)
    report["diagnostics"]["source_provenance"] = binding
    with pytest.raises(ValueError, match="legacy|provenance|binding"):
        fitting.validate_report(report, payload["manifest"])


def test_legacy_report_retains_explicit_null_provenance_and_refuses_sidecar():
    payload = _payload()
    report = fitting.evaluate_payload(payload)
    assert report["diagnostics"]["provenance_json"] is None
    assert report["diagnostics"]["source_provenance"] is None
    report["diagnostics"]["provenance_json"] = "{}"
    with pytest.raises(ValueError, match="legacy|provenance|binding"):
        fitting.validate_report(report, payload["manifest"])


def _v2_payload(tmp_path):
    """Use the actual separately owned source exporter when integrated."""
    source = pytest.importorskip("icarus_engine.ascendancy.aura_source_adapter")
    bundle = source.fixture_source_bundle(group_count=16)
    roots, source_files = [], []
    for kind in ("snapshots", "cache"):
        root = tmp_path / kind
        root.mkdir()
        for name, raw in bundle[kind].items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
            source_files.append(path)
        roots.append(root)
    exported = source.build_fixture_export(bundle["plan"], snapshots_root=roots[0], cache_root=roots[1],
                                            fixture_admission=bundle["fixture_admission"])
    assert exported["state"] == "exported", exported
    dataset = json.loads(exported["dataset_json"])
    registration = fitting.normalize_registration(exported["enrollment_proposal"])
    request = _request(dataset, registration["sha256"], registration)
    request["baseline_inputs"] = []
    request["target"] = {"key": "label", "transform": "label_gt_threshold_v1",
                         "threshold": 3.5 / 64, "horizon_seconds": 3600}
    decisions = sorted({row["decision_at"] for row in dataset["rows"]})
    request["folds"] = [
        {"fold_id": name, "role": role,
         "train": {"start_at": decisions[0], "end_at": decisions[start]},
         "validation": None, "test": {"start_at": decisions[start], "end_at": decisions[start + 2]},
         "fit_as_of": decisions[start]}
        for name, role, start in (("early", "ablation", 4), ("later-1", "walk_forward", 8),
                                 ("later-2", "walk_forward", 12))]
    payload = _payload()
    feature = bundle["plan"]["feature_field"]
    payload["candidate"]["mechanism"] = {"type": "aura_cross_sectional_signal_v1", "operator": "weighted_sum",
                                         "inputs": [feature], "weights": {feature: 1.0}, "outputs": ["score"]}
    payload["candidate"]["metadata"]["aura_fitting"] = request
    payload["manifest"]["registrations"] = {"signal_dataset": {"dataset_id": dataset["dataset_id"],
                                                               "registration": registration}}
    payload["artifact_json"] = {"signal_dataset": exported["dataset_json"]}
    payload["artifact_provenance_json"] = {"signal_dataset": exported["provenance_json"]}
    payload["evaluation_clock"] = dataset["evaluation_as_of"] + 1
    for key, relative in (("dataset_json", registration["relative_path"]),
                          ("provenance_json", registration["provenance"]["relative_path"])):
        path = tmp_path / "admitted" / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(exported[key], encoding="utf-8")
        source_files.append(path)
    return _rebind(payload), source_files


def test_v2_exact_provenance_survives_source_removal_and_retained_validation(tmp_path, monkeypatch):
    payload, source_files = _v2_payload(tmp_path)
    report = fitting.evaluate_payload(payload)
    assert report["diagnostics"]["provenance_json"] == payload["artifact_provenance_json"]["signal_dataset"]
    assert report["diagnostics"]["source_provenance"]["source_binding_verified"] is True
    for path in source_files:
        path.unlink()
    assert all(not path.exists() for path in source_files)
    for method in ("open", "read_text", "read_bytes"):
        monkeypatch.setattr(Path, method, lambda *a, **k: pytest.fail("retained validation reopened source input"))
    monkeypatch.setattr(logit, "fit_newton", lambda *a, **k: pytest.fail("retained validation refitted"))
    monkeypatch.setattr(logit, "predict_sign", lambda *a, **k: pytest.fail("retained validation inferred"))
    assert fitting.validate_report(report, payload["manifest"]) == report


@pytest.mark.parametrize("mutation", ["missing", "changed_bytes", "binding_link", "temporal_rows_link"])
def test_v2_retained_provenance_and_witness_linkage_cannot_be_replaced(tmp_path, mutation):
    payload, _ = _v2_payload(tmp_path)
    report = fitting.evaluate_payload(payload)
    diagnostics = report["diagnostics"]
    if mutation == "missing":
        diagnostics["provenance_json"] = None
    elif mutation == "changed_bytes":
        diagnostics["provenance_json"] += " "
    elif mutation == "binding_link":
        binding = diagnostics["source_provenance"]
        binding["timing_witness_sha256"] = "0" * 64
        binding["witness_sha256"] = digest({k: v for k, v in binding.items() if k != "witness_sha256"})
    else:
        timing = diagnostics["timing_witness"]
        timing["rows_sha256"] = "0" * 64
        timing["witness_sha256"] = digest({k: v for k, v in timing.items() if k != "witness_sha256"})
    with pytest.raises(ValueError, match="provenance|binding|witness"):
        fitting.validate_report(report, payload["manifest"])


def test_v2_retention_report_bound_refusal_preserves_completed_work(tmp_path, monkeypatch):
    payload, _ = _v2_payload(tmp_path)
    monkeypatch.setattr(fitting, "MAX_REPORT_BYTES", 1000)
    with pytest.raises(fitting.FittingRefusal, match="byte bound") as refused:
        fitting.evaluate_payload(payload)
    assert refused.value.work_completed["fits_completed"] == 4
    assert refused.value.work_completed["native_fit_invocations"] == 4
    assert refused.value.work_completed["paired_rows_scored"] == 24


@pytest.mark.parametrize("mutation", ["contradictory_claims", "rules", "scope", "boolean_check",
    "decision_count", "instrument_count", "first_clock", "receipt_clock", "negative_gap",
    "false_verification_flag", "limitations", "row_hash", "extra_qualification"])
def test_rehashed_temporal_witness_must_preserve_complete_fixed_semantics(mutation, monkeypatch):
    payload = _payload()
    report = fitting.evaluate_payload(payload)
    witness = report["diagnostics"]["timing_witness"]
    if mutation == "contradictory_claims":
        witness["checks"]["feature_receipt_at_or_before_decision"] = False
        witness["source_authenticity_verified"] = True
        witness["execution_authorized"] = True
    elif mutation == "rules":
        witness["rules_sha256"] = "0" * 64
    elif mutation == "scope":
        witness["scope"] = "SOURCE_AUTHENTICATED"
    elif mutation == "boolean_check":
        witness["checks"]["all_rows_retained"] = 1
    elif mutation == "decision_count":
        witness["decision_group_count"] = 0
    elif mutation == "instrument_count":
        witness["instrument_count"] = witness["row_count"] + 1
    elif mutation == "first_clock":
        witness["first_decision_at"] = witness["last_decision_at"] + 1
    elif mutation == "receipt_clock":
        witness["last_label_received_at"] = witness["evaluation_as_of"] + 1
    elif mutation == "negative_gap":
        witness["minimum_intergroup_gap_seconds"] = -1
    elif mutation == "false_verification_flag":
        witness["feature_generation_causality_verified"] = True
    elif mutation == "limitations":
        witness["limitations"] = ["Source authenticity and execution qualification are established."]
    elif mutation == "row_hash":
        witness["rows_sha256"] = "not-a-row-hash"
    else:
        witness["market_qualified"] = True
    witness["witness_sha256"] = digest({key: value for key, value in witness.items() if key != "witness_sha256"})
    monkeypatch.setattr(logit, "fit_newton", lambda *a, **k: pytest.fail("retained temporal check refitted"))
    monkeypatch.setattr(logit, "predict_sign", lambda *a, **k: pytest.fail("retained temporal check inferred"))
    with pytest.raises(ValueError, match="temporal|witness"):
        fitting.validate_report(report, payload["manifest"])
