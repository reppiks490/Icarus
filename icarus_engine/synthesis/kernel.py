"""Finite, synthetic-only instrument composition and experimental discrimination.

This module does not import the APEX governor or make external calls. Scores
are exact within a registered noiseless fixture, not empirical information gain.
"""
from __future__ import annotations

import hashlib
import itertools
import json
import math
from collections.abc import Mapping, Sequence
from typing import Any


class ContractError(ValueError):
    """An operation or observation violates the registered fixture contract."""


MODEL_PREDICTIONS: dict[str, dict[str, int]] = {
    "W00": {"baseline": 0, "x": 0, "z": 0, "xz": 0},
    "W01": {"baseline": 0, "x": 0, "z": 10, "xz": 10},
    "W10": {"baseline": 0, "x": 10, "z": 0, "xz": 10},
    "W11": {"baseline": 0, "x": 10, "z": 10, "xz": 0},
}

PROBE_OPERATIONS: dict[str, dict[str, Any]] = {
    name: {
        "id": f"instrument.{name}",
        "input_type": "synthetic.control.v1",
        "output_type": "synthetic.count.v1",
        "source_class": "synthetic",
        "visibility": "synthetic",
        "authority": "read_only",
        "cost": cost,
    }
    for name, cost in (("x", 1), ("z", 1), ("xz", 2))
}

_ADAPTER = {
    "id": "adapter.counter_binary",
    "input_type": "synthetic.count.v1",
    "output_type": "synthetic.binary.v1",
    "source_class": "synthetic",
    "visibility": "synthetic",
    "authority": "read_only",
    "cost": 0,
}
_REFERENCE_PAIRS = ((0, 0), (10, 1))


def digest_payload(payload: Mapping[str, Any]) -> str:
    """Content-address canonical JSON. A digest is integrity, not authenticity."""
    try:
        raw = json.dumps(
            payload, ensure_ascii=True, allow_nan=False,
            sort_keys=True, separators=(",", ":"),
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ContractError("noncanonical_payload") from exc
    return hashlib.sha256(raw).hexdigest()


def _bounded_int(value: Any, *, field: str, low: int, high: int) -> int:
    if type(value) is not int or not low <= value <= high:
        raise ContractError(f"invalid_{field}")
    return value


def _validate_operation(row: Mapping[str, Any], *, operation_id: str) -> None:
    if not isinstance(row, Mapping) or row.get("id") != operation_id:
        raise ContractError("unregistered_operation")
    if row.get("authority") != "read_only":
        raise ContractError("unauthorized_operation")
    if row.get("source_class") != "synthetic" or row.get("visibility") != "synthetic":
        raise ContractError("source_class_or_visibility_mismatch")
    _bounded_int(row.get("cost"), field="cost", low=0, high=8)


def adapter_operation() -> dict[str, Any]:
    return dict(_ADAPTER)


def compose_probe(
    probe: str, *, budget: int,
    operation_override: Mapping[str, Any] | None = None,
    adapter_override: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Verify a two-operation typed chain; never execute it as an external tool."""
    _bounded_int(budget, field="budget", low=0, high=8)
    if not isinstance(probe, str) or probe not in PROBE_OPERATIONS:
        raise ContractError("unregistered_probe")
    registered = PROBE_OPERATIONS[probe]
    instrument = operation_override if operation_override is not None else registered
    adapter = adapter_override if adapter_override is not None else _ADAPTER
    _validate_operation(instrument, operation_id=f"instrument.{probe}")
    _validate_operation(adapter, operation_id="adapter.counter_binary")
    if instrument.get("input_type") != "synthetic.control.v1":
        raise ContractError("wrong_control_type")
    if (instrument.get("output_type") != registered["output_type"]
            or adapter.get("input_type") != _ADAPTER["input_type"]):
        raise ContractError("incompatible_operation_types")
    if adapter.get("output_type") != "synthetic.binary.v1":
        raise ContractError("incompatible_output_type")
    if instrument["cost"] != registered["cost"] or adapter["cost"] != _ADAPTER["cost"]:
        raise ContractError("unregistered_cost")
    cost = instrument["cost"] + adapter["cost"]
    if cost > budget:
        raise ContractError("budget_exceeded")
    return {
        "probe": probe,
        "operations": [instrument["id"], adapter["id"]],
        "input_type": instrument["input_type"],
        "output_type": adapter["output_type"],
        "cost": cost,
        "authority": "synthetic_read_only",
    }


def count_to_response(
    raw_count: Any,
    *, references: Sequence[tuple[int, int]] = _REFERENCE_PAIRS,
) -> int:
    """Calibrated strict adapter: no extrapolation and no implicit unit cast."""
    if not isinstance(references, Sequence) or len(references) != len(_REFERENCE_PAIRS):
        raise ContractError("calibration_mismatch")
    for pair, expected in zip(references, _REFERENCE_PAIRS):
        if (not isinstance(pair, Sequence) or len(pair) != len(expected)
                or any(type(value) is not int for value in pair)
                or tuple(pair) != expected):
            raise ContractError("calibration_mismatch")
    if type(raw_count) is not int or raw_count not in (0, 10):
        raise ContractError("unmodeled_outcome")
    return 1 if raw_count == 10 else 0


def _signatures(probes: Sequence[str]) -> dict[tuple[int, ...], list[str]]:
    groups: dict[tuple[int, ...], list[str]] = {}
    for world, predictions in sorted(MODEL_PREDICTIONS.items()):
        signature = tuple(predictions[probe] for probe in probes)
        groups.setdefault(signature, []).append(world)
    return groups


def rank_probe_sets(*, budget: int = 2, max_probes: int = 2) -> list[dict[str, Any]]:
    """Exhaustively rank a tiny declared vocabulary by exact model separation."""
    _bounded_int(budget, field="budget", low=1, high=8)
    _bounded_int(max_probes, field="max_probes", low=1, high=3)
    ranked = []
    initial_entropy = math.log2(len(MODEL_PREDICTIONS))
    for n in range(1, min(max_probes, len(PROBE_OPERATIONS)) + 1):
        for probes in itertools.combinations(sorted(PROBE_OPERATIONS), n):
            chains = [compose_probe(probe, budget=budget) for probe in probes
                      if PROBE_OPERATIONS[probe]["cost"] <= budget]
            if len(chains) != len(probes):
                continue
            cost = sum(chain["cost"] for chain in chains)
            if cost > budget:
                continue
            groups = _signatures(probes)
            residual = sum((len(g) / len(MODEL_PREDICTIONS)) * math.log2(len(g))
                           for g in groups.values())
            information = round(initial_entropy - residual, 10)
            ranked.append({
                "probes": list(probes),
                "chains": chains,
                "cost": cost,
                "distinct_signatures": len(groups),
                "registered_world_count": len(MODEL_PREDICTIONS),
                "separates_all_registered_worlds": len(groups) == len(MODEL_PREDICTIONS),
                "predicted_information_bits": information,
                "information_kind": "noiseless_registered_fixture_entropy",
            })
    ranked.sort(key=lambda row: (
        not row["separates_all_registered_worlds"],
        -row["predicted_information_bits"], row["cost"],
        len(row["probes"]), tuple(row["probes"]),
    ))
    return ranked


def posterior_candidates(observations: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Exact-match likelihoods conditional on the declared, noiseless model class."""
    if not isinstance(observations, (tuple, list)):
        raise ContractError("invalid_observations")
    candidates = sorted(MODEL_PREDICTIONS)
    if any(not isinstance(row, Mapping) or row.get("response") is None
           for row in observations):
        return {"status": "UNRESOLVED_MISSING", "candidates": candidates,
                "model_class_limited": True}
    for row in observations:
        probe = row.get("probe")
        if not isinstance(probe, str) or probe not in PROBE_OPERATIONS:
            raise ContractError("unregistered_probe")
        response = row.get("response")
        if type(response) is not int or response not in (0, 1):
            return {"status": "UNMODELED_OBSERVATION", "candidates": [],
                    "model_class_limited": True}
        candidates = [world for world in candidates
                      if count_to_response(MODEL_PREDICTIONS[world][probe]) == response]
    if not candidates:
        status = "OUT_OF_MODEL"
    elif len(candidates) == 1:
        status = "IDENTIFIED_WITHIN_REGISTERED_MODELS"
    else:
        status = "AMBIGUOUS_WITHIN_REGISTERED_MODELS"
    return {"status": status, "candidates": candidates, "model_class_limited": True}
