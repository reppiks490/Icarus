"""Declared point-in-time admission for the native AURA scientific worker.

Features must already have arrived at their decision time. Future outcomes are
valid evaluation labels only after their own event, publication and local
receipt. Cross-sectional rows may share a decision time; distinct decision
groups use disjoint half-open label intervals with a declared additional gap.

This is original ICARUS validation code, informed by Qlib's horizon truncation
and the completed-observation timing documented by LEAN and NautilusTrader.
It does not reconstruct feature generation or attest external source clocks.
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any


SCHEMA_VERSION = "icarus-aura-temporal-witness-v1"
MAX_OBSERVATION_ROWS = 20_000
MAX_FEATURES = 8
MAX_EMBARGO_SECONDS = 365 * 24 * 60 * 60
_MAX_TIMESTAMP = 253_402_300_799
_CLOCK_KEYS = (
    "observed_at", "available_at", "local_received_at", "decision_at",
    "label_end_at", "label_available_at", "label_received_at",
)
_ROW_KEYS = frozenset((*_CLOCK_KEYS, "sample_id", "instrument", "features", "label"))
_RULES = {
    "row_keys": sorted(_ROW_KEYS),
    "timestamp_unit": "UTC epoch seconds",
    "timestamp_range": [0, _MAX_TIMESTAMP],
    "feature_chronology": "observed_at <= available_at <= local_received_at <= decision_at",
    "label_chronology": "decision_at < label_end_at <= label_available_at <= label_received_at <= evaluation_as_of",
    "intergroup_chronology": "max(label_end_at) + embargo_seconds <= next distinct decision_at",
    "label_interval_convention": "[decision_at, label_end_at)",
    "identity_rule": "unique sample_id and unique casefolded instrument/decision_at",
    "identity_format": "nonblank printable strings of at most 128 characters without surrounding whitespace",
    "numeric_policy": "finite int or float excluding bool; preserve original JSON numeric values",
    "container_policy": "plain dict rows/features in a list or tuple",
    "row_policy": "reject invalid input; never drop, deduplicate, impute or purge rows",
    "max_rows": MAX_OBSERVATION_ROWS,
    "max_features": MAX_FEATURES,
    "max_embargo_seconds": MAX_EMBARGO_SECONDS,
}


def _digest(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _timestamp(value: Any, name: str) -> int:
    if type(value) is not int or not 0 <= value <= _MAX_TIMESTAMP:
        raise ValueError(f"{name} must be integer UTC epoch seconds between 0 and {_MAX_TIMESTAMP}")
    return value


def _identity(value: Any, name: str) -> str:
    if (type(value) is not str or not 1 <= len(value) <= 128
            or value != value.strip() or not value.isprintable()):
        raise ValueError(f"{name} must be a nonblank printable string of at most 128 characters without surrounding whitespace")
    return value


def _finite(value: Any, name: str) -> int | float:
    if type(value) not in (int, float):
        raise ValueError(f"{name} must be a finite number, not a Boolean or coerced string")
    try:
        result = float(value)
    except (ValueError, OverflowError) as ex:
        raise ValueError(f"{name} must be a finite number") from ex
    if not math.isfinite(result):
        raise ValueError(f"{name} must be a finite number")
    return value


def validate_observation_rows(rows, *, evaluation_as_of: int, embargo_seconds: int = 0) -> dict[str, Any]:
    """Validate every supplied row and return a deterministic JSON-safe witness.

    Rows use exactly ``sample_id``, ``instrument``, the seven clock fields in
    ``_CLOCK_KEYS``, ``features`` (one to eight named finite numbers) and a finite
    ``label``. The row's feature timestamps must cover *every* feature value.
    For an interval observation, ``observed_at`` means the completed interval's
    end, not an open-time bar stamp. The caller must make that conversion from
    source metadata; this function cannot infer it from the feature values.

    ``evaluation_as_of`` is supplied for reproducibility. The worker must bind
    it to its trusted evaluation clock, source receipt and development-only
    dataset policy. A caller-supplied timestamp is not external attestation.

    Inputs are never mutated. Canonically sorted complete rows, including
    feature and label values, are hashed without numeric coercion. The original
    dataset-byte hash belongs in the worker receipt.
    Intervals touching at an endpoint are non-overlapping; a positive embargo
    requires that much additional time before the next decision group.
    """
    evaluation_as_of = _timestamp(evaluation_as_of, "evaluation_as_of")
    if type(embargo_seconds) is not int or not 0 <= embargo_seconds <= MAX_EMBARGO_SECONDS:
        raise ValueError(f"embargo_seconds must be an integer between 0 and {MAX_EMBARGO_SECONDS}")
    if type(rows) not in (list, tuple):
        raise ValueError("rows must be a bounded list or tuple")
    if not 1 <= len(rows) <= MAX_OBSERVATION_ROWS:
        raise ValueError(f"rows must contain between 1 and {MAX_OBSERVATION_ROWS} observations")

    normalized = []
    sample_ids: set[str] = set()
    instrument_decisions: set[tuple[str, int]] = set()
    instruments: set[str] = set()
    label_ends: dict[int, int] = {}
    for index, row in enumerate(rows):
        prefix = f"row {index}"
        if type(row) is not dict or set(row) != _ROW_KEYS:
            raise ValueError(f"{prefix} must use the exact AURA observation keys")
        sample_id = _identity(row["sample_id"], prefix + ".sample_id")
        instrument = _identity(row["instrument"], prefix + ".instrument")
        clocks = {key: _timestamp(row[key], prefix + "." + key) for key in _CLOCK_KEYS}
        decision = clocks["decision_at"]
        if not (clocks["observed_at"] <= clocks["available_at"]
                <= clocks["local_received_at"] <= decision):
            raise ValueError(f"{prefix}: feature timestamps must satisfy {_RULES['feature_chronology']}")
        if not (decision < clocks["label_end_at"] <= clocks["label_available_at"]
                <= clocks["label_received_at"] <= evaluation_as_of):
            raise ValueError(f"{prefix}: label timestamps must satisfy {_RULES['label_chronology']}")
        if sample_id in sample_ids:
            raise ValueError(f"{prefix}: duplicate sample_id")
        identity = (instrument.casefold(), decision)
        if identity in instrument_decisions:
            raise ValueError(f"{prefix}: duplicate instrument/decision_at")
        sample_ids.add(sample_id)
        instrument_decisions.add(identity)
        instruments.add(identity[0])

        features = row["features"]
        if type(features) is not dict or not 1 <= len(features) <= MAX_FEATURES:
            raise ValueError(f"{prefix}.features must contain between 1 and {MAX_FEATURES} named finite numbers")
        clean_features = {
            _identity(key, prefix + ".features name"): _finite(value, prefix + ".features value")
            for key, value in features.items()
        }
        normalized.append({
            "sample_id": sample_id, "instrument": instrument, **clocks,
            "features": clean_features, "label": _finite(row["label"], prefix + ".label"),
        })
        label_ends[decision] = max(label_ends.get(decision, 0), clocks["label_end_at"])

    decisions = sorted(label_ends)
    gaps = [right - label_ends[left] for left, right in zip(decisions, decisions[1:])]
    if any(gap < embargo_seconds for gap in gaps):
        raise ValueError("distinct decision groups have label intervals that overlap or violate embargo")
    normalized.sort(key=lambda row: (row["decision_at"], row["instrument"], row["sample_id"]))
    witness = {
        "schema_version": SCHEMA_VERSION,
        "scope": "DECLARED_TEMPORAL_CONTRACT_ONLY",
        "row_count": len(normalized),
        "decision_group_count": len(decisions),
        "instrument_count": len(instruments),
        "evaluation_as_of": evaluation_as_of,
        "embargo_seconds": embargo_seconds,
        "first_decision_at": decisions[0],
        "last_decision_at": decisions[-1],
        "last_label_received_at": max(row["label_received_at"] for row in normalized),
        "minimum_intergroup_gap_seconds": min(gaps) if gaps else None,
        "rows_sha256": _digest(normalized),
        "rules_sha256": _digest(_RULES),
        "checks": {
            "feature_receipt_at_or_before_decision": True,
            "label_receipt_at_or_before_evaluation": True,
            "distinct_sample_ids": True,
            "distinct_instrument_decisions": True,
            "nonoverlapping_label_intervals_with_embargo": True,
            "all_rows_retained": True,
        },
        "source_authenticity_verified": False,
        "feature_generation_causality_verified": False,
        "statistical_independence_verified": False,
        "limitations": [
            "Timestamps and identities are declared inputs, not independently attested source evidence.",
            "Feature availability applies to the whole row; feature construction is not reconstructed.",
            "Non-overlapping label intervals do not establish statistical independence.",
            "Dataset licensing and protected-holdout exclusion require separate admission evidence.",
        ],
        "execution_authorized": False,
        "production_decision_authorized": False,
    }
    return {**witness, "witness_sha256": _digest(witness)}
