"""Early retrained feature-removal ablation with a structural novelty check.

The underlying native fitter measures two real models. This consumer separately
checks exact sample pairing and probability losses, then prevents a duplicated
baseline feature from claiming new information through changed L2 geometry.
"""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
import math

from . import aura_fitting_worker as fitting
from .aura_worker import AUTHORITY, canonical, digest, normalize_mechanism
from .foundry import normalize_candidate

STAGE = "ABLATION"
REQUEST_KEY = "aura_fitting"
SCHEMA_VERSION = "icarus-aura-ablation-run-v1"
MAX_REPORT_BYTES = 2_097_152
normalize_request = fitting.normalize_request
required_artifacts = fitting.required_artifacts


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _candidate(candidate, manifest):
    normalized = normalize_candidate(candidate)
    _require(canonical(normalized) == canonical(candidate), "ablation candidate definition changed")
    expected = {"candidate_id": normalized["candidate_id"], "source_repo": normalized["source_repo"],
                "source_commit": normalized["source_commit"],
                "evaluation_contract_hash": normalized["evaluation_contract"]["contract_hash"],
                "mechanism_sha256": digest(normalized["mechanism"])}
    _require(all(manifest.get(key) == value for key, value in expected.items()), "ablation candidate/manifest binding differs")
    _require(manifest["stage"] == STAGE, "ablation requires its own early native stage")
    _require(normalize_request(normalized["metadata"].get(REQUEST_KEY)) == manifest["request"],
             "ablation recipe differs from immutable candidate")
    return normalized


def _witness(candidate, measured, manifest):
    request = normalize_request(manifest["request"])
    mechanism = normalize_mechanism(candidate["mechanism"])
    contributing = sorted(key for key, weight in mechanism["weights"].items() if weight != 0)
    redundant = set(contributing) <= set(request["baseline_inputs"])
    artifacts = measured["evidence_artifacts"]
    predictions = {batch["prediction_sha256"]: batch for batch in artifacts["prediction_batches"]}
    outcomes = {cohort["outcome_sha256"]: cohort for cohort in artifacts["outcome_cohorts"]}
    models = {model["model_sha256"]: model for model in artifacts["models"]}
    group_gains, paired_ids, pairings = defaultdict(list), [], []
    identity = lambda row: (row["sample_id"], row["instrument"], row["decision_at"])
    for cohort in artifacts["scoring_cohorts"]:
        _require(cohort["role"] == "ablation", "later walk-forward results cannot enter early ablation")
        if cohort["partition"] != "test":
            continue
        arms = {arm: predictions[cohort[arm + "_prediction_sha256"]] for arm in ("baseline", "augmented")}
        labels = outcomes[cohort["outcome_sha256"]]["rows"]
        _require([identity(row) for row in labels] == [identity(row) for row in arms["baseline"]["rows"]]
                 == [identity(row) for row in arms["augmented"]["rows"]], "ablation pairs differ")
        for arm, expected in (("baseline", request["baseline_inputs"]),
                              ("augmented", request["baseline_inputs"] + [fitting.SCORE_FEATURE])):
            model = models[arms[arm]["model_sha256"]]
            _require(model["model"]["features"] == expected, "removal/refit changed declared feature arms")
        for baseline, augmented, target in zip(arms["baseline"]["rows"], arms["augmented"]["rows"], labels):
            losses = []
            for row in (baseline, augmented):
                p = max(fitting.CLIPPING_EPSILON, min(1 - fitting.CLIPPING_EPSILON, row["probability"]))
                losses.append(-math.log(p if target["target"] else 1 - p))
            group_gains[target["decision_at"]].append(losses[0] - losses[1])
            paired_ids.append(identity(target))
        pairings.append({"fold_id": cohort["fold_id"], "paired_sample_sha256": cohort["paired_sample_sha256"],
                         "baseline_prediction_sha256": arms["baseline"]["prediction_sha256"],
                         "augmented_prediction_sha256": arms["augmented"]["prediction_sha256"],
                         "outcome_sha256": cohort["outcome_sha256"]})
    _require(paired_ids and len(set(paired_ids)) == len(paired_ids), "ablation needs unique actual paired samples")
    mean_gain = math.fsum(math.fsum(values) / len(values) for values in group_gains.values()) / len(group_gains)
    _require(math.isclose(mean_gain, measured["metrics"]["mean_log_loss_gain"], rel_tol=1e-12, abs_tol=1e-12),
             "independent paired loss calculation differs")
    witness = {"schema_version": "icarus-aura-ablation-witness-v1",
               "mechanism_sha256": manifest["mechanism_sha256"], "protocol_sha256": manifest["protocol_sha256"],
               "baseline_inputs": request["baseline_inputs"], "nonzero_score_inputs": contributing,
               "structurally_redundant_score": redundant, "sample_count": len(paired_ids),
               "decision_group_count": len(group_gains), "paired_samples_sha256": digest(paired_ids),
               "pairings": pairings, "independently_recomputed_mean_log_loss_gain": mean_gain,
               "structural_check_scope": "declared linear combination of baseline inputs only",
               "causal_information_verified": False, **AUTHORITY}
    witness["witness_sha256"] = digest(witness)
    return witness


def _compose(candidate, measured, manifest):
    witness = _witness(candidate, measured, manifest)
    redundant = witness["structurally_redundant_score"]
    outcome = "FAIL" if redundant else measured["outcome"]
    metrics = {**measured["metrics"], "structurally_redundant_score": redundant,
               "additional_feature_contribution_supported": outcome == "PASS",
               "raw_fitting_outcome": measured["outcome"], "ablation_witness_sha256": witness["witness_sha256"]}
    canonical(metrics, max_bytes=65_536)
    return {"schema_version": SCHEMA_VERSION, "stage": STAGE,
            **{key: manifest[key] for key in ("run_id", "candidate_id", "evaluation_contract_hash", "mechanism_sha256",
                "parameters_sha256", "registration_sha256", "protocol_sha256", "implementation_sha256")},
            "state": "completed", "assessment_state": "measured", "outcome": outcome, "metrics": metrics,
            "reason_codes": ["SCORE_IS_DECLARED_BASELINE_LINEAR_COMBINATION"] if redundant else measured["reason_codes"],
            "work_completed": measured["work_completed"], "candidate_definition": candidate,
            "fitting_report": measured, "ablation_witness": witness,
            "claim_scope": "Empirical early development contribution under a frozen native learner and declared baseline.",
            "limitations": ["Actual score removal and refitting are measured; this does not establish causality.",
                            "A duplicated baseline feature can improve L2 geometry without adding information; that contribution claim is refused.",
                            "The structural check does not prove absence of all nonlinear or empirical redundancy.",
                            "Later walk-forward windows are not fitted or scored by this stage."], **AUTHORITY}


def evaluate_payload(payload):
    candidate = _candidate(payload["candidate"], payload["manifest"])
    measured = fitting.evaluate_fitting(payload, measurement_role="ablation")
    report = _compose(candidate, measured, payload["manifest"])
    try:
        canonical(report, max_bytes=MAX_REPORT_BYTES)
    except ValueError as error:
        raise fitting.FittingRefusal("REPORT_BOUND_EXCEEDED", str(error), work_completed=measured["work_completed"]) from error
    validate_report(report, payload["manifest"])
    return report


def validate_report(report, manifest):
    _require(isinstance(report, dict) and report.get("schema_version") == SCHEMA_VERSION, "ablation report schema differs")
    candidate = _candidate(report["candidate_definition"], manifest)
    fitting.validate_report(report["fitting_report"], manifest)
    expected = _compose(candidate, report["fitting_report"], manifest)
    _require(canonical(report, max_bytes=MAX_REPORT_BYTES) == canonical(expected, max_bytes=MAX_REPORT_BYTES),
             "retained ablation evidence or outcome differs")
    return deepcopy(report)
