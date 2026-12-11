"""Independently accept one pinned, synthetic Qlib execution artifact.

This consumer never imports Qlib, fits a model, accesses market data, or grants
execution authority. It checks the source-bound artifact and recomputes the
small synthetic identity used solely to qualify the native API boundary.
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Any


QLIB_REVISION = "da920b7f954f48ab1bb64117c976710de198373e"
PRODUCER_REPOSITORY = "reppiks490/Icarus"
ROWS = 24
TRAIN_ROWS = 16
TOLERANCE = 1e-5
RAW_COLUMNS = ["timestamp", "contract_id", "open", "high", "low", "close", "volume"]
PREDICTION_COLUMNS = ["timestamp", "contract_id", "feature", "label", "prediction"]
CONSUMER_SOURCE_PATHS = (
    "tools/verify_external_qlib_native_acceptance.py",
    "icarus_engine/external_qlib_evidence.py",
    "icarus_engine/external_research_verify.py",
    "icarus_engine/external_qlib_verify.py",
    "icarus_engine/ascendancy/capabilities.py",
)


class AcceptanceRejected(ValueError):
    """The artifact does not prove the bounded native interoperability claim."""


def _require(condition: bool, reason: str) -> None:
    if not condition:
        raise AcceptanceRejected(reason)


def _unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        _require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise AcceptanceRejected("nonfinite JSON number")


def _json(path: Path) -> dict[str, Any]:
    result = json.loads(
        path.read_text(encoding="utf-8"),
        object_pairs_hook=_unique_pairs,
        parse_constant=_reject_constant,
    )
    _require(isinstance(result, dict), "expected a JSON object")
    return result


def _number(value: Any, label: str) -> float:
    _require(not isinstance(value, bool), f"boolean is not a number: {label}")
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise AcceptanceRejected(f"invalid number: {label}") from exc
    _require(math.isfinite(result), f"nonfinite number: {label}")
    return result


def _equal_number(value: Any, expected: float, label: str) -> None:
    _require(
        math.isclose(_number(value, label), expected, rel_tol=0.0, abs_tol=TOLERANCE),
        f"synthetic value mismatch: {label}",
    )


def _csv(path: Path, columns: list[str]) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle, strict=True)
        _require(reader.fieldnames == columns, "unexpected CSV columns")
        rows = list(reader)
    _require(
        all(None not in row and all(value is not None for value in row.values()) for row in rows),
        "malformed CSV row",
    )
    return rows


def _consumer_identity() -> dict[str, Any]:
    """Identify the code performing acceptance, including uncommitted local work."""
    root = Path(__file__).resolve().parents[1]
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=root, text=True, encoding="utf-8",
    ).strip()
    _require(re.fullmatch(r"[0-9a-f]{40}", revision) is not None, "consumer revision is unavailable")
    dirty = subprocess.check_output(
        ["git", "status", "--porcelain", "--untracked-files=no"],
        cwd=root, text=True, encoding="utf-8",
    ).strip()
    digests = {}
    source_bound = True
    for name in CONSUMER_SOURCE_PATHS:
        current = (root / name).read_bytes()
        committed = subprocess.run(
            ["git", "show", f"{revision}:{name}"], cwd=root,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
        )
        digests[name] = hashlib.sha256(current).hexdigest()
        source_bound = source_bound and committed.returncode == 0 and committed.stdout == current
    return {
        "consumer_source_revision": revision,
        "consumer_tracked_tree_clean": not dirty,
        "consumer_source_bound_to_revision": source_bound,
        "consumer_source_sha256": digests,
    }


def verify_synthetic_results(root: Path) -> dict[str, Any]:
    """Recompute the entire deterministic fixture without using the producer.

    The target is a same-bar algebraic identity. Passing this check establishes
    no forecasting ability, market-data authenticity, or trading performance.
    """
    root = Path(root)
    raw = _csv(root / "raw" / "synthetic-bars.csv", RAW_COLUMNS)
    predictions = _csv(root / "predictions.csv", PREDICTION_COLUMNS)
    model = _json(root / "model.json")
    plan = _json(root / "experiment_plan.json")
    readback = _json(root / "readback.json")
    _require(len(raw) == ROWS, "synthetic input must contain exactly 24 rows")
    _require(len(predictions) == ROWS - TRAIN_ROWS, "held-out predictions are missing or extra")

    start = datetime(2026, 1, 5, 14, 30, tzinfo=timezone.utc)
    timestamps = [
        (start + timedelta(minutes=5 * i)).isoformat().replace("+00:00", "Z")
        for i in range(ROWS)
    ]
    _require([row["timestamp"] for row in raw] == timestamps, "synthetic calendar mismatch")
    _require(all(row["contract_id"] == "NQH2026" for row in raw), "raw contract mismatch")

    _require(plan.get("schema_version") == "icarus-qlib-synthetic-plan-v1", "unknown experiment plan")
    _require(plan.get("fixture_id") == "icarus-qlib-synthetic-bars-v1", "unknown synthetic fixture")
    _require(plan.get("claim_scope") == "synthetic_api_interoperability", "experiment claim was widened")
    _require(plan.get("feature") == "same_bar_close_minus_open", "experiment feature mismatch")
    _require(plan.get("label") == "same_bar_high_minus_low", "experiment label mismatch")
    _require(plan.get("feature_expression") == "$close-$open", "native feature expression mismatch")
    _require(plan.get("label_expression") == "$high-$low", "native label expression mismatch")
    _require(plan.get("no_hyperparameter_search") is True, "unbounded search was not excluded")
    _require(plan.get("test_used_for_fit") is False, "held-out rows may have entered fit")
    _require(plan.get("forecasting_validated") is False, "plan improperly claims forecasting validation")
    _require(plan.get("rows") == ROWS and plan.get("train_rows") == TRAIN_ROWS
             and plan.get("test_rows") == ROWS - TRAIN_ROWS, "experiment split sizes mismatch")
    _require(plan.get("frequency") == "5min" and plan.get("contract_id") == "NQH2026",
             "experiment cadence or contract mismatch")
    _require(plan.get("train_timestamps") == timestamps[:TRAIN_ROWS]
             and plan.get("test_timestamps") == timestamps[TRAIN_ROWS:], "predeclared split chronology mismatch")
    relation = plan.get("expected_relation")
    _require(isinstance(relation, dict) and set(relation) == {"slope", "intercept"}, "expected identity mismatch")
    _equal_number(relation["slope"], 1.0, "planned identity slope")
    _equal_number(relation["intercept"], 2.0, "planned identity intercept")

    _require(model.get("schema_version") == "icarus-qlib-native-model-v1", "unknown model description")
    _require(model.get("model_class") == "qlib.contrib.model.linear.LinearModel", "wrong native model")
    _require(model.get("parameters") == {
        "estimator": "ols", "alpha": 0.0, "fit_intercept": True, "include_valid": False,
    }, "native model parameters mismatch")
    parameters = model["parameters"]
    _equal_number(parameters["alpha"], 0.0, "native model alpha")
    _require(parameters["fit_intercept"] is True and parameters["include_valid"] is False,
             "native model parameters have invalid boolean types")
    _require(model.get("train_timestamps") == timestamps[:TRAIN_ROWS], "training chronology mismatch")
    _require(model.get("test_timestamps") == timestamps[TRAIN_ROWS:], "test chronology mismatch")
    _require(model.get("feature_expressions") == ["$close-$open"], "model feature expression mismatch")
    _require(model.get("label_expression") == "$high-$low", "model label expression mismatch")
    coefficients = model.get("coefficients")
    _require(isinstance(coefficients, list) and len(coefficients) == 1, "unexpected coefficient count")
    _equal_number(coefficients[0], 1.0, "model coefficient")
    _equal_number(model.get("intercept"), 2.0, "model intercept")

    _require(readback.get("schema_version") == "icarus-qlib-native-readback-v1", "unknown readback")
    _require(readback.get("calendar") == timestamps, "Qlib calendar readback mismatch")
    _require(readback.get("instruments") == ["NQH2026"], "Qlib instrument readback mismatch")
    observations = readback.get("observations")
    _require(isinstance(observations, list) and len(observations) == ROWS, "Qlib readback row count mismatch")
    max_error = 0.0
    previous_close: float | None = None
    for index, (row, observation) in enumerate(zip(raw, observations)):
        _require(isinstance(observation, dict), "invalid readback observation")
        _require(observation.get("timestamp") == timestamps[index], "readback timestamp mismatch")
        _require(observation.get("contract_id") == "NQH2026", "readback contract mismatch")
        numbers = {field: _number(row[field], field) for field in RAW_COLUMNS[2:]}
        _equal_number(numbers["open"], 100.0 + index * 0.25, "synthetic opening price")
        _equal_number(numbers["volume"], index * 11.0, "synthetic volume")
        _equal_number(numbers["high"], numbers["close"] + 1.0, "synthetic high")
        _equal_number(numbers["low"], numbers["open"] - 1.0, "synthetic low")
        for field, expected in numbers.items():
            _equal_number(observation.get(field), expected, f"readback {field}")
        _equal_number(observation.get("factor"), 1.0, "raw-price factor")
        if previous_close is None:
            _require(observation.get("lag_close") is None, "first lag must be unavailable")
        else:
            _equal_number(observation.get("lag_close"), previous_close, "native Ref($close,1)")
        previous_close = numbers["close"]
        feature = numbers["close"] - numbers["open"]
        label = numbers["high"] - numbers["low"]
        _equal_number(feature, 0.25 * (index % 7 + 1), "synthetic feature pattern")
        _equal_number(label, feature + 2.0, "same-bar algebraic identity")
        if index < TRAIN_ROWS:
            continue
        prediction = predictions[index - TRAIN_ROWS]
        _require(prediction["timestamp"] == timestamps[index], "prediction timestamp mismatch")
        _require(prediction["contract_id"] == "NQH2026", "prediction contract mismatch")
        _equal_number(prediction["feature"], feature, "prediction feature")
        _equal_number(prediction["label"], label, "prediction label")
        predicted = _number(prediction["prediction"], "native prediction")
        _equal_number(predicted, label, "native prediction")
        max_error = max(max_error, abs(predicted - label))
    return {
        "rows_independently_rechecked": ROWS,
        "held_out_predictions_rechecked": ROWS - TRAIN_ROWS,
        "chronological_split_rechecked": True,
        "native_feature_and_lag_rechecked": True,
        "synthetic_identity_max_absolute_error": max_error,
        "synthetic_identity_absolute_tolerance": TOLERANCE,
        "forecasting_validated": False,
        "market_validated": False,
    }


def accept_native_artifact(
    root: Path,
    *,
    expected_receipt_sha256: str,
    expected_producer_revision: str,
    expected_qlib_revision: str = QLIB_REVISION,
    project_native: bool = False,
) -> dict[str, Any]:
    """Require independent bindings, full parity, numerical checks, and projection."""
    from icarus_engine.external_qlib_evidence import read_qlib_execution_evidence
    from icarus_engine.external_qlib_verify import verify_qlib_binary
    from icarus_engine.external_research_verify import verify_candidate

    root = Path(root)
    consumer_identity = _consumer_identity()
    evidence = read_qlib_execution_evidence(
        root,
        expected_receipt_sha256=expected_receipt_sha256,
        expected_producer_revision=expected_producer_revision,
        expected_qlib_revision=expected_qlib_revision,
    )
    _require(evidence.get("status") == "PASS", "native consumer did not accept the execution")
    _require(evidence.get("native_runtime_executed") is True, "no accepted native execution")
    _require(evidence.get("dataset_kind") == "synthetic", "artifact is outside synthetic acceptance scope")
    _require(evidence.get("freshness") == "FRESH", "acceptance requires a fresh native receipt")
    candidate = verify_candidate(
        root / "staged", expected_producer_repository=PRODUCER_REPOSITORY,
        expected_producer_revision=expected_producer_revision,
    )
    structural = verify_qlib_binary(
        root / "prepared", root / "native", expected_contract_id="NQH2026",
        expected_producer_repository=PRODUCER_REPOSITORY,
        expected_producer_revision=expected_producer_revision,
        expected_handoff_id=str(candidate["handoff_id"]),
    )
    _require(structural.get("structural_binary_parity") is True, "independent native binary parity failed")
    numerical = verify_synthetic_results(root)
    projection_verified = False
    if project_native:
        projection_verified = _verify_native_projection(
            root, expected_receipt_sha256, expected_producer_revision, expected_qlib_revision,
        )
    _require(_consumer_identity() == consumer_identity, "consumer source changed during acceptance")
    return {
        "schema_version": "icarus-qlib-native-independent-acceptance-v1",
        "status": "PASS",
        "producer_repository": PRODUCER_REPOSITORY,
        "producer_revision": expected_producer_revision,
        "qlib_revision": expected_qlib_revision,
        "native_receipt_sha256": expected_receipt_sha256,
        **consumer_identity,
        "dataset_kind": "synthetic",
        "claim_scope": "synthetic_api_interoperability",
        "independent_artifact_binding_verified": True,
        "independent_staging_verified": True,
        "independent_binary_parity_verified": True,
        "native_capability_projection_verified": projection_verified,
        **numerical,
        "model_approved": False,
        "execution_authorized": False,
        "authority_granted": "NONE",
    }


def _verify_native_projection(root: Path, digest: str, revision: str, qlib_revision: str) -> bool:
    """Exercise the same native snapshot function used by the capabilities route."""
    import os
    from icarus_engine.ascendancy.capabilities import capability_snapshot

    settings = {
        "ICARUS_QLIB_NATIVE_EVIDENCE_ROOT": str(root.resolve()),
        "ICARUS_QLIB_NATIVE_RECEIPT_SHA256": digest,
        "ICARUS_QLIB_NATIVE_PRODUCER_REVISION": revision,
        "ICARUS_QLIB_NATIVE_UPSTREAM_REVISION": qlib_revision,
    }
    previous = {key: os.environ.get(key) for key in settings}
    try:
        os.environ.update(settings)
        snapshot = capability_snapshot()
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
    external = snapshot.get("external_research", {})
    qlib = external.get("qlib", {}) if isinstance(external, dict) else {}
    _require(qlib.get("status") == "PASS", "native capabilities did not expose accepted Qlib evidence")
    _require(qlib.get("native_runtime_executed") is True, "native projection dropped runtime evidence")
    _require(qlib.get("receipt_sha256") == digest and qlib.get("producer_revision") == revision
             and qlib.get("qlib_revision") == qlib_revision, "native projection source binding mismatch")
    _require(qlib.get("execution_authorized") is False, "native projection elevated execution authority")
    _require(snapshot.get("execution_authorized") is False, "capability snapshot elevated authority")
    return True


def verify_native_refusal_cases(
    root: Path, *, expected_receipt_sha256: str, expected_producer_revision: str,
    expected_qlib_revision: str = QLIB_REVISION,
) -> dict[str, Any]:
    """Challenge accepted real output in disposable copies, leaving it untouched.

    Receipt-semantic challenges deliberately receive the test fixture's new
    digest. This distinguishes semantic refusal from merely catching bad hashes.
    The original run's acceptance still uses the original producer-job digest.
    """
    rejected = []
    cases = ("wrong_receipt_digest", "wrong_producer_revision", "empty_checks",
             "boolean_execution_claim", "future_receipt", "extra_file", "corrupt_native_readback")
    with tempfile.TemporaryDirectory(prefix="icarus-qlib-refusals-") as temporary:
        for name in cases:
            candidate = Path(temporary) / name
            shutil.copytree(root, candidate)
            digest = expected_receipt_sha256
            revision = expected_producer_revision
            receipt_path = candidate / "native_receipt.json"
            receipt = _json(receipt_path)
            if name == "wrong_receipt_digest":
                digest = "0" * 64 if digest != "0" * 64 else "1" * 64
            elif name == "wrong_producer_revision":
                revision = "0" * 40 if revision != "0" * 40 else "1" * 40
            elif name == "empty_checks":
                receipt["checks"] = {}
            elif name == "boolean_execution_claim":
                receipt["model_trained"] = 1
            elif name == "future_receipt":
                receipt["created_at_utc"] = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat().replace("+00:00", "Z")
            elif name == "extra_file":
                (candidate / "unlisted-evidence.json").write_text("{}\n", encoding="utf-8")
            elif name == "corrupt_native_readback":
                with (candidate / "readback.json").open("a", encoding="utf-8") as output:
                    output.write(" ")
            if name in {"empty_checks", "boolean_execution_claim", "future_receipt"}:
                receipt_path.write_text(json.dumps(receipt, sort_keys=True), encoding="utf-8")
                digest = hashlib.sha256(receipt_path.read_bytes()).hexdigest()
            try:
                accept_native_artifact(
                    candidate, expected_receipt_sha256=digest,
                    expected_producer_revision=revision,
                    expected_qlib_revision=expected_qlib_revision,
                )
            except (ValueError, OSError, KeyError, TypeError, csv.Error):
                rejected.append(name)
            else:
                raise AcceptanceRejected(f"native artifact challenge was falsely accepted: {name}")
    return {"negative_cases_rejected": rejected, "negative_case_count": len(rejected)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--receipt-sha256", required=True)
    parser.add_argument("--producer-revision", required=True)
    parser.add_argument("--qlib-revision", default=QLIB_REVISION)
    parser.add_argument("--project-native", action="store_true")
    parser.add_argument("--adversarial-checks", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    try:
        result = accept_native_artifact(
            args.root, expected_receipt_sha256=args.receipt_sha256,
            expected_producer_revision=args.producer_revision,
            expected_qlib_revision=args.qlib_revision, project_native=args.project_native,
        )
        if args.adversarial_checks:
            result["adversarial_checks"] = verify_native_refusal_cases(
                args.root, expected_receipt_sha256=args.receipt_sha256,
                expected_producer_revision=args.producer_revision,
                expected_qlib_revision=args.qlib_revision,
            )
        serialized = json.dumps(result, sort_keys=True, indent=2) + "\n"
        if args.out:
            with args.out.open("x", encoding="utf-8") as output:
                output.write(serialized)
    except (ValueError, OSError, KeyError, TypeError, csv.Error, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
    print(serialized, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
