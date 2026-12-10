"""Versioned source bindings shared by native AURA readers and consumers.

An independently installed enrollment is the trust root. A binding verifies
consistent declarations and exact artifacts; it never authenticates a provider.
Only the deliberately invented Engine fixture protocol supports v2 enrollment.
"""
from __future__ import annotations

import calendar
from datetime import datetime
from fractions import Fraction
import hashlib
import json
import math
from pathlib import PurePosixPath
import re
from typing import Any, Mapping

ENROLLMENT_SCHEMA = "icarus-aura-dataset-enrollment-v2"
BINDING_SCHEMA = "icarus-aura-source-binding-v1"
PROVENANCE_SCHEMA = "icarus-aura-source-provenance-v1"
FIXTURE_PROFILE = "engine-retained-snapshot-fixture-v1"
FIXTURE_AUTHORITY = "fixture:invented-engine-snapshot-v1"
MAX_PROVENANCE_BYTES = 65_536
CLOCK_NAMES = ("observed_at", "available_at", "local_received_at", "decision_at",
               "label_end_at", "label_available_at", "label_received_at")
MAX_TIMESTAMP = 253_402_300_799


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def strict_json(raw: str) -> Any:
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate JSON object key")
            result[key] = value
        return result
    def constant(_):
        raise ValueError("nonfinite JSON constant")
    try:
        return json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)
    except RecursionError as ex:
        # A byte-bounded JSON document can still exhaust the parser's depth.
        # Keep malformed input on the ordinary durable admission-error path.
        raise ValueError("JSON nesting exceeds parser limit") from ex


def exact_fields(value: Any, fields: set[str], name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping) or set(value) != fields:
        raise ValueError(f"{name} requires exactly the supported fields")
    return value


def integer(value: Any, name: str, low: int, high: int) -> int:
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} must be an integer between {low} and {high}")
    return value


def sha256(value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("dataset sha256 must be an exact lowercase SHA-256")
    return value


def relative_path(value: Any) -> str:
    if (not isinstance(value, str) or not value or len(value) > 240 or "\\" in value
            or ":" in value or "\0" in value or PurePosixPath(value).is_absolute()
            or any(part in {"", ".", ".."} for part in value.split("/"))):
        raise ValueError("dataset path must be relative and contained in data_root")
    return value


def utc_fraction(value: Any) -> Fraction:
    """Preserve source digits exactly; never truncate a conservative upper bound."""
    if not isinstance(value, str):
        raise ValueError("invalid UTC timestamp")
    match = re.fullmatch(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d{1,9}))?(?:Z|\+00:00)", value)
    if match is None:
        raise ValueError("invalid UTC timestamp")
    try:
        whole = datetime.strptime(match[1], "%Y-%m-%dT%H:%M:%S")
    except ValueError as ex:
        raise ValueError("invalid UTC timestamp") from ex
    fraction = match[2] or "0"
    result = Fraction(calendar.timegm(whole.timetuple())) + Fraction(int(fraction), 10 ** len(fraction))
    if not 0 <= result <= MAX_TIMESTAMP:
        raise ValueError("UTC timestamp outside supported range")
    return result


def ceil_utc(value: Any) -> int:
    return math.ceil(utc_fraction(value))


def normalize_registration(value: Any) -> dict[str, Any]:
    fields = {"relative_path", "sha256", "partition", "data_kind", "evaluation_as_of"}
    v2 = isinstance(value, Mapping) and "schema_version" in value
    exact_fields(value, fields | ({"schema_version", "provenance", "admission"} if v2 else set()),
                 "dataset allowlist entry registration")
    if value["partition"] != "development":
        raise ValueError("only an operator-enrolled development partition is permitted")
    if value["data_kind"] not in {"synthetic_fixture", "historical_observations"}:
        raise ValueError("unsupported dataset data_kind")
    result = {"relative_path": relative_path(value["relative_path"]), "sha256": sha256(value["sha256"]),
              "partition": "development", "data_kind": value["data_kind"],
              "evaluation_as_of": integer(value["evaluation_as_of"], "evaluation_as_of", 0, MAX_TIMESTAMP)}
    if not v2:
        return result
    if value["schema_version"] != ENROLLMENT_SCHEMA:
        raise ValueError("unsupported dataset enrollment schema")
    if value["data_kind"] != "synthetic_fixture":
        raise ValueError("v2 historical source enrollment remains unsupported")
    provenance = exact_fields(value["provenance"], {"relative_path", "sha256"}, "provenance reference")
    reference = {"relative_path": relative_path(provenance["relative_path"]),
                 "sha256": sha256(provenance["sha256"])}
    if reference["relative_path"] == result["relative_path"]:
        raise ValueError("dataset and provenance require distinct paths")
    admission = exact_fields(value["admission"], {
        "schema_version", "profile", "plan_sha256", "source_set_sha256", "transform_sha256",
        "clock_contract_sha256", "authority_reference"}, "source admission")
    if (admission["schema_version"] != BINDING_SCHEMA or admission["profile"] != FIXTURE_PROFILE
            or admission["authority_reference"] != FIXTURE_AUTHORITY):
        raise ValueError("unsupported source admission authority or profile")
    admission = dict(admission)
    for name in ("plan_sha256", "source_set_sha256", "transform_sha256", "clock_contract_sha256"):
        sha256(admission[name])
    return {**result, "schema_version": ENROLLMENT_SCHEMA, "provenance": reference, "admission": admission}


def _validate_provenance(registration, provenance_json):
    registration = normalize_registration(registration)
    if "schema_version" not in registration:
        if provenance_json is not None:
            raise ValueError("legacy enrollment cannot claim a source binding")
        return registration, None
    if not isinstance(provenance_json, str):
        raise ValueError("v2 enrollment requires consumed provenance")
    raw = provenance_json.encode("utf-8")
    if len(raw) > MAX_PROVENANCE_BYTES:
        raise ValueError("provenance exceeds byte bound")
    if hashlib.sha256(raw).hexdigest() != registration["provenance"]["sha256"]:
        raise ValueError("provenance bytes differ from operator registration")
    provenance = strict_json(provenance_json)
    exact_fields(provenance, {"schema_version", "dataset", "producer", "plan", "plan_original_file_sha256",
                             "source_inventory", "receipts", "transform", "clock_contract", "lineage", "scope"},
                 "source provenance")
    if provenance["schema_version"] != PROVENANCE_SCHEMA or provenance["plan_original_file_sha256"] is not None:
        raise ValueError("unsupported provenance schema or original-file claim")
    # Import locally to keep enrollment and the file reader independent of the
    # producer. This recognizes only the explicitly frozen synthetic protocol.
    from .aura_source_adapter import (ADAPTER_VERSION, MODULE_NAMES, _recognized_fixture,
                                      fixture_receipts, fixture_transform, fixture_clock_contract)
    bundle = _recognized_fixture(provenance["plan"])
    plan = bundle["plan"]
    admission = registration["admission"]
    expected = bundle["fixture_admission"]
    if admission != expected:
        raise ValueError("operator admission does not match recognized fixture source binding")
    if provenance["source_inventory"] != bundle["source_inventory"]:
        raise ValueError("provenance source inventory differs from reviewed fixture")
    if provenance["receipts"] != fixture_receipts(plan):
        raise ValueError("source receipt identity or chronology differs from frozen plan")
    if provenance["transform"] != fixture_transform(plan["interval_convention"]):
        raise ValueError("provenance transform differs from frozen transform")
    if provenance["clock_contract"] != fixture_clock_contract():
        raise ValueError("provenance receiver clock contract differs from frozen contract")
    for field, section in (("plan_sha256", "plan"), ("source_set_sha256", "source_inventory"),
                           ("transform_sha256", "transform"), ("clock_contract_sha256", "clock_contract")):
        if digest(provenance[section]) != admission[field]:
            raise ValueError("provenance semantic digest differs from independent admission")
    producer = exact_fields(provenance["producer"], {"adapter_version", "source_revision", "module_sha256", "runtime_policy"}, "producer")
    if producer["adapter_version"] != ADAPTER_VERSION or producer["runtime_policy"] != "python-binary64-53bit-v1":
        raise ValueError("unsupported source producer or numeric runtime")
    exact_fields(producer["module_sha256"], set(MODULE_NAMES), "producer module identities")
    for value in producer["module_sha256"].values():
        sha256(value)
    if producer["source_revision"] != {"kind": "content-addressed-module-set", "sha256": digest(producer["module_sha256"])}:
        raise ValueError("producer revision does not bind its exact modules")
    expected_scope = {"data_kind": "synthetic_fixture", "claim": "invented-source-transform-demonstration-only",
                              "source_authenticity_verified": False, "statistical_independence_verified": False,
                              "execution_authorized": False, "production_decision_authorized": False,
                              "unresolved_assumptions": ["The smoke permutation null remains an unverified modeling assumption."]}
    if canonical(provenance["scope"]) != canonical(expected_scope):
        raise ValueError("unsupported source scope or authority claim")
    return registration, provenance


def validate_bound_provenance(registration: Mapping[str, Any], provenance_json: str | None, *,
                              dataset_id: str, dataset: Mapping[str, Any],
                              timing_witness: Mapping[str, Any]) -> dict[str, Any] | None:
    """Bind every admitted row, clock and source identity before any mechanism runs."""
    registration, provenance = _validate_provenance(registration, provenance_json)
    if provenance is None:
        return None
    from .aura_temporal import validate_observation_rows
    from .aura_source_adapter import fixture_lineage
    plan = provenance["plan"]
    rows = dataset.get("rows")
    if not isinstance(rows, list):
        raise ValueError("source-bound dataset rows are required")
    witness = validate_observation_rows(rows, evaluation_as_of=registration["evaluation_as_of"],
                                        embargo_seconds=timing_witness.get("embargo_seconds", 0))
    if canonical(witness) != canonical(timing_witness):
        raise ValueError("source-bound temporal witness mismatch")
    bound = {"dataset_id": dataset_id, "sha256": registration["sha256"],
             "data_kind": registration["data_kind"], "partition": registration["partition"],
             "evaluation_as_of": registration["evaluation_as_of"], "row_count": len(rows),
             "rows_sha256": witness["rows_sha256"]}
    if provenance["dataset"] != bound:
        raise ValueError("provenance dataset or rows binding mismatch")
    for name in ("dataset_id", "data_kind", "partition", "evaluation_as_of"):
        if dataset.get(name) != bound[name] or isinstance(dataset.get(name), bool):
            raise ValueError("source-bound dataset metadata differs from enrollment")
    if dataset_id != plan["dataset_id"] or registration["evaluation_as_of"] != plan["evaluation_as_of"]:
        raise ValueError("source-bound dataset differs from frozen plan")
    lineage = fixture_lineage(plan)
    if provenance["lineage"] != lineage:
        raise ValueError("source lineage, grid or output clocks differ from frozen plan")
    expected_keys = {(item["sample_id"], symbol, group["decision_at"])
                     for group in plan["groups"] for symbol in plan["symbols"]
                     for item in lineage if item["sample_id"] == group["group_id"] + "-" + symbol}
    actual_keys = {(row["sample_id"], row["instrument"], row["decision_at"]) for row in rows}
    if len(rows) != len(lineage) or actual_keys != expected_keys:
        raise ValueError("source-bound universe or ordered group grid mismatch")
    by_sample = {item["sample_id"]: item for item in lineage}
    if rows != sorted(rows, key=lambda row: (row["decision_at"], row["instrument"], row["sample_id"])):
        raise ValueError("source-bound deterministic row ordering mismatch")
    for row in rows:
        if [row[name] for name in CLOCK_NAMES] != by_sample[row["sample_id"]]["clocks"]:
            raise ValueError("source-bound observation clocks disagree with source receipts")
        # The finite invented protocol has an independent exact endpoint
        # oracle: selected first.open=64 and last.close=64+n. Bind values too,
        # so a caller cannot rehash arbitrary observations under this source set.
        position = plan["symbols"].index(row["instrument"]) + 1
        magnitude = position if plan["variant"] == "positive" else 7 - position if plan["variant"] == "null" else 2
        if (canonical(row["features"]) != canonical({plan["feature_field"]: position})
                or row["label"] != magnitude / 64):
            raise ValueError("source-bound numerical transform mismatch")
    binding = {"schema_version": "icarus-aura-consumed-source-binding-v1", "source_binding_verified": True,
               "provenance_sha256": registration["provenance"]["sha256"], "dataset_sha256": registration["sha256"],
               "admission_sha256": digest(registration["admission"]), **registration["admission"],
               "rows_sha256": witness["rows_sha256"], "timing_witness_sha256": witness["witness_sha256"],
               "source_authenticity_verified": False, "statistical_independence_verified": False}
    binding["schema_version"] = "icarus-aura-consumed-source-binding-v1"
    return {**binding, "witness_sha256": digest(binding)}


def validate_retained_source_binding(registration, provenance_json, binding, timing_witness):
    """Revalidate retained v2 evidence without reopening deleted input artifacts."""
    registration, provenance = _validate_provenance(registration, provenance_json)
    if provenance is None:
        return
    if not isinstance(binding, Mapping) or not isinstance(timing_witness, Mapping):
        raise ValueError("measured v2 report requires retained source and temporal witnesses")
    expected = {"schema_version": "icarus-aura-consumed-source-binding-v1", "source_binding_verified": True,
                "provenance_sha256": registration["provenance"]["sha256"], "dataset_sha256": registration["sha256"],
                "admission_sha256": digest(registration["admission"]), **registration["admission"],
                "rows_sha256": provenance["dataset"]["rows_sha256"],
                "timing_witness_sha256": timing_witness.get("witness_sha256"),
                "source_authenticity_verified": False, "statistical_independence_verified": False}
    expected["schema_version"] = "icarus-aura-consumed-source-binding-v1"
    if dict(binding) != {**expected, "witness_sha256": digest(expected)}:
        raise ValueError("retained source binding witness mismatch")
    temporal_body = dict(timing_witness)
    temporal_hash = temporal_body.pop("witness_sha256", None)
    if digest(temporal_body) != temporal_hash or timing_witness.get("rows_sha256") != expected["rows_sha256"]:
        raise ValueError("retained temporal/source witness mismatch")
    bound = provenance["dataset"]
    if (bound.get("sha256") != registration["sha256"] or bound.get("dataset_id") != provenance["plan"]["dataset_id"]
            or any(bound.get(k) != registration[k] for k in ("data_kind", "partition", "evaluation_as_of"))
            or bound.get("row_count") != timing_witness.get("row_count")):
        raise ValueError("retained provenance dataset binding mismatch")
