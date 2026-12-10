"""Strict Engine retained-source parser with a narrowly frozen synthetic exporter.

The fixture generator constructs invented Engine-shaped snapshots and gzip bars;
exports parse those original bytes. Historical December inspection never calls
the label constructor. Source ownership flags cannot authorize enrollment.

Timestamp parsing and bounded gzip checks follow the corrected Engine auditor
at a75d7b39765ad81f78d7ff034c2fff9a6c095aeb, tools/aura_cache_admission.py.
"""
from __future__ import annotations

from datetime import datetime, timezone
import gzip
import hashlib
import io
import math
from pathlib import Path
import sys
from typing import Any, Mapping
import zlib

from .aura_dataset_io import RegisteredDatasetReader
from .aura_source_contracts import (
    BINDING_SCHEMA, CLOCK_NAMES, ENROLLMENT_SCHEMA, FIXTURE_AUTHORITY, FIXTURE_PROFILE,
    PROVENANCE_SCHEMA, canonical, ceil_utc, digest, exact_fields, integer,
    normalize_registration, strict_json, utc_fraction, validate_bound_provenance,
)
from .aura_temporal import validate_observation_rows

ADAPTER_VERSION = "icarus-engine-retained-fixture-adapter-v1"
MODULE_NAMES = ("aura_source_adapter.py", "aura_source_contracts.py", "aura_dataset_io.py", "aura_temporal.py")
SYMBOLS = ["QQQ", "SPY", "NVDA", "AAPL", "MSFT", "AVGO"]
MAX_MANIFEST_BYTES = 1_048_576
MAX_COMPRESSED_BYTES = 2_097_152
MAX_EXPANDED_BYTES = 8_388_608
MAX_SOURCE_ROWS = 8192
MAX_TOTAL_SOURCE_BYTES = 16_777_216
MANIFEST_PATH = "automation_intelligence/cl_lab/external_data_fabric.json"
PLAN_SCHEMA = "icarus-aura-engine-fixture-plan-v1"
DECEMBER_BLOCKERS = ["NO_GOVERNING_DEVELOPMENT_ENROLLMENT", "IEX_INTERVAL_BOUNDARY_UNVERIFIED",
                     "HISTORICAL_RECEIVER_MAPPING_UNAPPROVED"]
AUTHORITY = {"execution_authorized": False, "production_decision_authorized": False,
             "scientific_evaluation_performed": False, "dataset_enrolled": False,
             "labels_exported": False, "provider_data_requests": 0, "raw_values_published": False}


class SourceRefusal(ValueError):
    """A bounded diagnostic code, with no source values in its message."""


def _require(condition, code):
    if not condition:
        raise SourceRefusal(code)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def _utc(value, fraction=None):
    stamp = datetime.fromtimestamp(value, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    return stamp + ("." + fraction if fraction else "") + "Z"


def fixture_transform(interval_convention):
    _require(interval_convention in {"interval_start", "interval_end"}, "IEX_INTERVAL_BOUNDARY_UNVERIFIED")
    return {"schema_version": "icarus-aura-engine-transform-v1", "feature": "realized_vol_20d_pct",
            "feature_transform": "identity", "feature_section": "providers.tiingo.datasets.eod",
            "target": "abs(binary64(last.close) / binary64(first.open) - 1.0)",
            "units": "dimensionless_simple_return_magnitude", "horizon_seconds": 3600,
            "interval_convention": interval_convention, "bar_seconds": 300,
            "source_grid": "thirteen literal stamps decision+0..3600 inclusive",
            "selected_indices": list(range(12)) if interval_convention == "interval_start" else list(range(1, 13)),
            "row_order": ["decision_at", "instrument", "sample_id"], "row_policy": "reject_all_on_any_invalid_source_no_drop_no_imputation",
            "numeric_policy": "finite_binary64_excluding_bool_positive_prices_valid_ohlc_nonnegative_volume",
            "serialization": "UTF-8_sorted_keys_compact_allow_nan_false_no_trailing_newline"}


def fixture_clock_contract():
    return {"schema_version": "icarus-aura-fixture-clock-contract-v1",
            "receiver": "invented_engine_fixture_receiver_v1", "bound_direction": "completed_by_upper_bound",
            "conversion": "exact_fraction_then_ceil_UTC_epoch_second",
            "derived_observation": "completed_at_covers_all_inputs_of_invented_derived_snapshot",
            "feature_available": "cache_saved_at", "feature_received": "pushed_at",
            "label_available": "max(interval_end,outcome_completed_at)",
            "label_received": "max(outcome_cache_saved_at,outcome_pushed_at)",
            "generated_at": "request_start_only_never_completion_or_receipt", "clock_names": list(CLOCK_NAMES)}


def fixture_receipts(plan):
    result = {"features": [], "outcomes": []}
    for index, group in enumerate(plan["groups"]):
        decision = group["decision_at"]
        for key, source_id, offsets, run in (
            ("features", group["feature_manifest"], (-150, -120, -110, -100), 10_000 + index),
            ("outcomes", group["outcome_manifest"], (3605, 3610, 3620, 3630), 20_000 + index),
        ):
            result[key].append({"source_id": source_id, "run_id": run, "job_id": run + 100_000,
                                "generated_at": _utc(decision + offsets[0], "0000004"),
                                "completed_at": _utc(decision + offsets[1], "0000001"),
                                "cache_saved_at": _utc(decision + offsets[2], "0000002"),
                                "pushed_at": _utc(decision + offsets[3], "0000003")})
    return result


def fixture_lineage(plan):
    receipts = fixture_receipts(plan)
    offset = 0 if plan["interval_convention"] == "interval_start" else 1
    result = []
    for index, group in enumerate(plan["groups"]):
        feature, outcome = receipts["features"][index], receipts["outcomes"][index]
        decision = group["decision_at"]
        clocks = [ceil_utc(feature["completed_at"]), ceil_utc(feature["cache_saved_at"]),
                  ceil_utc(feature["pushed_at"]), decision, decision + 3600,
                  max(decision + 3600, ceil_utc(outcome["completed_at"])),
                  max(ceil_utc(outcome["cache_saved_at"]), ceil_utc(outcome["pushed_at"]))]
        for symbol in sorted(SYMBOLS):
            result.append({"sample_id": group["group_id"] + "-" + symbol,
                           "feature_manifest": group["feature_manifest"],
                           "feature_field_path": "symbols." + symbol + ".realized_vol_20d_pct",
                           "outcome_cache": group["group_id"] + "-" + symbol,
                           "first_source_stamp": _utc(decision + offset * 300),
                           "last_source_stamp": _utc(decision + (11 + offset) * 300), "clocks": clocks})
    return result


def _fixture_gzip(raw):
    header = b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\xff"
    blocks = []
    for start in range(0, len(raw), 65_535):
        chunk = raw[start:start + 65_535]
        size = len(chunk)
        blocks.append(bytes([int(start + size == len(raw))]) + size.to_bytes(2, "little")
                      + (size ^ 65_535).to_bytes(2, "little") + chunk)
    return header + b"".join(blocks) + zlib.crc32(raw).to_bytes(4, "little") + len(raw).to_bytes(4, "little")


def fixture_source_bundle(*, variant="positive", group_count=4, interval_convention="interval_start"):
    """Construct the fixed invented protocol, without file writes or enrollment.

    Each group has a separately persisted outcome snapshot, so its label receipt
    is honestly before the next group's decision. Values are invented, including
    ticker strings; no retained historical source may enter this construction.
    """
    _require(variant in {"positive", "null", "degenerate"}, "UNKNOWN_FIXTURE_VARIANT")
    integer(group_count, "fixture group count", 4, 16)
    fixture_transform(interval_convention)
    start = int(utc_fraction("2025-01-06T00:00:00Z"))
    groups = [{"group_id": f"g{index + 1:02}", "decision_at": start + index * 3900,
               "feature_manifest": f"f{index + 1:02}", "outcome_manifest": f"o{index + 1:02}",
               "cache_key": f"invented-external-data-{20_000 + index}"} for index in range(group_count)]
    plan = {"schema_version": PLAN_SCHEMA, "case_id": f"invented-engine-202501-{variant}-{group_count}-{interval_convention}",
            "dataset_id": f"engine-fixture-{variant}-{group_count}-{interval_convention}",
            "data_kind": "synthetic_fixture", "variant": variant, "symbols": SYMBOLS.copy(),
            "feature_field": "realized_vol_20d_pct", "interval_convention": interval_convention,
            "group_spacing_seconds": 3900, "embargo_seconds": 300, "horizon_seconds": 3600,
            "evaluation_as_of": groups[-1]["decision_at"] + 3640, "groups": groups}
    receipts = fixture_receipts(plan)
    snapshots, caches, manifests, cache_inventory = {}, {}, {}, {}
    for index, group in enumerate(groups):
        feature_receipt, outcome_receipt = receipts["features"][index], receipts["outcomes"][index]
        eod_symbols = {symbol: {"realized_vol_20d_pct": position + 1,
                                "last": _utc(group["decision_at"] - 86400)}
                       for position, symbol in enumerate(SYMBOLS)}
        feature = {"generated_at": feature_receipt["generated_at"],
                   "providers": {"tiingo": {"datasets": {"eod": {"status": "ok", "symbols": eod_symbols}}}}}
        outcome_symbols = {}
        for position, symbol in enumerate(SYMBOLS):
            magnitude = position + 1 if variant == "positive" else 6 - position if variant == "null" else 2
            rows = []
            for bar in range(13):
                opened = 64.0
                closed = 64.0 + magnitude
                # The unused boundary is conspicuously different. The actual
                # selected twelve intervals always retain the independent oracle.
                if interval_convention == "interval_start" and bar == 12:
                    opened, closed = 256.0, 512.0
                if interval_convention == "interval_end" and bar == 0:
                    opened, closed = 256.0, 512.0
                rows.append({"date": _utc(group["decision_at"] + bar * 300), "open": opened,
                             "high": max(opened, closed) + 1.0, "low": min(opened, closed) - 1.0,
                             "close": closed, "volume": 100 + bar})
            expanded = canonical(rows).encode("utf-8")
            # Stored DEFLATE blocks make fixture bytes independent of zlib
            # compression-version heuristics while remaining genuine gzip.
            raw = _fixture_gzip(expanded)
            path = group["group_id"] + "/tiingo/iex/" + symbol + ".json.gz"
            caches[path] = raw
            cache_inventory[group["group_id"] + "-" + symbol] = {"relative_path": path, "sha256": _sha(raw), "bytes": len(raw)}
            outcome_symbols[symbol] = {"bars": len(rows), "first": rows[0]["date"], "last": rows[-1]["date"],
                                       "cache": {"sha256": _sha(raw), "bytes": len(raw)}}
        outcome = {"generated_at": outcome_receipt["generated_at"],
                   "providers": {"tiingo": {"datasets": {"iex_5m": {"status": "ok", "symbols": outcome_symbols}}}}}
        for source_id, manifest in ((group["feature_manifest"], feature), (group["outcome_manifest"], outcome)):
            raw = canonical(manifest).encode("utf-8")
            relative = source_id + ".json"
            snapshots[relative] = raw
            # This is an invented fixture identifier, never a claim that a Git
            # commit with this name occurred in the provider repository.
            commit = hashlib.sha1((plan["case_id"] + ":" + source_id).encode()).hexdigest()
            manifests[source_id] = {"relative_path": relative, "commit": commit,
                                    "git_blob_sha1": _blob(raw), "sha256": _sha(raw)}
    inventory = {"identity_kind": "synthetic_fixture", "repository": "fixture:invented-engine-snapshots",
                 "manifest_path": MANIFEST_PATH, "manifests": manifests, "caches": cache_inventory}
    admission = {"schema_version": BINDING_SCHEMA, "profile": FIXTURE_PROFILE,
                 "plan_sha256": digest(plan), "source_set_sha256": digest(inventory),
                 "transform_sha256": digest(fixture_transform(interval_convention)),
                 "clock_contract_sha256": digest(fixture_clock_contract()), "authority_reference": FIXTURE_AUTHORITY}
    return {"plan": plan, "fixture_admission": admission, "source_inventory": inventory,
            "snapshots": snapshots, "cache": caches}


def _recognized_fixture(plan):
    _require(isinstance(plan, Mapping), "INVALID_PLAN")
    _require(plan.get("schema_version") == PLAN_SCHEMA and plan.get("data_kind") == "synthetic_fixture",
             "UNKNOWN_FIXTURE_SOURCE_INVENTORY")
    groups = plan.get("groups")
    _require(isinstance(groups, list), "INVALID_GROUP_GRID")
    expected = fixture_source_bundle(variant=plan.get("variant"), group_count=len(groups),
                                     interval_convention=plan.get("interval_convention"))
    _require(canonical(dict(plan)) == canonical(expected["plan"]), "UNKNOWN_FIXTURE_SOURCE_INVENTORY")
    return expected


def _decode(raw):
    try:
        return strict_json(raw.decode("utf-8"))
    except (UnicodeError, ValueError, RecursionError) as ex:
        raise SourceRefusal("MALFORMED_OR_DUPLICATE_SOURCE_JSON") from ex


def _finite(value):
    _require(type(value) in (int, float), "INVALID_NUMERIC_FIELD")
    try:
        _require(math.isfinite(value), "INVALID_NUMERIC_FIELD")
    except OverflowError as ex:
        raise SourceRefusal("INVALID_NUMERIC_FIELD") from ex
    return value


def _dataset(manifest, kind):
    try:
        value = manifest["providers"]["tiingo"]["datasets"][kind]
        _require(value["status"] == "ok" and isinstance(value["symbols"], dict), "MANIFEST_DATASET_UNAVAILABLE")
        return value["symbols"]
    except (KeyError, TypeError) as ex:
        raise SourceRefusal("MALFORMED_MANIFEST") from ex


def _parse_manifest(raw, expected, *, generated_at):
    _require(len(raw) <= MAX_MANIFEST_BYTES, "MANIFEST_TOO_LARGE")
    _require(_blob(raw) == expected["git_blob_sha1"], "MANIFEST_BLOB_MISMATCH")
    if "sha256" in expected:
        _require(_sha(raw) == expected["sha256"], "MANIFEST_SHA256_MISMATCH")
    manifest = _decode(raw)
    _require(isinstance(manifest, dict), "MALFORMED_MANIFEST")
    _require(utc_fraction(manifest.get("generated_at")) == utc_fraction(generated_at), "MANIFEST_CLOCK_MISMATCH")
    return manifest


def _parse_cache(raw, expected, required_stamps, *, exact_grid=True):
    """Validate complete gzip bytes and grid before returning any OHLC values."""
    try:
        meta = expected["cache"]
        integer(meta["bytes"], "compressed source bytes", 1, MAX_COMPRESSED_BYTES)
        integer(expected["bars"], "cache rows", 1, MAX_SOURCE_ROWS)
        _require(len(raw) == meta["bytes"] and _sha(raw) == meta["sha256"], "COMPRESSED_CACHE_IDENTITY_MISMATCH")
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
            expanded = stream.read(MAX_EXPANDED_BYTES + 1)
        _require(len(expanded) <= MAX_EXPANDED_BYTES, "EXPANDED_INPUT_TOO_LARGE")
        rows = _decode(expanded)
        _require(isinstance(rows, list) and len(rows) == expected["bars"] and 0 < len(rows) <= MAX_SOURCE_ROWS,
                 "CACHE_ROW_COUNT_MISMATCH")
        stamps = []
        for row in rows:
            _require(isinstance(row, dict) and set(row) == {"date", "open", "high", "low", "close", "volume"},
                     "UNEXPECTED_CACHE_ROW_SCHEMA")
            for field in ("open", "high", "low", "close", "volume"):
                _finite(row[field])
            _require(all(row[field] > 0 for field in ("open", "high", "low", "close")), "NONPOSITIVE_PRICE")
            _require(row["low"] <= min(row["open"], row["close"]) <= max(row["open"], row["close"]) <= row["high"],
                     "INVALID_OHLC_GEOMETRY")
            _require(row["volume"] >= 0, "NEGATIVE_VOLUME")
            stamp = utc_fraction(row["date"])
            _require(stamp.denominator == 1 and int(stamp) % 300 == 0, "INVALID_FIVE_MINUTE_TIMESTAMP")
            stamps.append(int(stamp))
        _require(len(set(stamps)) == len(stamps), "DUPLICATE_CACHE_TIMESTAMP")
        _require(stamps == sorted(stamps), "UNORDERED_CACHE_TIMESTAMPS")
        _require(stamps[0] == utc_fraction(expected["first"]) and stamps[-1] == utc_fraction(expected["last"]), "CACHE_RANGE_MISMATCH")
        _require(set(required_stamps) <= set(stamps), "REQUIRED_TIMESTAMP_GRID_INCOMPLETE")
        if exact_grid:
            _require(stamps == required_stamps, "UNEXPECTED_SOURCE_GRID")
        return rows, len(expanded)
    except SourceRefusal:
        raise
    except (KeyError, TypeError, ValueError, OSError, EOFError, zlib.error) as ex:
        raise SourceRefusal("MALFORMED_CACHE_CONTRACT_OR_GZIP") from ex


def _validate_fixture_receipts(plan):
    receipts = fixture_receipts(plan)
    previous_end = None
    for index, group in enumerate(plan["groups"]):
        decision = integer(group["decision_at"], "decision_at", 0, 253_402_300_799)
        feature, outcome = receipts["features"][index], receipts["outcomes"][index]
        for record in (feature, outcome):
            values = [utc_fraction(record[key]) for key in ("generated_at", "completed_at", "cache_saved_at", "pushed_at")]
            _require(values == sorted(values), "INVALID_PERSISTENCE_CLOCK_ORDER")
        _require(ceil_utc(feature["completed_at"]) <= ceil_utc(feature["cache_saved_at"])
                 <= ceil_utc(feature["pushed_at"]) <= decision, "FEATURE_RECEIPT_AFTER_DECISION")
        _require(decision + 3600 <= ceil_utc(outcome["completed_at"])
                 <= max(ceil_utc(outcome["cache_saved_at"]), ceil_utc(outcome["pushed_at"]))
                 <= plan["evaluation_as_of"], "OUTCOME_RECEIPT_AFTER_CUTOFF")
        _require(previous_end is None or previous_end + plan["embargo_seconds"] <= decision, "OVERLAPPING_DECISION_GROUPS")
        previous_end = decision + 3600


def _load_fixture(bundle, snapshots_root, cache_root):
    plan, inventory = bundle["plan"], bundle["source_inventory"]
    snapshots_reader, cache_reader = RegisteredDatasetReader(snapshots_root), RegisteredDatasetReader(cache_root)
    receipts = fixture_receipts(plan)
    features, outcomes, total_bytes = {}, {}, 0
    for index, group in enumerate(plan["groups"]):
        for kind, source_id in (("features", group["feature_manifest"]), ("outcomes", group["outcome_manifest"])):
            identity = inventory["manifests"][source_id]
            raw = snapshots_reader.read_bytes(identity["relative_path"], expected_sha256=identity["sha256"], max_bytes=MAX_MANIFEST_BYTES)
            total_bytes += len(raw)
            manifest = _parse_manifest(raw, identity, generated_at=receipts[kind][index]["generated_at"])
            section = _dataset(manifest, "eod" if kind == "features" else "iex_5m")
            _require(set(section) == set(SYMBOLS), "SOURCE_UNIVERSE_MISMATCH")
            if kind == "features":
                for symbol in SYMBOLS:
                    _require(isinstance(section[symbol], dict) and plan["feature_field"] in section[symbol], "FEATURE_FIELD_MISSING")
                    _finite(section[symbol][plan["feature_field"]])
                    _require(utc_fraction(section[symbol].get("last")) <= utc_fraction(manifest["generated_at"]),
                             "FEATURE_PERIOD_AFTER_COLLECTION")
                features[group["group_id"]] = section
            else:
                for symbol in SYMBOLS:
                    cache_id = group["group_id"] + "-" + symbol
                    cache = inventory["caches"][cache_id]
                    _require(section[symbol]["cache"] == {"sha256": cache["sha256"], "bytes": cache["bytes"]}, "CACHE_SOURCE_IDENTITY_MISMATCH")
                    raw = cache_reader.read_bytes(cache["relative_path"], expected_sha256=cache["sha256"], max_bytes=MAX_COMPRESSED_BYTES)
                    required = [group["decision_at"] + step * 300 for step in range(13)]
                    rows, expanded = _parse_cache(raw, section[symbol], required)
                    total_bytes += len(raw) + expanded
                    _require(total_bytes <= MAX_TOTAL_SOURCE_BYTES, "TOTAL_SOURCE_BYTES_EXCEEDED")
                    outcomes[cache_id] = rows
    # Admission recognizes the exact fixed clock construction before loading;
    # complete every source combination before permitting label construction.
    _require(len(features) == len(plan["groups"]) and len(outcomes) == len(plan["groups"]) * 6, "INCOMPLETE_SOURCE_GRID")
    return features, outcomes


def _construct_labels(plan, features, outcomes):
    """Called only after every original source artifact and admission is checked."""
    selected = fixture_transform(plan["interval_convention"])["selected_indices"]
    rows = []
    for lineage in fixture_lineage(plan):
        group_id, symbol = lineage["sample_id"].split("-", 1)
        bars = outcomes[lineage["outcome_cache"]]
        label = abs(float(bars[selected[-1]]["close"]) / float(bars[selected[0]]["open"]) - 1.0)
        _require(math.isfinite(label), "NONFINITE_COMPUTED_LABEL")
        rows.append({"sample_id": lineage["sample_id"], "instrument": symbol,
                     "features": {plan["feature_field"]: features[group_id][symbol][plan["feature_field"]]},
                     "label": label, **dict(zip(CLOCK_NAMES, lineage["clocks"]))})
    return rows


def _refusal(code, *, december=False):
    return {"schema_version": "icarus-aura-source-export-result-v1", "state": "refused", **AUTHORITY,
            "scientific_admission_blockers": DECEMBER_BLOCKERS.copy() if december else [code],
            "errors": [code], "claim_scope": "metadata-only source refusal"}


def _is_december(plan):
    if not isinstance(plan, Mapping):
        return False
    return (plan.get("case_id") == "aura-iex-cache-20261209"
            or plan.get("schema_version") == "icarus-aura-cache-admission-plan-v1"
            or plan.get("repository") == "reppiks490/Icarus-engine")


def build_fixture_export(plan: Mapping[str, Any], *, snapshots_root, cache_root,
                         fixture_admission: Mapping[str, Any]) -> dict[str, Any]:
    """Return deterministic artifacts and a proposal; never enroll or run science."""
    if _is_december(plan):
        return _refusal("HISTORICAL_SOURCE_NOT_FIXTURE", december=True)
    try:
        bundle = _recognized_fixture(plan)
        _require(dict(fixture_admission) == bundle["fixture_admission"], "INDEPENDENT_FIXTURE_ADMISSION_MISMATCH")
        _require(sys.float_info.mant_dig == 53 and sys.float_info.radix == 2, "UNSUPPORTED_NUMERIC_RUNTIME")
        _validate_fixture_receipts(bundle["plan"])
        features, outcomes = _load_fixture(bundle, snapshots_root, cache_root)
        rows = _construct_labels(bundle["plan"], features, outcomes)
        dataset = {"schema_version": "icarus-aura-signal-dataset-v1", "dataset_id": plan["dataset_id"],
                   "data_kind": "synthetic_fixture", "partition": "development", "evaluation_as_of": plan["evaluation_as_of"], "rows": rows}
        witness = validate_observation_rows(rows, evaluation_as_of=plan["evaluation_as_of"], embargo_seconds=plan["embargo_seconds"])
        dataset_json = canonical(dataset)
        dataset_sha = _sha(dataset_json.encode("utf-8"))
        modules = {name: _sha((Path(__file__).parent / name).read_bytes()) for name in MODULE_NAMES}
        provenance = {"schema_version": PROVENANCE_SCHEMA,
                      "dataset": {"dataset_id": plan["dataset_id"], "sha256": dataset_sha, "data_kind": "synthetic_fixture",
                                  "partition": "development", "evaluation_as_of": plan["evaluation_as_of"],
                                  "row_count": len(rows), "rows_sha256": witness["rows_sha256"]},
                      "producer": {"adapter_version": ADAPTER_VERSION, "module_sha256": modules,
                                   "source_revision": {"kind": "content-addressed-module-set", "sha256": digest(modules)},
                                   "runtime_policy": "python-binary64-53bit-v1"},
                      "plan": dict(plan), "plan_original_file_sha256": None, "source_inventory": bundle["source_inventory"],
                      "receipts": fixture_receipts(plan), "transform": fixture_transform(plan["interval_convention"]),
                      "clock_contract": fixture_clock_contract(), "lineage": fixture_lineage(plan),
                      "scope": {"data_kind": "synthetic_fixture", "claim": "invented-source-transform-demonstration-only",
                                "source_authenticity_verified": False, "statistical_independence_verified": False,
                                "execution_authorized": False, "production_decision_authorized": False,
                                "unresolved_assumptions": ["The smoke permutation null remains an unverified modeling assumption."]}}
        provenance_json = canonical(provenance)
        provenance_sha = _sha(provenance_json.encode("utf-8"))
        proposal = normalize_registration({"schema_version": ENROLLMENT_SCHEMA, "relative_path": "dataset.json", "sha256": dataset_sha,
                                           "partition": "development", "data_kind": "synthetic_fixture", "evaluation_as_of": plan["evaluation_as_of"],
                                           "provenance": {"relative_path": "source-provenance.json", "sha256": provenance_sha},
                                           "admission": dict(fixture_admission)})
        validate_bound_provenance(proposal, provenance_json, dataset_id=plan["dataset_id"], dataset=dataset, timing_witness=witness)
        return {"schema_version": "icarus-aura-source-export-result-v1", "state": "exported", **AUTHORITY,
                "labels_exported": True, "dataset_id": plan["dataset_id"], "dataset_json": dataset_json,
                "provenance_json": provenance_json, "dataset_sha256": dataset_sha, "provenance_sha256": provenance_sha,
                "enrollment_proposal": proposal, "claim_scope": "invented-source-transform-demonstration-only"}
    except (SourceRefusal, ValueError, TypeError, KeyError, OSError, UnicodeError, OverflowError) as ex:
        return _refusal(str(ex) if isinstance(ex, SourceRefusal) else "INVALID_OR_UNAVAILABLE_BOUND_FIXTURE_SOURCE")


def inspect_retained_source(plan: Mapping[str, Any], *, snapshots_root, cache_root,
                            cache_restore: Mapping[str, Any]) -> dict[str, Any]:
    """Inspect the frozen December metadata/grid; no labels or AURA rows exist here."""
    report = {"schema_version": "icarus-aura-retained-source-inspection-v1", "state": "blocked", **AUTHORITY,
              "scientific_admission_blockers": DECEMBER_BLOCKERS.copy(), "feature_snapshots": [],
              "cache_files": [], "errors": [], "plan_sha256": digest(plan),
              "claim_scope": "historical source byte/schema/grid diagnostic only", "exact_cache_hit": False}
    try:
        _require(isinstance(plan, Mapping) and plan.get("case_id") == "aura-iex-cache-20261209"
                 and plan.get("schema_version") == "icarus-aura-cache-admission-plan-v1", "UNSUPPORTED_RETAINED_SOURCE_PLAN")
        _require(digest(plan) == DECEMBER_PLAN_SHA256, "UNREVIEWED_RETAINED_SOURCE_PLAN")
        exact_fields(cache_restore, {"cache_hit", "matched_key"}, "cache restore")
        report["exact_cache_hit"] = cache_restore["cache_hit"] is True and cache_restore["matched_key"] == plan["cache_key"]
        reader = RegisteredDatasetReader(snapshots_root)
        outcome = None
        for index, record in enumerate([*plan["feature_snapshots"], plan["outcome_snapshot"]]):
            try:
                # Historical plan names a Git blob; verify that independent byte
                # identity before decoding. This uses the same pinned safe read.
                raw = reader._read_bounded(record["commit"] + ".json", MAX_MANIFEST_BYTES)
                manifest = _parse_manifest(raw, record, generated_at=record["generated_at"])
                item = {"commit": record["commit"], "git_blob_sha1": record["git_blob_sha1"], "sha256": _sha(raw),
                        "run_id": record["run_id"], "job_id": record["job_id"],
                        "recorded_completed_at": record["completed_at"], "recorded_pushed_at": record["pushed_at"],
                        "completed_by": ceil_utc(record["completed_at"]), "receiver_had_by": ceil_utc(record["pushed_at"])}
                if index < 4:
                    symbols = _dataset(manifest, "eod")
                    for symbol in SYMBOLS:
                        _finite(symbols[symbol]["realized_vol_20d_pct"])
                        _require(utc_fraction(symbols[symbol]["last"]) <= utc_fraction(record["generated_at"]), "FEATURE_PERIOD_AFTER_COLLECTION")
                    item["decision_at"] = record["decision_at"]
                    _require(ceil_utc(record["pushed_at"]) <= utc_fraction(record["decision_at"]), "FEATURE_PERSISTED_AFTER_DECISION")
                    report["feature_snapshots"].append(item)
                else:
                    outcome = _dataset(manifest, "iex_5m")
                    report["outcome_snapshot"] = item
            except (ValueError, KeyError, TypeError, OSError) as ex:
                report["errors"].append({"scope": "manifest-" + str(index), "code": str(ex) if isinstance(ex, SourceRefusal) else "MANIFEST_UNAVAILABLE_OR_INVALID"})
        if not report["exact_cache_hit"]:
            report["errors"].append({"scope": "cache", "code": "EXACT_CACHE_RESTORE_NOT_PROVED"})
        if outcome is not None and report["exact_cache_hit"]:
            cache_reader = RegisteredDatasetReader(cache_root)
            stamps = [int(utc_fraction(day + "T14:30:00Z")) + step * 300 for day in plan["grid"]["dates"] for step in range(13)]
            total = 0
            for symbol in SYMBOLS:
                try:
                    expected = outcome[symbol]
                    raw = cache_reader.read_bytes("tiingo/iex/" + symbol + ".json.gz", expected_sha256=expected["cache"]["sha256"], max_bytes=MAX_COMPRESSED_BYTES)
                    rows, expanded = _parse_cache(raw, expected, stamps, exact_grid=False)
                    total += len(raw) + expanded
                    _require(total <= MAX_TOTAL_SOURCE_BYTES, "TOTAL_SOURCE_BYTES_EXCEEDED")
                    report["cache_files"].append({"symbol": symbol, "compressed_sha256": _sha(raw), "compressed_bytes": len(raw),
                                                  "expanded_bytes": expanded, "row_count": len(rows), "required_timestamp_count": len(stamps),
                                                  "all_required_stamps_present": True, "interval_boundary_semantics": "unverified"})
                except (ValueError, KeyError, TypeError, OSError) as ex:
                    report["errors"].append({"scope": symbol, "code": str(ex) if isinstance(ex, SourceRefusal) else "CACHE_UNAVAILABLE_OR_INVALID"})
    except (ValueError, TypeError, KeyError, OSError) as ex:
        report["errors"].append({"scope": "source", "code": str(ex) if isinstance(ex, SourceRefusal) else "SOURCE_UNAVAILABLE_OR_INVALID"})
    report["operational_audit_complete"] = not report["errors"]
    return report


DECEMBER_PLAN_SHA256 = "72b53e29a0506a2179b241d7447e9370d76d6ebabb5cc627650a2c495ca4e7b5"
