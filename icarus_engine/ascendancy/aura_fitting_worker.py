"""Bounded native paired logistic fitting on independently enrolled development data.

The unchanged candidate score is one input to a fitted augmentation. Neither
candidate weights nor the frozen recipe are optimized. Historical fits receive
only eligible training rows; prediction calls receive feature-only views. The
parent stage host owns execution claims, clocks, resource limits and receipts.

Version 1 uses the existing strict, nonoverlapping AURA observation schema.
The fixed probability clipping epsilon is 1e-9. Native standardization uses
population standard deviation, with a scale of one at or below 1e-12. This is a
descriptive development experiment, not a market or causal qualification.
"""
from __future__ import annotations

from collections import defaultdict
import hashlib
import math
import re
from typing import Any, Mapping, Sequence

from icarus_engine.trainers import logit

from .aura_temporal import (
    SCHEMA_VERSION as TEMPORAL_SCHEMA, _RULES as TEMPORAL_RULES, validate_observation_rows,
)
from .aura_worker import canonical, digest, normalize_mechanism, strict_json
from .foundry import normalize_candidate

try:
    from .aura_source_contracts import (
        normalize_registration, validate_bound_provenance, validate_retained_source_binding,
    )
except ModuleNotFoundError as error:
    if error.name != __package__ + ".aura_source_contracts":
        raise
    # Allows the independently developed worker to exercise legacy v1 fixtures
    # before the shared source-contract commit lands. No v2 fallback is allowed.
    from .aura_worker import normalize_registration

    def validate_bound_provenance(registration, provenance_json, **_):
        if provenance_json is not None:
            raise ValueError("legacy registration does not admit a provenance sidecar")
        return None

    def validate_retained_source_binding(registration, provenance_json, binding, timing_witness):
        if provenance_json is not None or binding is not None:
            raise ValueError("legacy registration does not admit a retained source binding")


STAGE = "WALK_FORWARD"
REQUEST_KEY = "aura_fitting"
REQUEST_SCHEMA = "icarus-aura-fitting-request-v1"
SCHEMA_VERSION = "icarus-aura-fitting-result-v1"
MAX_ROWS = 4096
MAX_FEATURES = 8
MAX_FOLDS = 8
MAX_ITERATIONS = 100
MAX_DATASET_BYTES = 2_097_152
MAX_REPORT_BYTES = 2_097_152
MAX_METRIC_BYTES = 65_536
SCORE_FEATURE = "__aura_immutable_score__"
CLIPPING_EPSILON = 1e-9
AUTHORITY = {"execution_authorized": False, "production_decision_authorized": False}
_MAX_TIMESTAMP = 253_402_300_799
_MANIFEST_KEYS = {
    "schema_version", "run_id", "stage", "candidate_id", "evaluation_contract_hash",
    "source_repo", "source_commit", "mechanism_sha256", "request", "parameters_sha256",
    "registrations", "registration_sha256", "protocol_sha256", "implementation_sha256", "bounds",
}
_BINDINGS = ("run_id", "candidate_id", "evaluation_contract_hash", "implementation_sha256",
             "mechanism_sha256", "parameters_sha256", "registration_sha256", "protocol_sha256")
_ARTIFACT_TYPES = {"models": "model_sha256", "prediction_batches": "prediction_sha256",
                   "outcome_cohorts": "outcome_sha256", "split_witnesses": "split_sha256",
                   "scoring_cohorts": "scoring_sha256"}
_ARTIFACT_SCHEMAS = {"models": "icarus-aura-fitted-model-v1", "prediction_batches": "icarus-aura-prediction-batch-v1",
                     "outcome_cohorts": "icarus-aura-outcome-cohort-v1", "split_witnesses": "icarus-aura-fitting-split-v1",
                     "scoring_cohorts": "icarus-aura-paired-scoring-v1"}


class FittingRefusal(ValueError):
    """Operational refusal, distinct from a measured unfavorable outcome.

    The common child driver may retain ``work_completed`` when fitting has
    started. A numerical refusal must not be turned into scientific FAIL.
    """

    def __init__(self, reason_code: str, message: str, *, work_completed=None):
        super().__init__(message)
        self.reason_code = reason_code
        self.work_completed = dict(work_completed or {})


def _require(condition, message, reason="INVALID_CONTRACT"):
    if not condition:
        raise FittingRefusal(reason, message)


def _keys(value, expected, name):
    _require(isinstance(value, Mapping) and set(value) == set(expected),
             f"{name} must contain exactly the supported fields")


def _integer(value, name, low=0, high=_MAX_TIMESTAMP):
    _require(type(value) is int and low <= value <= high,
             f"{name} must be an integer between {low} and {high}")
    return value


def _finite(value, name, low=-math.inf, high=math.inf):
    _require(type(value) in (int, float), f"{name} must be a finite number")
    try:
        result = float(value)
    except OverflowError as error:
        raise FittingRefusal("NONFINITE_VALUE", f"{name} must be finite") from error
    _require(math.isfinite(result) and low <= result <= high,
             f"{name} must be finite and between {low} and {high}")
    return result


def _hash(value, name):
    _require(type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value),
             f"{name} must be an exact lowercase SHA-256")
    return value


def _identifier(value, name):
    _require(type(value) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", value),
             f"{name} is not a supported identifier")
    return value


def _feature_names(value, *, limit=MAX_FEATURES, reserved=False):
    _require(type(value) is list and len(value) <= limit, "baseline/model feature count is outside bounds")
    for name in value:
        _require(type(name) is str and (re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", name)
                                       or (reserved and name == SCORE_FEATURE)),
                 "unsupported model feature name")
    _require(len(set(value)) == len(value), "model/baseline feature names must be unique")
    return list(value)


def _window(value, name):
    _keys(value, {"start_at", "end_at"}, name)
    start, end = (_integer(value[key], name + "." + key) for key in ("start_at", "end_at"))
    _require(start < end, f"{name} requires a nonempty chronological half-open window")
    return {"start_at": start, "end_at": end}


def _learner(value):
    _keys(value, {"name", "l2", "max_iterations", "tolerance", "max_gradient_residual"}, "learner")
    _require(value["name"] == "native_logit_newton_v1", "unsupported native learner")
    return {"name": value["name"], "l2": _finite(value["l2"], "l2", 1e-9, 100),
            "max_iterations": _integer(value["max_iterations"], "max_iterations", 1, MAX_ITERATIONS),
            "tolerance": _finite(value["tolerance"], "tolerance", 1e-14, 1e-3),
            "max_gradient_residual": _finite(value["max_gradient_residual"], "max_gradient_residual", 1e-14, 1e-3)}


def normalize_fitting_request(value: Mapping) -> dict:
    """Freeze one closed declarative recipe; no evaluated outcomes select it.

    Acceptance support minima apply to each test fold. Test decision groups
    receive equal weight, including groups with different instrument counts.
    Validation measurements are descriptive and never determine acceptance.
    """
    _keys(value, {"schema_version", "dataset_id", "dataset_sha256", "source_admission_sha256",
                  "score_operator", "baseline_inputs", "target", "learner", "preprocessor", "folds",
                  "embargo_seconds", "selection_policy", "rolling_policy", "seed", "acceptance"},
          "aura_fitting request")
    _require(value["schema_version"] == REQUEST_SCHEMA, "unsupported fitting request schema")
    _require(value["score_operator"] == "candidate_weighted_sum_v1", "unsupported immutable score operator")
    _require(value["preprocessor"] == "train_mean_population_std_v1", "unsupported preprocessor")
    _require(value["selection_policy"] == "fixed_recipe_no_validation_selection_v1", "unsupported selection policy")
    _require(value["rolling_policy"] in {"fixed_train_no_reuse_v1", "expanding_received_labels_v1"},
             "unsupported rolling policy")
    _require(value["seed"] is None, "deterministic native learner requires seed=null")
    target = value["target"]
    _require(isinstance(target, Mapping), "target must be a mapping")
    transform = target.get("transform")
    _require(transform in {"label_gt_zero_v1", "label_gt_threshold_v1", "binary_exact_v1"},
             "unsupported target transformation")
    _keys(target, {"key", "transform", "horizon_seconds"} | ({"threshold"} if transform == "label_gt_threshold_v1" else set()), "target")
    _require(target["key"] == "label", "target key must be the admitted future label")
    normalized_target = {"key": "label", "transform": transform,
                         "horizon_seconds": _integer(target["horizon_seconds"], "horizon_seconds", 1, 31_536_000)}
    if transform == "label_gt_threshold_v1":
        normalized_target["threshold"] = _finite(target["threshold"], "target threshold")
    raw_folds = value["folds"]
    _require(type(raw_folds) is list and 3 <= len(raw_folds) <= MAX_FOLDS,
             "connected fitting needs at least one ablation and two walk_forward folds within the fold bound")
    folds, used_ids, previous_eval_end, previous_train = [], set(), None, None
    earlier_windows = []
    seen_walk_forward = False
    for item in raw_folds:
        _keys(item, {"fold_id", "role", "train", "validation", "test", "fit_as_of"}, "fold")
        fold_id = _identifier(item["fold_id"], "fold_id")
        _require(fold_id not in used_ids, "fold IDs must be unique")
        used_ids.add(fold_id)
        role = item["role"]
        _require(role in {"ablation", "walk_forward"}, "unsupported fold role")
        _require(not (role == "ablation" and seen_walk_forward), "all ablation evaluation must precede walk_forward")
        seen_walk_forward = seen_walk_forward or role == "walk_forward"
        train = _window(item["train"], "train")
        validation = None if item["validation"] is None else _window(item["validation"], "validation")
        test = _window(item["test"], "test")
        fit_as_of = _integer(item["fit_as_of"], "fit_as_of")
        evaluation = ([validation] if validation is not None else []) + [test]
        _require(train["end_at"] <= fit_as_of <= evaluation[0]["start_at"],
                 "fit_as_of must follow the training window and precede evaluation")
        if validation is not None:
            _require(validation["end_at"] <= test["start_at"], "test must chronologically follow validation without overlap")
        if previous_eval_end is not None:
            _require(previous_eval_end <= evaluation[0]["start_at"], "evaluation windows must be ordered and nonoverlapping")
        if value["rolling_policy"] == "fixed_train_no_reuse_v1":
            _require(not any(train["start_at"] < old["end_at"] and old["start_at"] < train["end_at"]
                             for old in earlier_windows), "fixed training policy forbids earlier evaluation reuse")
        elif previous_train is not None:
            _require(train["start_at"] == previous_train["start_at"] and train["end_at"] >= previous_train["end_at"],
                     "expanding training windows must retain their start and advance their end")
        previous_eval_end, previous_train = test["end_at"], train
        earlier_windows.extend(evaluation)
        folds.append({"fold_id": fold_id, "role": role, "train": train, "validation": validation,
                      "test": test, "fit_as_of": fit_as_of})
    _require(any(f["role"] == "ablation" for f in folds), "at least one early ablation fold is required")
    _require(sum(f["role"] == "walk_forward" for f in folds) >= 2, "at least two walk_forward folds are required")
    _keys(value["acceptance"], {"ablation", "walk_forward"}, "acceptance")
    acceptance = {}
    for role, criteria in value["acceptance"].items():
        _keys(criteria, {"minimum_rows", "minimum_groups", "minimum_mean_log_loss_gain", "minimum_positive_fold_fraction"}, "acceptance criteria")
        acceptance[role] = {
            "minimum_rows": _integer(criteria["minimum_rows"], "minimum_rows", 1, MAX_ROWS),
            "minimum_groups": _integer(criteria["minimum_groups"], "minimum_groups", 1, MAX_ROWS),
            "minimum_mean_log_loss_gain": _finite(criteria["minimum_mean_log_loss_gain"], "minimum_mean_log_loss_gain", 0, 21),
            "minimum_positive_fold_fraction": _finite(criteria["minimum_positive_fold_fraction"], "minimum_positive_fold_fraction", 0, 1),
        }
    request = {"schema_version": REQUEST_SCHEMA,
               "dataset_id": _identifier(value["dataset_id"], "dataset_id"),
               "dataset_sha256": _hash(value["dataset_sha256"], "dataset_sha256"),
               "source_admission_sha256": _hash(value["source_admission_sha256"], "source_admission_sha256"),
               "score_operator": value["score_operator"],
               "baseline_inputs": _feature_names(value["baseline_inputs"], limit=MAX_FEATURES - 1),
               "target": normalized_target, "learner": _learner(value["learner"]),
               "preprocessor": value["preprocessor"], "folds": folds,
               "embargo_seconds": _integer(value["embargo_seconds"], "embargo_seconds", 0, 31_536_000),
               "selection_policy": value["selection_policy"], "rolling_policy": value["rolling_policy"],
               "seed": None, "acceptance": acceptance}
    canonical(request, max_bytes=65_536)
    return request


normalize_request = normalize_fitting_request


def required_artifacts(candidate, request):
    request = normalize_request(request)
    _require(normalize_request(candidate["metadata"].get(REQUEST_KEY)) == request,
             "candidate fitting request differs from artifact request")
    return {"signal_dataset": {"dataset_id": request["dataset_id"], "sha256": request["dataset_sha256"]}}


def _check_manifest(manifest, *, measurement_role, candidate=None):
    _keys(manifest, _MANIFEST_KEYS, "manifest")
    _require(manifest["schema_version"] == "icarus-aura-stage-manifest-v1", "unsupported manifest schema")
    expected_stage = "ABLATION" if measurement_role == "ablation" else "WALK_FORWARD"
    _require(manifest["stage"] == expected_stage, "manifest stage differs from requested measurement role")
    _require(manifest["run_id"] == digest({key: value for key, value in manifest.items() if key != "run_id"}),
             "manifest run identity hash mismatch")
    for name in _BINDINGS:
        _hash(manifest[name], "manifest " + name)
    _require(isinstance(manifest["bounds"], Mapping), "manifest bounds must be a mapping")
    _integer(manifest["bounds"].get("max_rows", MAX_ROWS), "manifest max_rows", 20, MAX_ROWS)
    request = normalize_request(manifest["request"])
    _require(canonical(request) == canonical(manifest["request"]), "manifest request must be normalized")
    _require(manifest["parameters_sha256"] == manifest["protocol_sha256"] == digest(request),
             "manifest protocol/parameter binding mismatch")
    _keys(manifest["registrations"], {"signal_dataset"}, "manifest registrations")
    enrollment = manifest["registrations"]["signal_dataset"]
    _keys(enrollment, {"dataset_id", "registration"}, "signal dataset enrollment")
    registration = normalize_registration(enrollment["registration"])
    _require(canonical(registration) == canonical(enrollment["registration"]), "manifest registration is not normalized")
    _require(enrollment["dataset_id"] == request["dataset_id"], "manifest dataset identity mismatch")
    _require(manifest["registration_sha256"] == digest(manifest["registrations"]), "manifest registration hash mismatch")
    _require(registration["sha256"] == request["dataset_sha256"], "registered dataset hash differs from request")
    _require(digest(registration) == request["source_admission_sha256"], "independent source admission binding mismatch")
    if candidate is not None:
        _require(normalize_request(candidate["metadata"].get(REQUEST_KEY)) == request,
                 "manifest recipe differs from immutable candidate metadata")
        identities = {"candidate_id": candidate["candidate_id"],
                      "evaluation_contract_hash": candidate["evaluation_contract"]["contract_hash"],
                      "source_repo": candidate["source_repo"], "source_commit": candidate["source_commit"],
                      "mechanism_sha256": digest(candidate["mechanism"])}
        _require(all(manifest[key] == value for key, value in identities.items()), "manifest candidate identity mismatch")
    return request, registration


def _identity(row):
    return {key: row[key] for key in ("sample_id", "instrument", "decision_at")}


def _sorted(rows):
    return sorted(rows, key=lambda row: (row["decision_at"], row["instrument"], row["sample_id"]))


def _within(row, window):
    return window is not None and window["start_at"] <= row["decision_at"] < window["end_at"]


def _target(label, target):
    number = _finite(label, "target label")
    if target["transform"] == "binary_exact_v1":
        _require(number in (0, 1), "binary_exact_v1 requires exact zero/one labels")
        return int(number)
    return int(number > target.get("threshold", 0))


def _group_witness(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["decision_at"]].append(row)
    return [{"decision_at": decision, "sample_ids": [row["sample_id"] for row in group],
             "latest_label_end_at": max(row["label_end_at"] for row in group),
             "latest_label_received_at": max(row["label_received_at"] for row in group)}
            for decision, group in sorted(groups.items())]


def split_folds(rows: Sequence[Mapping], request: Mapping, *, measurement_role=None) -> list[dict]:
    """Route complete decision groups and retain every training exclusion.

    Admission may inspect the complete enrolled JSON. Selecting a role does not
    fit, transform targets, predict, or score rows from the other role. A single
    late label excludes its whole training decision group from both arms.
    """
    request = normalize_request(request)
    _require(measurement_role in {None, "ablation", "walk_forward"}, "unsupported measurement role")
    _require(type(rows) in (list, tuple) and 1 <= len(rows) <= MAX_ROWS, "source row count exceeds fitting bounds")
    validate_observation_rows(rows, evaluation_as_of=max(row["label_received_at"] for row in rows))
    _require(all(row["label_end_at"] - row["decision_at"] == request["target"]["horizon_seconds"] for row in rows),
             "every label interval must match the frozen target horizon")
    ordered = _sorted(rows)
    prior_evaluation = set()
    output = []
    for fold in request["folds"]:
        evaluation_rows = [row for row in ordered if _within(row, fold["validation"]) or _within(row, fold["test"])]
        if measurement_role is None or fold["role"] == measurement_role:
            validation = [row for row in ordered if _within(row, fold["validation"])]
            test = [row for row in ordered if _within(row, fold["test"])]
            _require(test and (fold["validation"] is None or validation), "each declared evaluation partition must contain rows")
            earliest = min(row["decision_at"] for row in evaluation_rows)
            grouped = defaultdict(list)
            for row in ordered:
                if _within(row, fold["train"]):
                    grouped[row["decision_at"]].append(row)
            train, excluded, excluded_rows = [], [], []
            for _, group in sorted(grouped.items()):
                summary = _group_witness(group)[0]
                reasons = []
                if summary["latest_label_received_at"] > fold["fit_as_of"]:
                    reasons.append("label_not_received_by_fit_as_of")
                if summary["latest_label_end_at"] + request["embargo_seconds"] > earliest:
                    reasons.append("split_embargo")
                if reasons:
                    excluded.append({**summary, "reasons": reasons})
                    excluded_rows.extend(group)
                else:
                    train.extend(group)
            train_ids = [row["sample_id"] for row in train]
            reused = [sample_id for sample_id in train_ids if sample_id in prior_evaluation]
            _require(not reused or request["rolling_policy"] == "expanding_received_labels_v1", "undeclared evaluation reuse")
            assigned = {row["sample_id"] for row in train + excluded_rows + validation + test}
            witness = {"schema_version": "icarus-aura-fitting-split-v1", "fold_id": fold["fold_id"],
                       "role": fold["role"], "fold": fold, "clipping_epsilon": CLIPPING_EPSILON,
                       "train_sample_ids": train_ids, "training_groups": _group_witness(train),
                       "validation_sample_ids": [row["sample_id"] for row in validation],
                       "test_sample_ids": [row["sample_id"] for row in test],
                       "excluded_training_groups": excluded,
                       "unused_sample_ids": [row["sample_id"] for row in ordered if row["sample_id"] not in assigned],
                       "reused_evaluation_sample_ids": reused, "earliest_evaluation_decision_at": earliest,
                       "train_rows_sha256": digest(train), "excluded_training_sha256": digest(excluded_rows),
                       "source_row_count": len(ordered), "rolling_policy": request["rolling_policy"],
                       "embargo_seconds": request["embargo_seconds"]}
            output.append({"fold": fold, "train_rows": train, "validation_rows": validation,
                           "test_rows": test, "witness": witness})
        prior_evaluation.update(row["sample_id"] for row in evaluation_rows)
    return output


def _native_model(model):
    _keys(model, {"w", "mu", "sd", "features", "slot", "fit"}, "native fitted model")
    features = _feature_names(model["features"], reserved=True)
    _require(model["slot"] == "logit" and model["fit"] == "newton", "unexpected native fitted model family")
    for key, size in (("w", len(features) + 1), ("mu", len(features)), ("sd", len(features))):
        _require(type(model[key]) is list and len(model[key]) == size, "native fitted model dimensions differ")
        for value in model[key]:
            _finite(value, "native model " + key)
    _require(all(value > 0 for value in model["sd"]), "native preprocessing scales must be positive")
    return model


def _probability(z):
    _finite(z, "computed logit")
    # This explicitly matches the native solver's documented hard saturation.
    if z >= 20:
        return 1.0
    if z <= -20:
        return 0.0
    return 1.0 / (1.0 + math.exp(-z))


def fit_model(train_rows: Sequence[Mapping], feature_names: Sequence[str], config: Mapping) -> dict:
    """Actually fit native Newton logistic regression on exact ``x,y`` rows.

    ``y`` is already converted to integer zero/one. No missing feature or
    implicit numeric conversion reaches the native trainer's generic reader.
    Numerical diagnostics are recomputed independently of its fitting loop.
    """
    config = _learner(config)
    names = _feature_names(feature_names, reserved=True)
    _require(type(train_rows) in (list, tuple) and 20 <= len(train_rows) <= MAX_ROWS,
             "fit needs at least 20 eligible training rows", "INSUFFICIENT_TRAINING")
    native_rows = []
    for row in train_rows:
        _keys(row, {"x", "y"}, "native training row")
        _keys(row["x"], set(names), "native training feature keys")
        _require(type(row["y"]) is int and row["y"] in (0, 1), "training target must be exact binary")
        native_rows.append({"x": {name: _finite(row["x"][name], "training feature") for name in names}, "y": row["y"]})
    _require({row["y"] for row in native_rows} == {0, 1}, "training requires both target classes", "ONE_CLASS_TRAINING")
    try:
        model = logit.fit_newton(native_rows, keys=names, l2=config["l2"],
                                 iters=config["max_iterations"], tol=config["tolerance"])
        _native_model(model)
        n = len(native_rows)
        means = [math.fsum(row["x"][name] for row in native_rows) / n for name in names]
        scales = [math.sqrt(math.fsum((row["x"][name] - mean) ** 2 for row in native_rows) / n)
                  for name, mean in zip(names, means)]
        scales = [scale if scale > 1e-12 else 1.0 for scale in scales]
        _require(all(math.isclose(left, right, rel_tol=1e-12, abs_tol=1e-12)
                     for left, right in zip(model["mu"] + model["sd"], means + scales)),
                 "native training-only preprocessing differs from independent check", "NUMERICAL_REFUSAL")
        gradients = [[] for _ in model["w"]]
        losses = []
        for row in native_rows:
            vector = [1.0] + [(row["x"][name] - mean) / scale
                              for name, mean, scale in zip(names, model["mu"], model["sd"])]
            z = math.fsum(weight * feature for weight, feature in zip(model["w"], vector))
            probability = _probability(z)
            losses.append(max(z, 0) + math.log1p(math.exp(-abs(z))) - row["y"] * z)
            for index, feature in enumerate(vector):
                gradients[index].append((probability - row["y"]) * feature)
        gradient = [math.fsum(values) / n + (1e-9 if index == 0 else config["l2"]) * model["w"][index]
                    for index, values in enumerate(gradients)]
        residual = _finite(max(map(abs, gradient)), "gradient residual")
        objective = math.fsum(losses) / n + .5 * math.fsum(
            (1e-9 if index == 0 else config["l2"]) * weight ** 2 for index, weight in enumerate(model["w"]))
        _finite(objective, "penalized objective")
        _require(residual <= config["max_gradient_residual"],
                 "native fitting did not meet the frozen convergence residual", "NONCONVERGENCE")
    except (ArithmeticError, OverflowError, ValueError) as error:
        if isinstance(error, FittingRefusal):
            raise
        raise FittingRefusal("NUMERICAL_REFUSAL", "native numerical fitting refused: " + str(error)) from error
    return {"model": model, "numerical": {
        "solver": "native_logit_newton_v1", "converged": True, "gradient_linf": residual,
        "maximum_gradient_residual": config["max_gradient_residual"], "penalized_objective": objective,
        "configured_iteration_cap": config["max_iterations"], "configured_step_tolerance": config["tolerance"],
        "actual_iterations": None, "actual_iterations_available": False,
        "intercept_ridge": 1e-9, "standard_deviation_floor": 1e-12,
        "independent_training_statistics_checked": True, "all_parameters_finite": True}}


def predict_model(model: Mapping, feature_rows: Sequence[Mapping]) -> list[dict]:
    """Replay a stored native model; input rows contain identities and ``x`` only."""
    _native_model(model)
    _require(type(feature_rows) in (list, tuple) and len(feature_rows) <= MAX_ROWS, "prediction feature rows exceed bound")
    prepared, predictions = [], []
    seen = set()
    for row in feature_rows:
        _keys(row, {"sample_id", "instrument", "decision_at", "x"}, "feature-only prediction row keys")
        _keys(row["x"], set(model["features"]), "prediction feature keys")
        _require(row["sample_id"] not in seen, "duplicate prediction sample identity")
        seen.add(row["sample_id"])
        features = {name: _finite(row["x"][name], "prediction feature") for name in model["features"]}
        for name in ("sample_id", "instrument"):
            value = row[name]
            _require(type(value) is str and 1 <= len(value) <= 128 and value == value.strip() and value.isprintable(),
                     "prediction identity must be a nonblank printable string")
        _integer(row["decision_at"], "prediction decision_at")
        prepared.append({**_identity(row), "x": features})
    invocations = 0
    try:
        for row in prepared:
            features = row["x"]
            invocations += 1
            sign, probability = logit.predict_sign(model, {"x": features})
            _finite(probability, "native probability", 0, 1)
            expected = _probability(math.fsum([model["w"][0]] + [weight * (features[name] - mean) / scale
                                                                for weight, name, mean, scale in zip(model["w"][1:], model["features"], model["mu"], model["sd"])]))
            _require(math.isclose(probability, expected, rel_tol=1e-12, abs_tol=1e-12) and sign == (1 if probability >= .5 else -1),
                     "native prediction differs from independent stored-model replay", "NUMERICAL_REFUSAL")
            predictions.append({**_identity(row), "probability": probability})
    except (ArithmeticError, ValueError) as error:
        if isinstance(error, FittingRefusal):
            error.work_completed = {"native_predict_invocations": invocations}
            raise
        raise FittingRefusal("NUMERICAL_REFUSAL", "native prediction numerical refusal: " + str(error),
                             work_completed={"native_predict_invocations": invocations}) from error
    return predictions


def _seal(body, key):
    return {**body, key: digest(body)}


def _artifact_bindings(manifest, request):
    return {key: manifest[key] for key in ("candidate_id", "mechanism_sha256", "protocol_sha256",
                                          "implementation_sha256", "registration_sha256")} | {
        "dataset_id": request["dataset_id"], "dataset_sha256": request["dataset_sha256"],
        "source_admission_sha256": request["source_admission_sha256"], "clipping_epsilon": CLIPPING_EPSILON}


def _feature_view(row, mechanism, names):
    features = {}
    for name in names:
        if name == SCORE_FEATURE:
            try:
                features[name] = math.fsum(mechanism["weights"][key] * row["features"][key] for key in mechanism["inputs"])
            except (ArithmeticError, OverflowError) as error:
                raise FittingRefusal("NONFINITE_SCORE", "immutable score is nonfinite") from error
            _finite(features[name], "immutable candidate score")
        else:
            features[name] = row["features"][name]
    return {**_identity(row), "x": features}


def _score_pair(baseline, augmented, outcomes):
    expected = [_identity(row) for row in outcomes["rows"]]
    _require(expected and len(expected) <= MAX_ROWS, "paired scoring needs a bounded nonempty cohort")
    _require(expected == [_identity(row) for row in baseline["rows"]] == [_identity(row) for row in augmented["rows"]],
             "paired prediction/outcome sample parity differs")
    _require(len({row["sample_id"] for row in expected}) == len(expected), "duplicate paired sample identity")
    _require(expected == _sorted(expected), "paired cohort order is not chronological")
    row_scores, grouped = [], defaultdict(list)
    for left, right, outcome in zip(baseline["rows"], augmented["rows"], outcomes["rows"]):
        target = outcome["target"]
        _require(type(target) is int and target in (0, 1), "scoring target must be exact binary")
        measurements = {}
        for arm, row in (("baseline", left), ("augmented", right)):
            raw = _finite(row["probability"], "retained raw probability", 0, 1)
            probability = max(CLIPPING_EPSILON, min(1 - CLIPPING_EPSILON, raw))
            measurements[arm] = {"log_loss": -math.log(probability if target else 1 - probability),
                                 "brier": (raw - target) ** 2, "accuracy": float((raw >= .5) == bool(target))}
        item = {**_identity(outcome), **measurements,
                "log_loss_gain": measurements["baseline"]["log_loss"] - measurements["augmented"]["log_loss"],
                "brier_gain": measurements["baseline"]["brier"] - measurements["augmented"]["brier"],
                "accuracy_gain": measurements["augmented"]["accuracy"] - measurements["baseline"]["accuracy"]}
        row_scores.append(item)
        grouped[outcome["decision_at"]].append(item)
    groups = []
    for decision, rows in sorted(grouped.items()):
        groups.append({"decision_at": decision, "row_count": len(rows),
                       **{arm: {metric: math.fsum(row[arm][metric] for row in rows) / len(rows)
                                for metric in ("log_loss", "brier", "accuracy")}
                          for arm in ("baseline", "augmented")},
                       **{gain: math.fsum(row[gain] for row in rows) / len(rows)
                          for gain in ("log_loss_gain", "brier_gain", "accuracy_gain")}})
    metrics = _group_metrics(groups)
    body = {"schema_version": "icarus-aura-paired-scoring-v1", "fold_id": outcomes["fold_id"],
            "role": outcomes["role"], "partition": outcomes["partition"], "clipping_epsilon": CLIPPING_EPSILON,
            "baseline_model_sha256": baseline["model_sha256"], "augmented_model_sha256": augmented["model_sha256"],
            "baseline_prediction_sha256": baseline["prediction_sha256"],
            "augmented_prediction_sha256": augmented["prediction_sha256"], "outcome_sha256": outcomes["outcome_sha256"],
            "paired_sample_sha256": digest(expected), "metrics": metrics, "row_scores": row_scores, "group_scores": groups}
    return _seal(body, "scoring_sha256")


def _group_metrics(groups):
    _require(groups, "a measured group cohort cannot be empty")
    return {"row_count": sum(group["row_count"] for group in groups), "decision_group_count": len(groups),
            **{arm: {metric: math.fsum(group[arm][metric] for group in groups) / len(groups)
                     for metric in ("log_loss", "brier", "accuracy")} for arm in ("baseline", "augmented")},
            **{"mean_" + gain: math.fsum(group[gain] for group in groups) / len(groups)
               for gain in ("log_loss_gain", "brier_gain", "accuracy_gain")}}


def _summarize(scoring, request, role, artifact_hashes):
    tests = [cohort for cohort in scoring if cohort["partition"] == "test"]
    groups = [group for cohort in tests for group in cohort["group_scores"]]
    _require(len({group["decision_at"] for group in groups}) == len(groups), "test decision groups overlap between folds")
    metrics = _group_metrics(groups)
    criteria = request["acceptance"][role]
    positive_fraction = sum(cohort["metrics"]["mean_log_loss_gain"] > 0 for cohort in tests) / len(tests)
    metrics.update(measurement_role=role, measurement_kind="retrained_feature_availability_ablation" if role == "ablation" else "chronological_paired_predictive_loss",
                   fold_count=len(tests), positive_fold_fraction=positive_fraction,
                   per_fold=[{"fold_id": cohort["fold_id"], **cohort["metrics"]} for cohort in tests],
                   aggregation="equal_decision_groups", clipping_epsilon=CLIPPING_EPSILON,
                   acceptance=criteria, acceptance_partition="test", acceptance_support_scope="each_test_fold",
                   mechanism_executed=True, scientific_performance_evaluated=True,
                   market_performance_evaluated=False, candidate_weights_changed=False,
                   evidence_artifact_hashes=artifact_hashes)
    supported = all(cohort["metrics"]["row_count"] >= criteria["minimum_rows"] and
                    cohort["metrics"]["decision_group_count"] >= criteria["minimum_groups"] for cohort in tests)
    if not supported:
        return metrics, "INCONCLUSIVE", ["INSUFFICIENT_DECLARED_TEST_SUPPORT"]
    passed = (metrics["mean_log_loss_gain"] > 0 and metrics["mean_log_loss_gain"] >= criteria["minimum_mean_log_loss_gain"]
              and positive_fraction >= criteria["minimum_positive_fold_fraction"])
    return metrics, "PASS" if passed else "FAIL", ["EMPIRICAL_DEVELOPMENT_THRESHOLD_MET" if passed else "EMPIRICAL_DEVELOPMENT_THRESHOLD_NOT_MET"]


def evaluate_payload(payload: Mapping) -> dict:
    """Public host entry point: run only the preregistered WALK_FORWARD role."""
    return evaluate_fitting(payload, measurement_role="walk_forward")


def evaluate_fitting(payload: Mapping, *, measurement_role="walk_forward") -> dict:
    """Execute only the selected role inside its already claimed stage attempt."""
    _require(measurement_role in {"ablation", "walk_forward"}, "unsupported measurement role")
    _keys(payload, {"candidate", "manifest", "artifact_json", "artifact_provenance_json", "evaluation_clock"}, "fitting payload")
    candidate = normalize_candidate(payload["candidate"])
    _require(candidate["candidate_id"] == payload["candidate"].get("candidate_id"), "candidate identity mismatch")
    manifest = payload["manifest"]
    request, registration = _check_manifest(manifest, measurement_role=measurement_role, candidate=candidate)
    mechanism = normalize_mechanism(candidate["mechanism"])
    _require(SCORE_FEATURE not in mechanism["inputs"], "reserved score feature cannot be a mechanism input")
    for name in ("artifact_json", "artifact_provenance_json"):
        _keys(payload[name], {"signal_dataset"}, name)
    raw = payload["artifact_json"]["signal_dataset"]
    _require(type(raw) is str and len(raw.encode("utf-8")) <= MAX_DATASET_BYTES, "dataset exceeds byte bound")
    _require(hashlib.sha256(raw.encode("utf-8")).hexdigest() == registration["sha256"], "exact dataset byte hash mismatch")
    dataset = strict_json(raw)
    _keys(dataset, {"schema_version", "dataset_id", "data_kind", "partition", "evaluation_as_of", "rows"}, "signal dataset")
    _require(dataset["schema_version"] == "icarus-aura-signal-dataset-v1" and dataset["dataset_id"] == request["dataset_id"], "dataset schema/identity differs")
    for name in ("data_kind", "partition", "evaluation_as_of"):
        _require(type(dataset[name]) is type(registration[name]) and dataset[name] == registration[name], f"dataset {name} differs from independent registration")
    evaluation_clock = _integer(payload["evaluation_clock"], "evaluation_clock")
    _require(dataset["evaluation_as_of"] <= evaluation_clock, "dataset evaluation cutoff is after the trusted evaluation clock")
    rows = dataset["rows"]
    _require(type(rows) is list and 20 <= len(rows) <= manifest["bounds"].get("max_rows", MAX_ROWS), "dataset row count is outside fitting bounds")
    timing = validate_observation_rows(rows, evaluation_as_of=dataset["evaluation_as_of"], embargo_seconds=0)
    provenance = validate_bound_provenance(registration, payload["artifact_provenance_json"]["signal_dataset"],
                                           dataset_id=request["dataset_id"], dataset=dataset, timing_witness=timing)
    required_features = set(request["baseline_inputs"]) | set(mechanism["inputs"])
    for row in rows:
        _require(required_features <= set(row["features"]) and SCORE_FEATURE not in row["features"], "dataset is missing declared features or contains the reserved score feature")
    splits = split_folds(rows, request, measurement_role=measurement_role)
    artifacts = {name: [] for name in _ARTIFACT_TYPES}
    common = _artifact_bindings(manifest, request)
    work = {"evaluations": 1, "fits_started": 0, "fits_completed": 0, "native_fit_invocations": 0,
            "native_predict_invocations": 0, "prediction_batches_completed": 0,
            "predictions_scored": 0, "paired_rows_scored": 0, "folds_completed": 0}
    try:
        for split in splits:
            fold = split["fold"]
            witness = _seal({**split["witness"], **common}, "split_sha256")
            artifacts["split_witnesses"].append(witness)
            train = split["train_rows"]
            _require(len(train) >= 20, "fit needs at least 20 eligible training rows", "INSUFFICIENT_TRAINING")
            labels = [_target(row["label"], request["target"]) for row in train]
            _require(set(labels) == {0, 1}, "training requires both target classes", "ONE_CLASS_TRAINING")
            fitted_models = {}
            for arm, names in (("baseline", request["baseline_inputs"]),
                               ("augmented", request["baseline_inputs"] + [SCORE_FEATURE])):
                projected = [_feature_view(row, mechanism, names) for row in train]
                native_rows = [{"x": row["x"], "y": label} for row, label in zip(projected, labels)]
                work["fits_started"] += 1
                work["native_fit_invocations"] += 1
                fitted = fit_model(native_rows, names, request["learner"])
                work["fits_completed"] += 1
                model = _seal({"schema_version": "icarus-aura-fitted-model-v1", **common,
                               "source_repo": manifest["source_repo"], "source_commit": manifest["source_commit"],
                               "fold_id": fold["fold_id"], "role": measurement_role, "arm": arm,
                               "fit_as_of": fold["fit_as_of"], "split_sha256": witness["split_sha256"],
                               "target": request["target"], "learner": request["learner"], "preprocessor": request["preprocessor"],
                               "train_rows_sha256": witness["train_rows_sha256"],
                               "excluded_training_sha256": witness["excluded_training_sha256"],
                               "training_sample_count": len(train), "training_group_count": len(witness["training_groups"]),
                               "class_counts": {"0": labels.count(0), "1": labels.count(1)}, **fitted}, "model_sha256")
                artifacts["models"].append(model)
                fitted_models[arm] = model
            for partition in ("validation", "test"):
                cohort = split[partition + "_rows"]
                if not cohort:
                    continue
                feature_rows_hash = digest([{**_identity(row), "features": row["features"]} for row in cohort])
                outcomes = _seal({"schema_version": "icarus-aura-outcome-cohort-v1", **common,
                                  "fold_id": fold["fold_id"], "role": measurement_role, "partition": partition,
                                  "target": request["target"], "rows": [
                                      {**_identity(row), "label": row["label"], "target": _target(row["label"], request["target"]),
                                       **{clock: row[clock] for clock in ("label_end_at", "label_available_at", "label_received_at")}}
                                      for row in cohort]}, "outcome_sha256")
                artifacts["outcome_cohorts"].append(outcomes)
                predictions = {}
                for arm, model in fitted_models.items():
                    projected = [_feature_view(row, mechanism, model["model"]["features"]) for row in cohort]
                    predicted = predict_model(model["model"], projected)
                    work["native_predict_invocations"] += len(projected)
                    batch = _seal({"schema_version": "icarus-aura-prediction-batch-v1", **common,
                                   "fold_id": fold["fold_id"], "role": measurement_role, "partition": partition, "arm": arm,
                                   "model_sha256": model["model_sha256"], "source_rows_sha256": feature_rows_hash,
                                   "model_inputs_sha256": digest(projected), "rows": predicted}, "prediction_sha256")
                    predictions[arm] = batch
                    artifacts["prediction_batches"].append(batch)
                    work["prediction_batches_completed"] += 1
                artifacts["scoring_cohorts"].append(_score_pair(predictions["baseline"], predictions["augmented"], outcomes))
                work["paired_rows_scored"] += len(cohort)
                work["predictions_scored"] += 2 * len(cohort)
            work["folds_completed"] += 1
    except FittingRefusal as error:
        work["native_predict_invocations"] += error.work_completed.get("native_predict_invocations", 0)
        error.work_completed = dict(work)
        raise
    hashes = {name: [artifact[key] for artifact in artifacts[name]] for name, key in _ARTIFACT_TYPES.items()}
    metrics, outcome, reasons = _summarize(artifacts["scoring_cohorts"], request, measurement_role, hashes)
    report = {"schema_version": SCHEMA_VERSION, "stage": manifest["stage"],
              **{key: manifest[key] for key in _BINDINGS}, "state": "completed", "assessment_state": "measured",
              "outcome": outcome, "reason_codes": reasons, "metrics": metrics, "work_completed": work,
              "evidence_artifacts": artifacts, "diagnostics": {"timing_witness": timing,
                  "source_provenance": provenance,
                  "provenance_json": payload["artifact_provenance_json"]["signal_dataset"],
                  "data_kind": dataset["data_kind"], "partition": "development",
                  "whole_enrolled_json_integrity_checked": True, "fit_and_scoring_role": measurement_role},
              "claim_scope": "Predeclared empirical development comparison of a fixed native learner with and without the unchanged AURA score; no market qualification or causal proof.",
              "limitations": [
                  "The whole independently enrolled development JSON is parsed and integrity-checked; only the selected role is fitted and scored.",
                  "Native solver iteration counts are unavailable; the independent gradient residual establishes the declared numerical convergence criterion.",
                  "Nonoverlapping labels and equal decision-group weights do not establish group independence or correct earlier research selection.",
                  "Validation is descriptive; no model-family, feature, threshold, hyperparameter or candidate-weight selection occurs.",
                  "Implementation execution identity, actual resource use, source admission and durable stage receipts are controlled by the common host.",
              ], **AUTHORITY}
    try:
        validate_report(report, manifest)
    except ValueError as error:
        if isinstance(error, FittingRefusal):
            error.work_completed = dict(work)
            raise
        raise FittingRefusal("REPORT_REFUSAL", str(error), work_completed=work) from error
    return report


def _verify_seal(artifact, key):
    _require(isinstance(artifact, Mapping) and key in artifact, "retained artifact lacks its identity hash")
    _hash(artifact[key], key)
    _require(artifact[key] == digest({name: value for name, value in artifact.items() if name != key}), "retained artifact hash mismatch")


def _validate_retained_temporal_witness(witness, registration, request, bounds):
    """Check the frozen v1 declaration semantics without reopening observations.

    The retained rows digest is a binding, not a reconstruction of unavailable
    source rows. The host authenticates the producing execution; v2 additionally
    binds the exact source sidecar through the shared retained-source validator.
    """
    fixed = {
        "schema_version": TEMPORAL_SCHEMA, "scope": "DECLARED_TEMPORAL_CONTRACT_ONLY",
        "embargo_seconds": 0, "rules_sha256": digest(TEMPORAL_RULES),
        "checks": {"feature_receipt_at_or_before_decision": True,
                   "label_receipt_at_or_before_evaluation": True, "distinct_sample_ids": True,
                   "distinct_instrument_decisions": True,
                   "nonoverlapping_label_intervals_with_embargo": True, "all_rows_retained": True},
        "source_authenticity_verified": False, "feature_generation_causality_verified": False,
        "statistical_independence_verified": False,
        "limitations": [
            "Timestamps and identities are declared inputs, not independently attested source evidence.",
            "Feature availability applies to the whole row; feature construction is not reconstructed.",
            "Non-overlapping label intervals do not establish statistical independence.",
            "Dataset licensing and protected-holdout exclusion require separate admission evidence.",
        ], **AUTHORITY,
    }
    variable = {"row_count", "decision_group_count", "instrument_count", "evaluation_as_of",
                "first_decision_at", "last_decision_at", "last_label_received_at",
                "minimum_intergroup_gap_seconds", "rows_sha256", "witness_sha256"}
    _keys(witness, set(fixed) | variable, "retained temporal witness")
    _verify_seal(witness, "witness_sha256")
    _require(canonical({key: witness[key] for key in fixed}) == canonical(fixed),
             "retained temporal witness fixed rules, checks, scope or authority differ")
    row_count = _integer(witness["row_count"], "temporal row_count", 20, bounds.get("max_rows", MAX_ROWS))
    groups = _integer(witness["decision_group_count"], "temporal decision_group_count", 1, row_count)
    instruments = _integer(witness["instrument_count"], "temporal instrument_count", 1, row_count)
    _require(row_count <= groups * instruments, "temporal row and unique group/instrument counts contradict")
    clocks = {key: _integer(witness[key], "temporal " + key) for key in
              ("evaluation_as_of", "first_decision_at", "last_decision_at", "last_label_received_at")}
    first, last = clocks["first_decision_at"], clocks["last_decision_at"]
    horizon = request["target"]["horizon_seconds"]
    _require(clocks["evaluation_as_of"] == registration["evaluation_as_of"]
             and first <= last and last + horizon <= clocks["last_label_received_at"] <= clocks["evaluation_as_of"],
             "retained temporal witness clocks contradict the admitted horizon or cutoff")
    if groups == 1:
        _require(first == last and witness["minimum_intergroup_gap_seconds"] is None,
                 "single-group temporal witness cannot claim a distinct decision range or gap")
    else:
        gap = _integer(witness["minimum_intergroup_gap_seconds"], "temporal minimum_intergroup_gap_seconds")
        _require(first < last and (groups - 1) * (horizon + gap) <= last - first,
                 "temporal decision count, horizon and minimum gap exceed the retained clock range")
    _hash(witness["rows_sha256"], "temporal rows_sha256")


def validate_report(report: Mapping, manifest: Mapping) -> dict:
    """Check retained identities, complete pairing and scoring without fitting.

    Content hashes establish internal consistency. The common host separately
    authenticates that its accepted child implementation produced the report.
    """
    _require(isinstance(report, Mapping), "fitting report must be a mapping")
    role = "ablation" if manifest.get("stage") == "ABLATION" else "walk_forward"
    request, registration = _check_manifest(manifest, measurement_role=role)
    _require(report.get("schema_version") == SCHEMA_VERSION and report.get("stage") == manifest["stage"], "report schema/stage identity mismatch")
    _require(all(report.get(key) == manifest[key] for key in _BINDINGS), "report manifest identity mismatch")
    _require(report.get("execution_authorized") is False and report.get("production_decision_authorized") is False,
             "fitting report cannot grant authority")
    _require(report.get("state") == "completed" and report.get("assessment_state") == "measured", "only completed measurements satisfy this report contract")
    diagnostics = report.get("diagnostics")
    _keys(diagnostics, {"timing_witness", "source_provenance", "provenance_json", "data_kind", "partition",
                        "whole_enrolled_json_integrity_checked", "fit_and_scoring_role"}, "fitting diagnostics")
    timing = diagnostics["timing_witness"]
    _validate_retained_temporal_witness(timing, registration, request, manifest["bounds"])
    _require(diagnostics["data_kind"] == registration["data_kind"]
             and diagnostics["partition"] == "development" and diagnostics["fit_and_scoring_role"] == role
             and diagnostics["whole_enrolled_json_integrity_checked"] is True, "report temporal/source diagnostic binding differs")
    if "schema_version" not in registration:
        _require(diagnostics["provenance_json"] is None and diagnostics["source_provenance"] is None,
                 "legacy registration requires null retained provenance and source binding")
    else:
        validate_retained_source_binding(registration, diagnostics["provenance_json"],
                                         diagnostics["source_provenance"], timing)
    artifacts = report.get("evidence_artifacts")
    _keys(artifacts, set(_ARTIFACT_TYPES), "evidence artifacts")
    common = _artifact_bindings(manifest, request)
    hashes = {}
    for name, key in _ARTIFACT_TYPES.items():
        _require(type(artifacts[name]) is list and len(artifacts[name]) <= MAX_FOLDS * 4, "retained artifact count outside bound")
        hashes[name] = []
        for artifact in artifacts[name]:
            _verify_seal(artifact, key)
            _require(artifact.get("schema_version") == _ARTIFACT_SCHEMAS[name], "retained artifact schema differs")
            _require(artifact.get("clipping_epsilon") == CLIPPING_EPSILON and type(artifact.get("clipping_epsilon")) is float,
                     "artifact clipping policy differs")
            if name != "scoring_cohorts":
                _require(all(artifact.get(field) == value for field, value in common.items()), "artifact source/protocol binding differs")
            hashes[name].append(artifact[key])
        _require(len(set(hashes[name])) == len(hashes[name]), "duplicate retained artifact identity")
    folds = {fold["fold_id"]: fold for fold in request["folds"] if fold["role"] == role}
    split_by_fold = {}
    for split in artifacts["split_witnesses"]:
        fold_id = split["fold_id"]
        _require(fold_id in folds and fold_id not in split_by_fold and split["fold"] == folds[fold_id] and split["role"] == role,
                 "split witness fold identity differs")
        ids = split["train_sample_ids"] + split["validation_sample_ids"] + split["test_sample_ids"] + split["unused_sample_ids"]
        ids += [sample for group in split["excluded_training_groups"] for sample in group["sample_ids"]]
        _require(len(ids) == len(set(ids)) == split["source_row_count"], "split witness loses or duplicates source rows")
        _require(split["source_row_count"] == timing["row_count"], "split/source timing row counts differ")
        _require(20 <= len(split["train_sample_ids"]) <= MAX_ROWS, "retained training sample count outside bound")
        _require([sample for group in split["training_groups"] for sample in group["sample_ids"]] == split["train_sample_ids"], "split training group/sample parity differs")
        for group in split["training_groups"]:
            _require(folds[fold_id]["train"]["start_at"] <= group["decision_at"] < folds[fold_id]["train"]["end_at"], "retained training group is outside frozen window")
            _require(group["latest_label_received_at"] <= folds[fold_id]["fit_as_of"] and
                     group["latest_label_end_at"] + request["embargo_seconds"] <= split["earliest_evaluation_decision_at"],
                     "retained training group violates label cutoff or embargo")
        _require(set(split["reused_evaluation_sample_ids"]) <= set(split["train_sample_ids"]), "reused rows differ from training cohort")
        _require(not split["reused_evaluation_sample_ids"] or request["rolling_policy"] == "expanding_received_labels_v1", "report contains undeclared evaluation reuse")
        split_by_fold[fold_id] = split
    _require(set(split_by_fold) == set(folds), "report omits or adds selected folds")
    model_by_key = {}
    for model in artifacts["models"]:
        key = (model["fold_id"], model["arm"])
        _require(key not in model_by_key and key[0] in folds and key[1] in {"baseline", "augmented"}, "model fold/arm parity differs")
        split = split_by_fold[key[0]]
        expected_features = request["baseline_inputs"] + ([SCORE_FEATURE] if key[1] == "augmented" else [])
        _native_model(model["model"])
        _require(model["model"]["features"] == expected_features and model["target"] == request["target"]
                 and model["learner"] == request["learner"] and model["preprocessor"] == request["preprocessor"], "model frozen recipe differs")
        _require(model["role"] == role and model["fit_as_of"] == folds[key[0]]["fit_as_of"] and model["split_sha256"] == split["split_sha256"], "model split/cutoff identity differs")
        _require(model["source_repo"] == manifest["source_repo"] and model["source_commit"] == manifest["source_commit"], "model source identity differs")
        _require(model["training_sample_count"] == len(split["train_sample_ids"]) and model["training_group_count"] == len(split["training_groups"])
                 and model["train_rows_sha256"] == split["train_rows_sha256"] and model["excluded_training_sha256"] == split["excluded_training_sha256"], "model training cohort differs")
        _keys(model["class_counts"], {"0", "1"}, "model class counts")
        _require(all(type(count) is int and count > 0 for count in model["class_counts"].values())
                 and sum(model["class_counts"].values()) == model["training_sample_count"], "model class counts differ")
        numerical = model["numerical"]
        _require(numerical["converged"] is True and numerical["solver"] == request["learner"]["name"], "model numerical convergence evidence differs")
        _finite(numerical["gradient_linf"], "retained gradient residual", 0, request["learner"]["max_gradient_residual"])
        _finite(numerical["penalized_objective"], "retained penalized objective", 0)
        expected_numerical = {
            "solver": request["learner"]["name"], "converged": True,
            "gradient_linf": numerical["gradient_linf"], "penalized_objective": numerical["penalized_objective"],
            "maximum_gradient_residual": request["learner"]["max_gradient_residual"],
            "configured_iteration_cap": request["learner"]["max_iterations"],
            "configured_step_tolerance": request["learner"]["tolerance"],
            "actual_iterations": None, "actual_iterations_available": False,
            "intercept_ridge": 1e-9, "standard_deviation_floor": 1e-12,
            "independent_training_statistics_checked": True, "all_parameters_finite": True,
        }
        _require(canonical(numerical) == canonical(expected_numerical), "numerical evidence/configuration differs from frozen native solver")
        model_by_key[key] = model
    _require(set(model_by_key) == {(fold_id, arm) for fold_id in folds for arm in ("baseline", "augmented")}, "report lacks an exact fitted pair for every selected fold")
    for fold_id in folds:
        _require(model_by_key[fold_id, "baseline"]["class_counts"] == model_by_key[fold_id, "augmented"]["class_counts"],
                 "paired training targets differ between fitted arms")
    predictions = {}
    for batch in artifacts["prediction_batches"]:
        key = (batch["fold_id"], batch["partition"], batch["arm"])
        _require(key not in predictions and key[0] in folds and key[1] in {"validation", "test"}
                 and key[2] in {"baseline", "augmented"}, "prediction fold/partition/arm differs")
        model = model_by_key[key[0], key[2]]
        _require(batch["role"] == role and batch["model_sha256"] == model["model_sha256"], "prediction model binding differs")
        _hash(batch["source_rows_sha256"], "prediction source rows hash")
        _hash(batch["model_inputs_sha256"], "model feature input hash")
        _require([row["sample_id"] for row in batch["rows"]] == split_by_fold[key[0]][key[1] + "_sample_ids"], "prediction sample/split parity differs")
        predictions[key] = batch
    outcomes = {}
    for cohort in artifacts["outcome_cohorts"]:
        key = (cohort["fold_id"], cohort["partition"])
        _require(key not in outcomes and key[0] in folds and key[1] in {"validation", "test"}, "outcome fold/partition differs")
        _require(cohort["role"] == role and cohort["target"] == request["target"], "outcome target/role binding differs")
        _require([row["sample_id"] for row in cohort["rows"]] == split_by_fold[key[0]][key[1] + "_sample_ids"], "outcome sample/split parity differs")
        for row in cohort["rows"]:
            _require(_within(row, folds[key[0]][key[1]]) and row["target"] == _target(row["label"], request["target"]), "outcome cohort window or target differs")
            _require(row["label_end_at"] - row["decision_at"] == request["target"]["horizon_seconds"]
                     and row["label_end_at"] <= row["label_available_at"] <= row["label_received_at"] <= registration["evaluation_as_of"], "outcome timing differs")
        outcomes[key] = cohort
    expected_cohorts = {(fold_id, partition) for fold_id, fold in folds.items()
                        for partition in ("validation", "test") if fold[partition] is not None}
    _require(set(outcomes) == expected_cohorts and set(predictions) == {(*key, arm) for key in expected_cohorts for arm in ("baseline", "augmented")}, "report omits or adds evaluation cohorts")
    known_groups = [group for split in split_by_fold.values()
                    for group in split["training_groups"] + split["excluded_training_groups"]]
    known_outcomes = [row for cohort in outcomes.values() for row in cohort["rows"]]
    known_decisions = {item["decision_at"] for item in known_groups + known_outcomes}
    _require(len(known_decisions) <= timing["decision_group_count"]
             and len({row["instrument"].casefold() for row in known_outcomes}) <= timing["instrument_count"]
             and timing["first_decision_at"] <= min(known_decisions) <= max(known_decisions) <= timing["last_decision_at"],
             "retained temporal counts/clocks contradict measured cohort coverage")
    _require(all(group["latest_label_received_at"] <= timing["last_label_received_at"] for group in known_groups)
             and all(row["label_received_at"] <= timing["last_label_received_at"] for row in known_outcomes),
             "retained temporal label receipt bound contradicts measured cohorts")
    scoring, score_keys = [], set()
    for score in artifacts["scoring_cohorts"]:
        key = (score["fold_id"], score["partition"])
        _require(key in outcomes and key not in score_keys, "scoring cohort differs")
        score_keys.add(key)
        baseline = predictions[(key[0], key[1], "baseline")]
        augmented = predictions[(key[0], key[1], "augmented")]
        _require(baseline["source_rows_sha256"] == augmented["source_rows_sha256"], "paired prediction source cohort differs")
        expected = _score_pair(baseline, augmented, outcomes[key])
        _require(canonical(score) == canonical(expected), "recomputed scoring arithmetic or pairing differs")
        scoring.append(expected)
    _require(score_keys == expected_cohorts, "report omits scoring cohorts")
    metrics, outcome, reasons = _summarize(scoring, request, role, hashes)
    _require(canonical(report.get("metrics")) == canonical(metrics) and report.get("outcome") == outcome
             and report.get("reason_codes") == reasons, "report aggregate scoring arithmetic or measured outcome differs")
    paired_rows = sum(len(cohort["rows"]) for cohort in outcomes.values())
    expected_work = {"evaluations": 1, "fits_started": 2 * len(folds), "fits_completed": 2 * len(folds),
                     "native_fit_invocations": 2 * len(folds), "native_predict_invocations": 2 * paired_rows,
                     "prediction_batches_completed": 2 * len(expected_cohorts), "predictions_scored": 2 * paired_rows,
                     "paired_rows_scored": paired_rows, "folds_completed": len(folds)}
    _keys(report.get("work_completed"), expected_work, "report measured work counters")
    _require(all(type(value) is int for value in report["work_completed"].values())
             and report["work_completed"] == expected_work, "report measured work counters differ")
    canonical(metrics, max_bytes=MAX_METRIC_BYTES)
    canonical(report, max_bytes=MAX_REPORT_BYTES)
    return dict(report)
