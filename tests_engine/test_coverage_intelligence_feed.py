"""Contract tests for ``icarus_engine.intelligence_feed.forecast_spine``.

The adapter is deliberately lossy: forecasts it cannot represent are reported
as ``unprojected`` with a reason, never silently dropped or coerced. These tests
pin the projection, the class fan-out and each documented rejection reason.
"""
from __future__ import annotations

import pytest

from icarus_engine.intelligence_feed import forecast_spine


def _prediction(**overrides):
    value = {
        "prediction_id": "pred-1",
        "producer": "experiment-alpha",
        "source_commit": "a" * 40,
        "target": "direction",
        "reference_value": 24700.0,
        "metadata": {"model": "m1"},
        "probabilities": {"up": 0.6, "down": 0.4},
        "emitted_at": "2026-01-01T00:00:00Z",
        "regime": "trend",
        "horizon_seconds": 300,
        "evidence_ids": ["ev-1"],
        "asset": "NQ",
        "prediction": "up",
        "probability": 0.6,
    }
    value.update(overrides)
    return value


def _row(prediction=None, recorded="2026-01-01T00:00:05Z"):
    return {"prediction": prediction or _prediction(), "recorded_at": recorded}


def _reasons(result):
    return sorted(item["reason"] for item in result["feed"]["unprojected"])


def test_direction_forecast_becomes_one_claim_with_preserved_provenance():
    result = forecast_spine([_row()], as_of=None, window_limited=True)
    assert result["feed"]["prediction_count"] == 1
    assert result["feed"]["projected_prediction_count"] == 1
    assert result["feed"]["unprojected_count"] == 0
    assert result["feed"]["window_limited"] is True
    assert len(result["claims"]) == 1
    claim = result["claims"][0]
    assert claim["source"] == "experiment-alpha"
    assert claim["source_kind"] == "experiment"
    assert claim["stance"] == 1.0
    assert claim["confidence"] == 0.6
    assert claim["evidence_class"] == "derived"
    assert claim["lineage"] == ["ev-1"]
    assert claim["details"]["confidence_is_raw_forecast_probability"] is True
    assert claim["details"]["calibrated_confidence_established"] is False
    assert "NQ:direction:" in claim["semantic_key"]


def test_numeric_targets_are_reported_not_projected():
    result = forecast_spine(
        [_row(_prediction(target="numeric", prediction=0.7))], as_of=None, window_limited=False,
    )
    assert result["claims"] == []
    assert result["feed"]["unprojected_count"] == 1
    assert _reasons(result) == ["NUMERIC_HAS_NO_STANCE_CONTRACT"]


def test_class_forecast_fans_out_every_label_with_signed_stance():
    result = forecast_spine(
        [_row(_prediction(target="class",
                          probabilities={"up": 0.7, "flat": 0.2, "down": 0.1}))],
        as_of=None, window_limited=False,
    )
    assert result["feed"]["projected_prediction_count"] == 1
    labels = [claim["details"]["label"] for claim in result["claims"]]
    assert labels == ["down", "flat", "up"]
    stance = {claim["details"]["label"]: claim["stance"] for claim in result["claims"]}
    assert stance == pytest.approx({"down": -0.8, "flat": -0.6, "up": 0.4})
    assert {claim["confidence"] for claim in result["claims"]} == {0.1, 0.2, 0.7}


def test_receipt_before_emission_is_rejected_as_causally_impossible():
    result = forecast_spine(
        [_row(recorded="2025-12-31T23:59:59Z")], as_of=None, window_limited=False,
    )
    assert result["claims"] == []
    assert _reasons(result) == ["RECEIPT_PRECEDES_EMISSION"]


def test_class_cardinality_and_spine_contract_limits_are_reported():
    too_many = {f"c{i:02d}": 1.0 / 65 for i in range(65)}
    result = forecast_spine(
        [_row(_prediction(target="class", prediction="c00", probabilities=too_many))],
        as_of=None, window_limited=False,
    )
    assert _reasons(result) == ["CLASS_CARDINALITY_EXCEEDS_64"]

    result = forecast_spine(
        [_row(_prediction(regime="r" * 121))], as_of=None, window_limited=False,
    )
    assert _reasons(result) == ["SPINE_CONTRACT_LIMIT"]


def test_feed_metadata_declares_its_limits_and_rejects_outcomes():
    result = forecast_spine([], as_of=None, window_limited=True)
    feed = result["feed"]
    assert feed["storage"] == "CANONICAL_LEARNING_LEDGER"
    assert feed["prediction_count"] == 0
    assert feed["projected_prediction_count"] == 0
    assert feed["unprojected"] == []
    assert feed["outcomes_used_for_claims"] is False
    assert feed["source_identity_is_not_source_attestation"] is True
    assert result["execution_authorized"] is False
    assert result["production_decision_authorized"] is False


def test_as_of_boundary_applies_to_the_returned_claims_too():
    # snapshot(as_of=...) filters claim_count to 0 for a boundary before the
    # forecast was emitted, but the adapter then replaces result["claims"] with
    # every projected claim. A caller reading the list sees claims the snapshot
    # says are not causally available yet.
    result = forecast_spine([_row()], as_of="2025-12-31T00:00:00Z", window_limited=False)
    assert result["claim_count"] == 0
    assert result["claims"] == []


def test_malformed_forecast_rows_are_reported_not_raised():
    # One truncated forecast must become an explicit unprojected entry; before,
    # a missing key raised KeyError and aborted the whole feed.
    row = _row()
    row["prediction"].pop("probabilities")
    result = forecast_spine([row], as_of=None, window_limited=False)
    assert result["feed"]["projected_prediction_count"] == 0
    assert result["feed"]["unprojected"] == [{
        "prediction_id": "pred-1",
        "source": "experiment-alpha",
        "reason": "MALFORMED_FORECAST_ROW",
    }]


@pytest.mark.parametrize("patch", [
    {"horizon_seconds": "300"},
    {"horizon_seconds": 0},
    {"horizon_seconds": True},
    {"probability": float("nan")},
    {"probability": 2.0},
    {"probability": "0.6"},
    {"emitted_at": "not-a-time"},
    {"evidence_ids": [123]},
    {"target": "mystery"},
    {"target": "class", "probabilities": {}},
    {"target": "class", "prediction": "absent"},
    {"target": "class", "prediction": ["up"]},
    {"target": "class", "prediction": 1},
    {"target": "class", "probabilities": {"up": 1.5, "down": 0.0}},
    {"target": "class", "probabilities": {"up": 1.0}},
    {"target": "direction", "prediction": ["up"]},
    {"target": "direction", "reference_value": "close"},
    {"asset": None},
])
def test_malformed_values_are_reported_not_raised(patch):
    # Every one of these used to escape as ValueError/TypeError/KeyError and
    # abort the whole feed after the first bad row was reached.
    result = forecast_spine([_row(_prediction(**patch))], as_of=None, window_limited=False)
    assert result["claims"] == []
    assert result["feed"]["projected_prediction_count"] == 0
    assert _reasons(result) == ["MALFORMED_FORECAST_ROW"]


def test_invalid_recorded_at_is_reported_not_raised():
    result = forecast_spine([_row(recorded="not-a-time")], as_of=None, window_limited=False)
    assert result["claims"] == []
    assert _reasons(result) == ["MALFORMED_FORECAST_ROW"]


def test_event_probability_is_p_true_for_both_stances():
    # The fabric scores event probability as P(true); a false event must carry
    # 1 - p of confidence in its negative stance, or consensus is double-counted.
    true = forecast_spine([_row(_prediction(target="event", prediction=True, probability=0.8))],
                          as_of=None, window_limited=False)["claims"][0]
    assert (true["stance"], true["confidence"]) == pytest.approx((1.0, 0.8))
    false = forecast_spine([_row(_prediction(target="event", prediction=False, probability=0.7))],
                           as_of=None, window_limited=False)["claims"][0]
    assert false["stance"] == -1.0
    assert false["confidence"] == pytest.approx(0.3)


def test_projected_count_counts_rows_that_produced_claims():
    good = _row()
    bad = _row(_prediction(probability="0.6"))
    result = forecast_spine([good, bad], as_of=None, window_limited=False)
    assert result["feed"]["prediction_count"] == 2
    assert result["feed"]["projected_prediction_count"] == 1
    assert result["feed"]["unprojected_count"] == 1
    assert len(result["claims"]) == 1
