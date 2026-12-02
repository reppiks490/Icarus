"""Read-only projection of canonical forecasts into the Unified Spine.

The learning ledger owns durability and first-receipt time. This adapter adds
no scheduler, forecast store, inferred market observations or outcome feedback.
Source-scoped semantics prevent unrelated labels/revisions becoming consensus.

Malformed ledger rows are reported as ``MALFORMED_FORECAST_ROW`` in
``feed.unprojected`` rather than aborting the whole projection: one truncated
or hand-edited forecast must not hide every valid forecast behind it. Column
contracts mirror ``learning_fabric._normalize_prediction`` where this adapter
depends on the same field (target enum, positive integer horizon, finite
probability, parseable instants, string evidence).
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Mapping, Sequence

from .unified_intelligence import IntelligenceClaim, UnifiedIntelligenceSpine
from .unified_intelligence import _parse_time

_REQUIRED = ("prediction", "prediction_id", "producer", "target", "probabilities",
             "probability", "regime", "evidence_ids", "emitted_at", "asset",
             "source_commit", "reference_value", "metadata", "horizon_seconds")
_TARGETS = {"direction", "class", "numeric", "event"}


def _finite_number(value: Any) -> bool:
    return (not isinstance(value, bool) and isinstance(value, (int, float))
            and math.isfinite(float(value)))


def _non_empty_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _malformed(pred: Any, row: Any) -> str | None:
    """Return the malformed reason for one row, or None when it is projectable."""
    if not isinstance(pred, Mapping) or not isinstance(row, Mapping) or "recorded_at" not in row:
        return "MALFORMED_FORECAST_ROW"
    try:
        _parse_time(row["recorded_at"], "recorded_at")
        _parse_time(pred.get("emitted_at"), "emitted_at")
    except (TypeError, ValueError):
        return "MALFORMED_FORECAST_ROW"
    if any(key not in pred for key in _REQUIRED):
        return "MALFORMED_FORECAST_ROW"
    if not all(_non_empty_text(pred[key]) for key in
               ("prediction_id", "producer", "asset", "source_commit")):
        return "MALFORMED_FORECAST_ROW"
    if not isinstance(pred["target"], str) or pred["target"] not in _TARGETS:
        return "MALFORMED_FORECAST_ROW"
    horizon = pred["horizon_seconds"]
    if isinstance(horizon, bool) or not isinstance(horizon, int) or not 1 <= horizon <= 31_536_000:
        return "MALFORMED_FORECAST_ROW"
    if not isinstance(pred["regime"], str) or len(pred["regime"]) > 128:
        return "MALFORMED_FORECAST_ROW"
    evidence = pred["evidence_ids"]
    if (not isinstance(evidence, (list, tuple)) or len(evidence) > 128
            or any(not isinstance(item, str) for item in evidence)):
        return "MALFORMED_FORECAST_ROW"
    if not isinstance(pred["metadata"], Mapping):
        return "MALFORMED_FORECAST_ROW"
    labels = pred["probabilities"]
    if not isinstance(labels, Mapping):
        return "MALFORMED_FORECAST_ROW"
    if any(not isinstance(key, str) or not _finite_number(value)
           or not 0.0 <= float(value) <= 1.0 for key, value in labels.items()):
        return "MALFORMED_FORECAST_ROW"
    target = pred["target"]
    probability = pred["probability"]
    if not _finite_number(probability) or not 0.0 <= float(probability) <= 1.0:
        return "MALFORMED_FORECAST_ROW"
    if target == "class":
        if len(labels) < 2 or sum(float(value) for value in labels.values()) <= 0:
            return "MALFORMED_FORECAST_ROW"
        if (not isinstance(pred["prediction"], str)
                or pred["prediction"] not in labels):
            return "MALFORMED_FORECAST_ROW"
    else:
        if target == "direction":
            if (not isinstance(pred["prediction"], str)
                    or pred["prediction"] not in {"up", "down", "flat"}):
                return "MALFORMED_FORECAST_ROW"
            if not _finite_number(pred["reference_value"]):
                return "MALFORMED_FORECAST_ROW"
        elif target == "event" and type(pred["prediction"]) is not bool:
            return "MALFORMED_FORECAST_ROW"
        elif target == "numeric" and not _finite_number(pred["prediction"]):
            return "MALFORMED_FORECAST_ROW"
    return None


def _unprojected(pred: Any, reason: str) -> dict[str, Any]:
    identity = pred if isinstance(pred, Mapping) else {}
    return {
        "prediction_id": str(identity.get("prediction_id") or "unknown"),
        "source": str(identity.get("producer") or "unknown"),
        "reason": reason,
    }


def forecast_spine(rows: Sequence[Mapping[str, Any]], *, as_of: str,
                   window_limited: bool) -> dict[str, Any]:
    spine = UnifiedIntelligenceSpine()
    claims, unprojected = [], []
    projected_rows = 0
    for row in rows:
        pred = row.get("prediction") if isinstance(row, Mapping) else None
        malformed = _malformed(pred, row)
        if malformed:
            unprojected.append(_unprojected(pred, malformed))
            continue
        target = pred["target"]
        labels = pred["probabilities"]
        reason = ("RECEIPT_PRECEDES_EMISSION" if _parse_time(row["recorded_at"], "recorded_at") <
                  _parse_time(pred["emitted_at"], "emitted_at") else
                  "NUMERIC_HAS_NO_STANCE_CONTRACT" if target == "numeric" else
                  "CLASS_CARDINALITY_EXCEEDS_64" if len(labels) > 64 else
                  "SPINE_CONTRACT_LIMIT" if len(pred["regime"]) > 120 or
                  any(len(item) > 240 for item in pred["evidence_ids"]) else None)
        if reason:
            unprojected.append(_unprojected(pred, reason))
            continue
        try:
            # Exact revision, original target definition and observation instant all
            # remain separate until an independently validated comparability adapter exists.
            scope = {k: pred[k] for k in ("producer", "source_commit", "target",
                                         "reference_value", "metadata")}
            scope["class_labels"] = sorted(labels)
            digest = hashlib.sha256(json.dumps(scope, sort_keys=True, separators=(",", ":"),
                                              allow_nan=False).encode()).hexdigest()
            key = f"{pred['asset']}:{target}:{digest}:{pred['emitted_at']}"
            if target == "class":
                propositions = [(label, 2 * probability - 1, probability)
                                for label, probability in sorted(labels.items())]
            else:
                if target == "direction":
                    stance = {"up": 1.0, "down": -1.0, "flat": 0.0}[pred["prediction"]]
                    confidence = pred["probability"]
                else:
                    # Event probability is P(true): a false event's confidence in
                    # its negative stance is 1 - p, matching the learning fabric.
                    stance = 1.0 if pred["prediction"] else -1.0
                    confidence = (pred["probability"] if pred["prediction"]
                                  else 1.0 - pred["probability"])
                propositions = [("", stance, confidence)]
            row_claims = []
            for label, stance, confidence in propositions:
                claim = IntelligenceClaim(
                    source=pred["producer"], source_kind="experiment",
                    semantic_key=key + (":" + label if label else ""),
                    stance=stance, confidence=confidence, evidence_class="derived",
                    observed_at=pred["emitted_at"], received_at=row["recorded_at"],
                    regime=pred["regime"], horizon_seconds=pred["horizon_seconds"],
                    lineage=tuple(pred["evidence_ids"]),
                    falsifiers=("A matured outcome contradicts this forecast proposition.",),
                    details={"prediction_id": pred["prediction_id"], "asset": pred["asset"],
                             "source_commit": pred["source_commit"], "label": label,
                             "source_revision_verified": False,
                             "confidence_is_raw_forecast_probability": True,
                             "calibrated_confidence_established": False,
                             "adapter": "canonical-learning-forecast-v1"},
                )
                receipt = spine.ingest(claim)
                row_claims.append({"claim_id": receipt["claim_id"], **claim.normalized()})
        except (KeyError, TypeError, ValueError, ArithmeticError):
            unprojected.append(_unprojected(pred, "MALFORMED_FORECAST_ROW"))
            continue
        if not row_claims:
            unprojected.append(_unprojected(pred, "MALFORMED_FORECAST_ROW"))
            continue
        claims.extend(row_claims)
        projected_rows += 1
    result = spine.snapshot(as_of=as_of)
    if as_of is not None:
        # Mirror the spine's causality rule, so the list does not expose claims
        # the snapshot reports as not yet available.
        boundary = _parse_time(as_of, "as_of")
        claims = [
            claim for claim in claims
            if _parse_time(str(claim["observed_at"]), "observed_at") <= boundary
            and _parse_time(str(claim["received_at"]), "received_at") <= boundary
        ]
    result["claims"] = claims
    result["feed"] = {
        "storage": "CANONICAL_LEARNING_LEDGER",
        "prediction_count": len(rows), "projected_prediction_count": projected_rows,
        "unprojected_count": len(unprojected), "unprojected": unprojected,
        "window_limited": window_limited,
        "scope": "BOUNDED_CAUSALLY_AVAILABLE_FORECAST_WINDOW",
        "source_semantics": "SOURCE_AND_REVISION_SCOPED_NO_ASSUMED_COMPARABILITY",
        "durable_first_receipt_time": True, "outcomes_used_for_claims": False,
        "source_identity_is_not_source_attestation": True,
        "automatic_feed": "EXISTING_LEARNING_HARVEST_AND_FORECAST_WRITES",
    }
    return result
