"""Independent synthetic evaluator, admission guard and frozen research receipts.

No production authority, external IO beyond an explicitly requested JSON receipt,
provider calls, clocks, random sampling, broker interfaces or model training.
"""
from __future__ import annotations

import json
import os
import tempfile
from copy import deepcopy
from pathlib import Path
from typing import Any
from collections.abc import Mapping, Sequence

from .kernel import (
    ContractError, MODEL_PREDICTIONS, PROBE_OPERATIONS, compose_probe,
    count_to_response, digest_payload, posterior_candidates, rank_probe_sets,
)

SCHEMA = "icarus-synthesis-offline-challenge-v1"
_MAX_RECEIPT_BYTES = 65536


class AdmissionError(ContractError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _tick(value: Any, name: str) -> int:
    if type(value) is not int or not 0 <= value <= 100:
        raise AdmissionError(f"invalid_{name}")
    return value


class SyntheticEvaluator:
    """Hidden-world fixture is held outside the public planner inputs.

    This is an API-level separation, NOT cryptographic or adversarial secrecy.
    It creates no real observations and cannot validate causal mechanisms.
    """

    def __init__(self, *, hidden_world: str, seed: int = 17):
        if hidden_world not in MODEL_PREDICTIONS:
            raise ContractError("unregistered_hidden_fixture")
        if type(seed) is not int or not 0 <= seed <= 1_000_000:
            raise ContractError("invalid_seed")
        self._hidden_world = hidden_world
        self._seed = seed

    def observe(self, probe: str) -> dict[str, Any]:
        compose_probe(probe, budget=2)
        observed = {"x": 3, "z": 4, "xz": 5}[probe]
        return {
            "probe": probe,
            "raw_count": MODEL_PREDICTIONS[self._hidden_world][probe],
            "unit": "synthetic.count.v1",
            "observed_at": observed,
            "received_at": observed + 1,
            "source_id": "synthetic:fixture-v1",
            "ancestry": [f"synthetic:seed-{self._seed}:probe-{probe}"],
            "authority": "read_only",
            "source_class": "synthetic",
            "visibility": "synthetic",
        }


def admit_observation(
    observation: Mapping[str, Any], *, cutoff: int,
    seen_ancestry: set[str] | None = None,
) -> dict[str, Any]:
    """Enforce temporal, provenance, unit and authority gates before interpretation.

    `seen_ancestry` changes only after successful complete validation.
    """
    _tick(cutoff, "cutoff")
    if not isinstance(observation, Mapping):
        raise AdmissionError("invalid_observation")
    probe = observation.get("probe")
    if probe not in PROBE_OPERATIONS:
        raise AdmissionError("unregistered_probe")
    if observation.get("authority") != "read_only":
        raise AdmissionError("unauthorized")
    if (observation.get("source_class") != "synthetic"
            or observation.get("visibility") != "synthetic"):
        raise AdmissionError("incompatible_source_class")
    if observation.get("unit") != "synthetic.count.v1":
        raise AdmissionError("wrong_unit")
    source_id = observation.get("source_id")
    if not isinstance(source_id, str) or not source_id.startswith("synthetic:"):
        raise AdmissionError("missing_identity")
    if len(source_id) > 160:
        raise AdmissionError("identity_resource_cap")
    ancestry = observation.get("ancestry")
    if (not isinstance(ancestry, (tuple, list)) or not ancestry
            or any(not isinstance(x, str) or not x.strip() for x in ancestry)):
        raise AdmissionError("missing_identity")
    if len(ancestry) > 12 or any(len(x) > 160 for x in ancestry):
        raise AdmissionError("identity_resource_cap")
    if len(set(ancestry)) != len(ancestry):
        raise AdmissionError("duplicate_ancestry")
    seen = seen_ancestry if seen_ancestry is not None else set()
    if any(x in seen for x in ancestry):
        raise AdmissionError("duplicate_ancestry")
    observed_at = _tick(observation.get("observed_at"), "observed_at")
    received_at = _tick(observation.get("received_at"), "received_at")
    if received_at < observed_at:
        raise AdmissionError("temporal_order")
    if observed_at > cutoff or received_at > cutoff:
        raise AdmissionError("future_evidence")
    if "raw_count" not in observation or observation["raw_count"] is None:
        raise AdmissionError("missing_observation")
    try:
        response = count_to_response(observation["raw_count"])
    except ContractError as exc:
        raise AdmissionError("unmodeled_outcome") from exc
    seen.update(ancestry)
    return {
        "probe": probe, "response": response,
        "raw_count": observation["raw_count"],
        "unit": "synthetic.binary.v1",
        "observed_at": observed_at, "received_at": received_at,
        "source_id": source_id, "ancestry": sorted(ancestry),
    }


def _sequence_reason(records: Sequence[Mapping[str, Any]], *, cutoff: int) -> str | None:
    seen: set[str] = set()
    for row in records:
        try:
            admit_observation(row, cutoff=cutoff, seen_ancestry=seen)
        except AdmissionError as exc:
            return exc.code
    return None


def minimize_duplicate_counterexample(
    records: Sequence[Mapping[str, Any]], *, cutoff: int,
) -> list[dict[str, Any]]:
    """Deletion-minimize one exact admission failure (duplicate ancestry)."""
    if len(records) > 12:
        raise ContractError("counterexample_resource_cap")
    kept = [deepcopy(dict(row)) for row in records]
    if _sequence_reason(kept, cutoff=cutoff) != "duplicate_ancestry":
        raise ContractError("not_a_duplicate_counterexample")
    changed = True
    while changed:
        changed = False
        for idx in range(len(kept)):
            trial = kept[:idx] + kept[idx + 1:]
            if _sequence_reason(trial, cutoff=cutoff) == "duplicate_ancestry":
                kept = trial
                changed = True
                break
    return kept


def _outcome_for(evaluator: SyntheticEvaluator, probes: list[str], cutoff: int) -> dict[str, Any]:
    seen: set[str] = set()
    admitted = [admit_observation(evaluator.observe(probe), cutoff=cutoff,
                                  seen_ancestry=seen) for probe in probes]
    return {"observations": admitted, "posterior": posterior_candidates(admitted)}


def _content(receipt: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in receipt.items() if key != "receipt_id"}


def run_challenge(
    *, hidden_world: str = "W11", cutoff: int = 10, seed: int = 17,
    source_ref: str = "unverified-local",
) -> dict[str, Any]:
    """Execute a bounded fixture; hidden fixture identity is not in the receipt."""
    _tick(cutoff, "cutoff")
    if not isinstance(source_ref, str) or not 1 <= len(source_ref) <= 120:
        raise ContractError("invalid_source_ref")
    evaluator = SyntheticEvaluator(hidden_world=hidden_world, seed=seed)
    ranked = rank_probe_sets(budget=2, max_probes=2)
    selected = deepcopy(ranked[0])
    outcome = _outcome_for(evaluator, selected["probes"], cutoff)
    combined = _outcome_for(evaluator, ["xz"], cutoff)
    round_robin = _outcome_for(evaluator, ["x", "z"], cutoff)
    # A reproducible invalid sequence: two observations share the same parent.
    raw_x = evaluator.observe("x")
    negative = minimize_duplicate_counterexample(
        [evaluator.observe("z"), raw_x, deepcopy(raw_x)], cutoff=cutoff,
    )
    content = {
        "schema_version": SCHEMA,
        "grade": "synthetic_fixture_only",
        "status": "RESEARCH_FIXTURE_ONLY",
        "authority": {
            "execution_authorized": False,
            "production_decision_authorized": False,
            "provider_collection_authorized": False,
            "deployment_authorized": False,
        },
        "frozen": {
            "source_ref": source_ref, "seed": seed, "cutoff_tick": cutoff,
            "model_digest": digest_payload(MODEL_PREDICTIONS),
            "catalog_digest": digest_payload(PROBE_OPERATIONS),
            "cost_budget": 2,
            "max_probes": 2,
        },
        "selected": selected,
        "admitted_observations": outcome["observations"],
        "posterior": outcome["posterior"],
        "negative_counterexample": {
            "failure_code": "duplicate_ancestry", "records": negative,
            "scope": "deletion_minimal_under_registered_admission_rule",
        },
        "comparators": {
            "single_combined": {
                "probes": ["xz"], "cost": 2,
                "remaining": len(combined["posterior"]["candidates"]),
                "status": combined["posterior"]["status"],
            },
            "round_robin": {
                "probes": ["x", "z"], "cost": 2,
                "remaining": len(round_robin["posterior"]["candidates"]),
                "status": round_robin["posterior"]["status"],
            },
        },
        "limitations": [
            "only_registered_noiseless_synthetic_models",
            "true_world_hidden_from_planner_not_cryptographically_blinded",
            "no_real_causal_identification_or_trading_evidence",
            "no_independent_human_or_agent_review_in_this_receipt",
            "digest_integrity_not_authenticity",
        ],
    }
    content["receipt_id"] = digest_payload(content)
    return content


def verify_receipt(receipt: Mapping[str, Any]) -> bool:
    """Validate canonical integrity and known receipt invariants, not signature."""
    try:
        if not isinstance(receipt, Mapping) or receipt.get("schema_version") != SCHEMA:
            return False
        expected_keys = {
            "schema_version", "grade", "status", "authority", "frozen",
            "selected", "admitted_observations", "posterior",
            "negative_counterexample", "comparators", "limitations",
            "receipt_id",
        }
        if set(receipt) != expected_keys:
            return False
        if receipt.get("receipt_id") != digest_payload(_content(receipt)):
            return False
        if (receipt.get("grade") != "synthetic_fixture_only"
                or receipt.get("status") != "RESEARCH_FIXTURE_ONLY"):
            return False
        expected_authority = {
            "execution_authorized": False,
            "production_decision_authorized": False,
            "provider_collection_authorized": False,
            "deployment_authorized": False,
        }
        if receipt.get("authority") != expected_authority:
            return False
        frozen = receipt["frozen"]
        if (not isinstance(frozen.get("source_ref"), str)
                or not 1 <= len(frozen["source_ref"]) <= 120):
            return False
        if (frozen["model_digest"] != digest_payload(MODEL_PREDICTIONS)
                or frozen["catalog_digest"] != digest_payload(PROBE_OPERATIONS)
                or frozen["cost_budget"] != 2 or frozen["max_probes"] != 2):
            return False
        if receipt["selected"] != rank_probe_sets(budget=2, max_probes=2)[0]:
            return False
        seen: set[str] = set()
        admitted = receipt["admitted_observations"]
        if len(admitted) != len(receipt["selected"]["probes"]):
            return False
        # Validate only the normalized shape recorded after admission;
        # its producer identity and time are retained, never inferred.
        for actual, expected_probe in zip(admitted, receipt["selected"]["probes"]):
            if actual.get("probe") != expected_probe or actual.get("unit") != "synthetic.binary.v1":
                return False
            original = dict(actual, unit="synthetic.count.v1", authority="read_only",
                            source_class="synthetic", visibility="synthetic")
            if admit_observation(original, cutoff=frozen["cutoff_tick"],
                                 seen_ancestry=seen) != actual:
                return False
        if receipt["posterior"] != posterior_candidates(admitted):
            return False
        # Check comparator semantics as well as its digest; the digest alone
        # cannot detect a recomputed checksum over a fabricated comparison.
        candidates = receipt["posterior"]["candidates"]
        if len(candidates) != 1:
            return False
        implied_world = candidates[0]
        combined_response = count_to_response(MODEL_PREDICTIONS[implied_world]["xz"])
        combined_posterior = posterior_candidates(
            [{"probe": "xz", "response": combined_response}]
        )
        expected_comparators = {
            "single_combined": {
                "probes": ["xz"], "cost": 2,
                "remaining": len(combined_posterior["candidates"]),
                "status": combined_posterior["status"],
            },
            "round_robin": {
                "probes": ["x", "z"], "cost": 2,
                "remaining": len(candidates),
                "status": receipt["posterior"]["status"],
            },
        }
        if receipt.get("comparators") != expected_comparators:
            return False
        negative = receipt["negative_counterexample"]
        if negative["failure_code"] != "duplicate_ancestry":
            return False
        if negative["records"] != minimize_duplicate_counterexample(
                negative["records"], cutoff=frozen["cutoff_tick"]):
            return False
        if len(negative["records"]) != 2:
            return False
        return True
    except (ContractError, AdmissionError, ValueError, KeyError, TypeError, AttributeError):
        return False


def write_receipt(path: str | Path, receipt: Mapping[str, Any]) -> bool:
    """Write JSON once; identical retries succeed; conflicting overwrites fail.

    Returns True only when a new file was created. This is an offline artifact,
    not an AION, owner-actions, or DAEDALUS research promotion.
    """
    if not verify_receipt(receipt):
        raise ContractError("invalid_receipt")
    raw = (json.dumps(receipt, ensure_ascii=True, allow_nan=False,
                      sort_keys=True, indent=2) + "\n").encode("utf-8")
    if len(raw) > _MAX_RECEIPT_BYTES:
        raise ContractError("receipt_resource_cap")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    # Write to a unique sibling first, then atomically link it into place.
    # A crash before link leaves no published receipt; after link it leaves a
    # complete file. This intentionally fails closed on non-hardlinking FS.
    temporary_name = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", prefix=".icarus-synthesis-", suffix=".tmp",
            dir=target.parent, delete=False,
        ) as stream:
            temporary_name = stream.name
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temporary_name, target)
        except FileExistsError:
            if target.read_bytes() == raw:
                return False
            raise FileExistsError("receipt_conflict") from None
    finally:
        if temporary_name is not None:
            Path(temporary_name).unlink(missing_ok=True)
    return True


def verify_receipt_file(path: str | Path) -> bool:
    """Bounded independent-process revalidation of a published JSON receipt."""
    try:
        target = Path(path)
        if target.stat().st_size > _MAX_RECEIPT_BYTES:
            return False
        with target.open("rb") as stream:
            raw = stream.read(_MAX_RECEIPT_BYTES + 1)
        if len(raw) > _MAX_RECEIPT_BYTES:
            return False
        receipt = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return False
    return verify_receipt(receipt)
