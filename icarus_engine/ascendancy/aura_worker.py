"""Finite native signal/null experiment; no generated code or provider access.

Per-time Pearson and Spearman IC semantics are adapted from Microsoft Qlib,
commit 8a165037314818e6d6b93dc165841e5582063a74,
qlib/contrib/eva/alpha.py:calc_ic. The implementation below uses the standard
library, executes an explicitly allowlisted native mechanism, and adds declared
time checks and permutation controls. It does not import the Qlib runtime.

MIT License
Copyright (c) Microsoft Corporation.
Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:
The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.
THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""
from __future__ import annotations

from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import platform
import random
import re
import sys
import time
from typing import Any, Mapping

from .aura_temporal import validate_observation_rows
from .foundry import normalize_candidate

STAGE = "SMOKE_NULLS"
SCHEMA_VERSION = "icarus-aura-scientific-run-v1"
MAX_DATASET_BYTES = 2_097_152
MAX_WORKER_INPUT_BYTES = 4_194_304
MAX_REPORT_BYTES = 262_144
MAX_ROWS = 4096
MAX_PERMUTATIONS = 199
MEMORY_LIMIT_BYTES = 512 * 1024 * 1024
AUTHORITY = {"execution_authorized": False, "production_decision_authorized": False}
METHOD_PROVENANCE = {
    "repository": "microsoft/qlib",
    "commit": "8a165037314818e6d6b93dc165841e5582063a74",
    "path": "qlib/contrib/eva/alpha.py",
    "symbol": "calc_ic",
    "adaptation": "Per-time Pearson and average-tie Spearman correlations; standard-library implementation.",
    "license": "MIT",
}


def canonical(value: Any, *, max_bytes: int = MAX_WORKER_INPUT_BYTES) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if len(raw.encode("utf-8")) > max_bytes:
        raise ValueError("AURA JSON exceeds its byte bound")
    return raw


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def strict_json(raw: str) -> Any:
    def pairs(items):
        out = {}
        for key, value in items:
            if key in out:
                raise ValueError("duplicate JSON object key")
            out[key] = value
        return out
    def constant(_):
        raise ValueError("nonfinite JSON constant")
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)


def _integer(value: Any, name: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValueError(f"{name} must be an integer between {low} and {high}")
    return value


def _number(value: Any, name: str, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    try:
        out = float(value)
    except OverflowError as ex:
        raise ValueError(f"{name} must be finite") from ex
    if not math.isfinite(out) or not low <= out <= high:
        raise ValueError(f"{name} must be finite and between {low} and {high}")
    return out


def _identifier(value: Any, name: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", value):
        raise ValueError(f"{name} is not a supported identifier")
    return value


def _sha256(value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("dataset sha256 must be an exact lowercase SHA-256")
    return value


def normalize_request(value: Any) -> dict[str, Any]:
    required = {"schema_version", "dataset_id", "dataset_sha256", "seed", "permutations", "minimum_effect"}
    if not isinstance(value, Mapping) or not required <= set(value) or set(value) - required - {"embargo_seconds"}:
        raise ValueError("aura_smoke_nulls requires exactly the supported request fields")
    if value["schema_version"] != "icarus-aura-smoke-request-v1":
        raise ValueError("unsupported AURA smoke request schema")
    return {
        "schema_version": value["schema_version"],
        "dataset_id": _identifier(value["dataset_id"], "dataset_id"),
        "dataset_sha256": _sha256(value["dataset_sha256"]),
        "seed": _integer(value["seed"], "seed", 0, 2**32 - 1),
        "permutations": _integer(value["permutations"], "permutations", 19, MAX_PERMUTATIONS),
        "minimum_effect": _number(value["minimum_effect"], "minimum_effect", .05, 1.0),
        "embargo_seconds": _integer(value.get("embargo_seconds", 0), "embargo_seconds", 0, 31_536_000),
    }


def normalize_mechanism(value: Any) -> dict[str, Any]:
    fields = {"type", "operator", "inputs", "weights", "outputs"}
    if not isinstance(value, Mapping) or set(value) != fields:
        raise ValueError("candidate mechanism must contain exactly the allowlisted declarative fields")
    if value["type"] != "aura_cross_sectional_signal_v1" or value["operator"] != "weighted_sum":
        raise ValueError("candidate mechanism/operator is not allowlisted")
    inputs = value["inputs"]
    if not isinstance(inputs, list) or not 1 <= len(inputs) <= 8:
        raise ValueError("mechanism inputs must contain one to eight feature names")
    for name in inputs:
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", name):
            raise ValueError("unsupported mechanism feature name")
    if len(set(inputs)) != len(inputs) or value["outputs"] != ["score"]:
        raise ValueError("mechanism inputs must be unique and output must be score")
    weights = value["weights"]
    if not isinstance(weights, Mapping) or set(weights) != set(inputs):
        raise ValueError("mechanism weights must bind every declared input exactly")
    normalized = {name: _number(weights[name], f"weight {name}", -1_000_000, 1_000_000) for name in sorted(inputs)}
    if not any(normalized.values()):
        raise ValueError("mechanism must contain a nonzero coefficient")
    return {"type": value["type"], "operator": "weighted_sum", "inputs": sorted(inputs),
            "weights": normalized, "outputs": ["score"]}


def normalize_registration(value: Any) -> dict[str, Any]:
    fields = {"relative_path", "sha256", "partition", "data_kind", "evaluation_as_of"}
    if not isinstance(value, Mapping) or set(value) != fields:
        raise ValueError("dataset allowlist entry requires exact registration fields")
    path = value["relative_path"]
    if (not isinstance(path, str) or not path or len(path) > 240 or "\\" in path
            or ":" in path or PurePosixPath(path).is_absolute()
            or any(part in {"", ".", ".."} for part in path.split("/"))):
        raise ValueError("dataset path must be relative and contained in data_root")
    if value["partition"] != "development":
        raise ValueError("only an operator-enrolled development partition is permitted")
    if value["data_kind"] not in {"synthetic_fixture", "historical_observations"}:
        raise ValueError("unsupported dataset data_kind")
    return {"relative_path": path, "sha256": _sha256(value["sha256"]),
            "partition": "development", "data_kind": value["data_kind"],
            "evaluation_as_of": _integer(value["evaluation_as_of"], "evaluation_as_of", 0, 253_402_300_799)}


def normalize_allowlist(value: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(value, Mapping) or not 1 <= len(value) <= 128:
        raise ValueError("an independent operator dataset allowlist with 1-128 entries is required")
    return {_identifier(key, "dataset_id"): normalize_registration(entry) for key, entry in value.items()}


def implementation_hash() -> str:
    root = Path(__file__).parent
    result = hashlib.sha256()
    for name in ("aura_worker.py", "aura_worker_adapter.py", "aura_temporal.py", "foundry.py", "evaluator.py"):
        result.update(name.encode("utf-8"))
        result.update((root / name).read_bytes())
    return result.hexdigest()


def run_manifest(candidate: Mapping[str, Any], request: Any, registration: Any,
                 *, code_hash: str, max_rows: int, worker_timeout: float) -> dict[str, Any]:
    manifest = {
        "schema_version": "icarus-aura-run-manifest-v1", "stage": STAGE,
        "candidate_id": candidate["candidate_id"],
        "evaluation_contract_hash": candidate["evaluation_contract"]["contract_hash"],
        "source_repo": candidate["source_repo"], "source_commit": candidate["source_commit"],
        "mechanism_sha256": digest(candidate["mechanism"]),
        "request": request, "parameters_sha256": digest(request),
        "dataset_registration": registration, "registration_sha256": digest(registration),
        "implementation_sha256": code_hash, "max_rows": max_rows, "worker_timeout": worker_timeout,
    }
    manifest["run_id"] = digest(manifest)
    return manifest


def report_base(manifest: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION, "run_id": manifest.get("run_id"),
        "candidate_id": manifest.get("candidate_id"),
        "evaluation_contract_hash": manifest.get("evaluation_contract_hash"), "stage": STAGE,
        "implementation_sha256": manifest.get("implementation_sha256"),
        "mechanism_sha256": manifest.get("mechanism_sha256"),
        "parameters_sha256": manifest.get("parameters_sha256"),
        "registration_sha256": manifest.get("registration_sha256"),
        "dataset_sha256": (manifest.get("dataset_registration") or {}).get("sha256"),
        "state": "failed", "assessment_state": "invalid", "evaluation_kind": "none",
        "outcome": "INCONCLUSIVE", "verdict": "invalid_result", "metrics": {}, "diagnostics": {},
        "method_provenance": METHOD_PROVENANCE,
        "limitations": [
            "A cheap development-data association screen, not market performance or qualification.",
            "Declared timestamps and input hashes do not authenticate upstream sources or feature construction.",
            "The permutation null assumes joint invariance under independent within-time label permutations; neither asset nor temporal independence is established.",
            "No correction for adaptive candidate search or repeated hypotheses is performed here.",
            "No training, execution simulation, protected holdout or live order route is exercised.",
        ],
        **AUTHORITY,
    }


def _average_ranks(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda index: values[index])
    ranks = [0.0] * len(values)
    start = 0
    while start < len(order):
        end = start + 1
        while end < len(order) and values[order[end]] == values[order[start]]:
            end += 1
        rank = (start + 1 + end) / 2.0
        for index in order[start:end]:
            ranks[index] = rank
        start = end
    return ranks


def _pearson(left: list[float], right: list[float]) -> float | None:
    if len(left) != len(right) or len(left) < 2:
        raise ValueError("correlation requires at least two paired values")
    left_mean, right_mean = math.fsum(left) / len(left), math.fsum(right) / len(right)
    x = [value - left_mean for value in left]
    y = [value - right_mean for value in right]
    # Separate scaling avoids overflow in covariance/variance on finite inputs.
    sx, sy = max(map(abs, x)), max(map(abs, y))
    if not sx or not sy:
        return None
    x, y = [value / sx for value in x], [value / sy for value in y]
    result = math.fsum(a * b for a, b in zip(x, y)) / math.sqrt(
        math.fsum(a * a for a in x) * math.fsum(b * b for b in y))
    if not math.isfinite(result):
        raise ValueError("nonfinite computed correlation")
    return max(-1.0, min(1.0, result))


def evaluate_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Execute the bound declarative mechanism and one finite statistical screen."""
    candidate = normalize_candidate(payload["candidate"])
    if candidate["candidate_id"] != payload["candidate"].get("candidate_id"):
        raise ValueError("candidate identity mismatch")
    manifest = payload["manifest"]
    request = normalize_request(candidate["metadata"].get("aura_smoke_nulls"))
    mechanism = normalize_mechanism(candidate["mechanism"])
    registration = normalize_registration(manifest["dataset_registration"])
    expected = run_manifest(candidate, candidate["metadata"].get("aura_smoke_nulls"), registration,
                            code_hash=implementation_hash(), max_rows=manifest["max_rows"],
                            worker_timeout=manifest["worker_timeout"])
    if manifest != expected:
        raise ValueError("worker manifest or implementation identity mismatch")
    _integer(manifest["max_rows"], "max_rows", 16, MAX_ROWS)
    if request["dataset_sha256"] != registration["sha256"]:
        raise ValueError("request dataset is not the operator-registered artifact")
    raw = payload["dataset_json"]
    if not isinstance(raw, str) or len(raw.encode("utf-8")) > MAX_DATASET_BYTES:
        raise ValueError("dataset exceeds byte bound")
    if hashlib.sha256(raw.encode("utf-8")).hexdigest() != registration["sha256"]:
        raise ValueError("worker dataset hash mismatch")
    dataset = strict_json(raw)
    fields = {"schema_version", "dataset_id", "data_kind", "partition", "evaluation_as_of", "rows"}
    if not isinstance(dataset, dict) or set(dataset) != fields:
        raise ValueError("dataset must contain exactly the supported fields")
    if dataset["schema_version"] != "icarus-aura-signal-dataset-v1" or dataset["dataset_id"] != request["dataset_id"]:
        raise ValueError("dataset schema or identity mismatch")
    for name in ("data_kind", "partition", "evaluation_as_of"):
        if dataset[name] != registration[name] or isinstance(dataset[name], bool):
            raise ValueError(f"dataset {name} differs from operator registration")
    evaluation_clock = _integer(payload["evaluation_clock"], "evaluation_clock", 0, 253_402_300_799)
    if dataset["evaluation_as_of"] > min(evaluation_clock, int(time.time())):
        raise ValueError("dataset evaluation cutoff is in the future")
    rows = dataset["rows"]
    if not isinstance(rows, list) or not 16 <= len(rows) <= manifest["max_rows"]:
        raise ValueError("dataset row count is outside worker bounds")
    witness = validate_observation_rows(rows, evaluation_as_of=dataset["evaluation_as_of"],
                                        embargo_seconds=request["embargo_seconds"])
    groups = defaultdict(list)
    scores = []
    for row in sorted(rows, key=lambda item: (item["decision_at"], item["instrument"], item["sample_id"])):
        if not set(mechanism["inputs"]) <= set(row["features"]):
            raise ValueError("dataset is missing a declared mechanism input")
        score = math.fsum(mechanism["weights"][name] * row["features"][name] for name in mechanism["inputs"])
        if not math.isfinite(score):
            raise ValueError("nonfinite mechanism output")
        scores.append([row["sample_id"], score])
        groups[row["decision_at"]].append((score, float(row["label"])))
    if len(groups) < 4 or any(len(values) < 4 for values in groups.values()):
        raise ValueError("null screen requires at least four decision groups with four instruments each")
    per_time, rank_groups = [], []
    for decision_at, values in sorted(groups.items()):
        predictions, labels = map(list, zip(*values))
        pred_ranks, label_ranks = _average_ranks(predictions), _average_ranks(labels)
        ic, rank_ic = _pearson(predictions, labels), _pearson(pred_ranks, label_ranks)
        per_time.append({"decision_at": decision_at, "row_count": len(values), "ic": ic, "rank_ic": rank_ic})
        rank_groups.append((pred_ranks, label_ranks))
    report = report_base(manifest)
    metrics = {
        "mechanism_executed": True, "scientific_performance_evaluated": True,
        "market_performance_evaluated": False, "data_kind": dataset["data_kind"],
        "partition": "development", "row_count": len(rows), "decision_group_count": len(groups),
        "computed_scores_sha256": digest(scores), "timing_witness": witness,
        "mean_ic": None, "mean_rank_ic": None, "permutation_p_value": None,
        "null_mean_rank_ic": None, "null_rank_ic_95_percentile": None,
        "permutations": 0, "requested_permutations": request["permutations"],
        "minimum_effect": request["minimum_effect"], "significance_level": .05,
        "null_model_assumption": "Joint invariance under independent within-time label permutations; nonoverlapping labels do not establish asset or temporal independence.",
        "null_model_assumption_verified": False,
        "undefined_group_count": sum(item["rank_ic"] is None or item["ic"] is None for item in per_time),
    }
    report.update(state="completed", assessment_state="measured", evaluation_kind="statistical",
                  verdict="inconclusive", metrics=metrics, diagnostics={"per_time": per_time},
                  claim_scope=f"Development association/null screen for {request['dataset_id']}; {dataset['data_kind']} only.")
    if metrics["undefined_group_count"]:
        report["reason"] = "At least one group has an undefined correlation; no group was silently discarded."
        return report
    metrics["mean_ic"] = math.fsum(item["ic"] for item in per_time) / len(per_time)
    observed = math.fsum(item["rank_ic"] for item in per_time) / len(per_time)
    rng = random.Random(request["seed"])
    null_scores = []
    for _ in range(request["permutations"]):
        control = []
        for pred_ranks, label_ranks in rank_groups:
            shuffled = list(label_ranks)
            rng.shuffle(shuffled)
            control.append(_pearson(pred_ranks, shuffled))
        null_scores.append(math.fsum(control) / len(control))
    exceedances = sum(value >= observed - 1e-12 for value in null_scores)
    p_value = (exceedances + 1) / (len(null_scores) + 1)
    metrics.update(mean_rank_ic=observed, permutation_p_value=p_value,
                   null_mean_rank_ic=math.fsum(null_scores) / len(null_scores),
                   null_rank_ic_95_percentile=sorted(null_scores)[math.ceil(.95 * len(null_scores)) - 1],
                   permutations=len(null_scores))
    passed = observed >= request["minimum_effect"] and p_value <= .05
    report.update(outcome="PASS" if passed else "FAIL",
                  verdict="supports_scoped_claim" if passed else "negative_result")
    report["diagnostics"]["null_mean_rank_ics"] = null_scores
    return report


def _resource_reason(error: Exception) -> str:
    return (type(error).__name__ + ": " + str(error))[:240]


def _memory_controls() -> tuple[int | None, Any, str | None]:
    try:
        import resource
    except ImportError as ex:
        return None, None, _resource_reason(ex)
    enforced_limit, unavailable_reason = None, None
    try:
        soft, hard = resource.getrlimit(resource.RLIMIT_AS)
        limit = min([MEMORY_LIMIT_BYTES] + [value for value in (soft, hard) if value > 0])
        resource.setrlimit(resource.RLIMIT_AS, (limit, hard))
        enforced_limit = limit
    except (AttributeError, OSError, ValueError) as ex:
        unavailable_reason = _resource_reason(ex)
    return enforced_limit, resource, unavailable_reason


def _peak_rss(resource) -> tuple[int | None, str | None]:
    if resource is None:
        return None, "resource module unavailable"
    try:
        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return int(value if sys.platform == "darwin" else value * 1024), None
    except (AttributeError, OSError, ValueError) as ex:
        return None, _resource_reason(ex)


def main() -> None:
    cpu_start = time.process_time()
    enforced_limit, resource, memory_reason = _memory_controls()
    payload, raw = {}, b""
    try:
        raw = sys.stdin.buffer.read(MAX_WORKER_INPUT_BYTES + 1)
        if len(raw) > MAX_WORKER_INPUT_BYTES:
            raise ValueError("worker input exceeds byte bound")
        payload = strict_json(raw.decode("utf-8"))
        report = evaluate_payload(payload)
    except (ValueError, TypeError, KeyError, OverflowError, ArithmeticError, UnicodeError) as ex:
        manifest = payload.get("manifest", {}) if isinstance(payload, Mapping) else {}
        report = report_base(manifest)
        report["error"] = {"type": type(ex).__name__, "message": str(ex)[:600]}
    peak, rss_reason = _peak_rss(resource)
    report["worker_resources"] = {
        "cpu_seconds": max(0.0, time.process_time() - cpu_start), "peak_rss_bytes": peak,
        "peak_rss_measurement": "process_high_water_mark" if peak is not None else "unavailable",
        "memory_limit_enforced": enforced_limit is not None, "memory_limit_bytes": enforced_limit,
        "memory_limit_unavailable_reason": memory_reason, "peak_rss_unavailable_reason": rss_reason,
        "payload_bytes": len(raw),
    }
    report["runtime"] = {"python": platform.python_version(), "platform": sys.platform}
    print(canonical(report, max_bytes=MAX_REPORT_BYTES))


if __name__ == "__main__":
    main()
