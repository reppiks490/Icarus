"""Admission regressions for AURA's declared point-in-time observation contract."""
from copy import deepcopy
import hashlib
import itertools
import json

import pytest

from icarus_engine.ascendancy.aura_temporal import validate_observation_rows


def _rows():
    return [
        {
            "sample_id": f"{instrument}-{decision}",
            "instrument": instrument,
            "observed_at": decision - 3,
            "available_at": decision - 2,
            "local_received_at": decision - 1,
            "decision_at": decision,
            "label_end_at": decision + 30,
            "label_available_at": decision + 31,
            "label_received_at": decision + 32,
            "features": {"momentum": float(index), "volume": index + 1},
            "label": float(index) / 10,
        }
        for decision in (100, 160)
        for index, instrument in enumerate(("AAA", "BBB"))
    ]


def _validate(rows=None, **kwargs):
    return validate_observation_rows(
        _rows() if rows is None else rows, evaluation_as_of=300, **kwargs
    )


def _digest(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def test_future_labels_are_evaluation_data_after_their_actual_declared_receipt():
    rows = _rows()
    assert all(row["label_end_at"] > row["decision_at"] for row in rows)
    witness = validate_observation_rows(rows, evaluation_as_of=192)
    assert witness["row_count"] == 4
    assert witness["decision_group_count"] == 2
    assert witness["instrument_count"] == 2
    assert witness["first_decision_at"] == 100
    assert witness["last_decision_at"] == 160
    assert witness["last_label_received_at"] == 192
    assert witness["minimum_intergroup_gap_seconds"] == 30
    with pytest.raises(ValueError, match="label timestamps"):
        validate_observation_rows(rows, evaluation_as_of=191)


def test_equal_feature_receipt_and_decision_is_accepted_but_label_is_strictly_future():
    rows = _rows()
    for row in rows:
        row["observed_at"] = row["available_at"] = row["local_received_at"] = row["decision_at"]
        row["label_available_at"] = row["label_received_at"] = row["label_end_at"]
    assert _validate(rows)["row_count"] == 4
    rows[0]["label_end_at"] = rows[0]["decision_at"]
    with pytest.raises(ValueError, match="label timestamps"):
        _validate(rows)


@pytest.mark.parametrize("patch", [
    {"observed_at": 99},
    {"available_at": 100},
    {"local_received_at": 101},
    {"decision_at": 98},
])
def test_feature_event_publication_and_local_arrival_must_all_precede_decision(patch):
    rows = _rows()
    rows[0].update(patch)
    with pytest.raises(ValueError, match="feature timestamps"):
        _validate(rows)


@pytest.mark.parametrize("patch", [
    {"label_end_at": 100},
    {"label_end_at": 132},
    {"label_available_at": 129},
    {"label_received_at": 130},
    {"label_available_at": 400, "label_received_at": 401},
    {"label_received_at": 301},
])
def test_label_event_publication_and_arrival_order_is_enforced(patch):
    rows = _rows()
    rows[0].update(patch)
    with pytest.raises(ValueError, match="label timestamps"):
        _validate(rows)


@pytest.mark.parametrize("field", [
    "observed_at", "available_at", "local_received_at", "decision_at",
    "label_end_at", "label_available_at", "label_received_at",
])
@pytest.mark.parametrize("value", [True, 100.0])
def test_every_clock_requires_an_actual_integer_not_bool_or_numeric_coercion(field, value):
    rows = _rows()
    rows[0][field] = value
    with pytest.raises(ValueError, match="integer UTC epoch seconds"):
        _validate(rows)


@pytest.mark.parametrize("value", [None, "100", -1, 253402300800, float("inf"), float("nan")])
def test_malformed_and_out_of_range_timestamps_are_refused(value):
    rows = _rows()
    rows[0]["observed_at"] = value
    with pytest.raises(ValueError, match="integer UTC epoch seconds"):
        _validate(rows)


@pytest.mark.parametrize("name,value", [
    ("evaluation_as_of", True), ("evaluation_as_of", 300.0),
    ("evaluation_as_of", -1), ("evaluation_as_of", 253402300800),
    ("embargo_seconds", True), ("embargo_seconds", 1.0),
    ("embargo_seconds", -1), ("embargo_seconds", 31536001),
])
def test_cutoff_and_embargo_are_strict_bounded_integers(name, value):
    kwargs = {"evaluation_as_of": 300, name: value}
    with pytest.raises(ValueError, match=name):
        validate_observation_rows(_rows(), **kwargs)


def test_embargo_uses_actual_label_horizons_and_accepts_exact_boundary():
    witness = _validate(embargo_seconds=30)
    assert witness["embargo_seconds"] == 30
    assert witness["minimum_intergroup_gap_seconds"] == 30
    with pytest.raises(ValueError, match="overlap or violate embargo"):
        _validate(embargo_seconds=31)


def test_latest_label_endpoint_in_a_cross_section_controls_overlap():
    rows = _rows()
    rows[1].update(label_end_at=160, label_available_at=161, label_received_at=162)
    assert _validate(rows)["minimum_intergroup_gap_seconds"] == 0
    rows[1]["label_end_at"] = 161
    with pytest.raises(ValueError, match="overlap or violate embargo"):
        _validate(rows)


def test_single_decision_group_has_no_invented_intergroup_gap():
    witness = _validate(_rows()[:2], embargo_seconds=30)
    assert witness["decision_group_count"] == 1
    assert witness["minimum_intergroup_gap_seconds"] is None


def test_duplicate_sample_id_is_rejected_even_across_instruments_and_times():
    rows = _rows()
    rows[-1]["sample_id"] = rows[0]["sample_id"]
    with pytest.raises(ValueError, match="duplicate sample_id"):
        _validate(rows)


def test_same_instrument_decision_cannot_be_duplicated_with_another_sample_id_or_case():
    rows = _rows()
    rows[1]["instrument"] = "aaa"
    with pytest.raises(ValueError, match="duplicate instrument/decision_at"):
        _validate(rows)


@pytest.mark.parametrize("rows", [None, {}, "rows", b"rows", [], (), [None], [[]], [5]])
def test_invalid_containers_and_empty_or_nonobject_rows_fail_without_dropping(rows):
    with pytest.raises(ValueError):
        validate_observation_rows(rows, evaluation_as_of=300)


def test_generator_is_not_consumed_as_an_unbounded_input():
    def fail_on_consumption():
        raise AssertionError("generator must not be consumed")
    rows = (fail_on_consumption() for _ in itertools.count())
    with pytest.raises(ValueError, match="list or tuple"):
        validate_observation_rows(rows, evaluation_as_of=300)


def test_row_count_bound_precedes_row_processing():
    with pytest.raises(ValueError, match="between 1 and 20000"):
        validate_observation_rows([None] * 20001, evaluation_as_of=300)


@pytest.mark.parametrize("field", list(_rows()[0]))
def test_each_required_field_is_required(field):
    rows = _rows()
    del rows[0][field]
    with pytest.raises(ValueError, match="exact AURA observation keys"):
        _validate(rows)


def test_unknown_row_fields_cannot_silently_change_the_contract():
    rows = _rows()
    rows[0]["prediction"] = 999
    with pytest.raises(ValueError, match="exact AURA observation keys"):
        _validate(rows)


@pytest.mark.parametrize("value", ["", " AAA", "AAA ", "A\nB", "A\x00B", "x" * 129, 12])
def test_identities_are_nonblank_bounded_canonical_strings(value):
    rows = _rows()
    rows[0]["instrument"] = value
    with pytest.raises(ValueError, match="instrument"):
        _validate(rows)


@pytest.mark.parametrize("features", [
    None, [], {}, {str(i): 1.0 for i in range(9)},
    {"x": True}, {"x": "1"}, {"x": None}, {"x": float("nan")},
    {"x": float("inf")}, {"x": 10 ** 1000}, {" ": 1.0}, {1: 1.0},
])
def test_features_are_a_bounded_map_of_named_finite_numbers(features):
    rows = _rows()
    rows[0]["features"] = features
    with pytest.raises(ValueError, match="features"):
        _validate(rows)


@pytest.mark.parametrize("label", [True, "1", None, float("nan"), float("inf"), 10 ** 1000])
def test_labels_are_finite_numbers(label):
    rows = _rows()
    rows[0]["label"] = label
    with pytest.raises(ValueError, match="label"):
        _validate(rows)


def test_witness_is_order_stable_and_does_not_mutate_rows_or_nested_features():
    rows = _rows()
    before = deepcopy(rows)
    witness = _validate(rows)
    reordered = list(reversed(deepcopy(rows)))
    for row in reordered:
        row["features"] = dict(reversed(list(row["features"].items())))
    reordered_before = deepcopy(reordered)
    assert _validate(tuple(reordered)) == witness
    assert rows == before
    assert reordered == reordered_before


def test_full_row_content_and_evaluation_rules_are_bound_by_the_witness():
    rows = _rows()
    witness = _validate(rows)
    rows[0]["features"]["momentum"] = 999.0
    changed = _validate(rows)
    assert changed["rows_sha256"] != witness["rows_sha256"]
    assert changed["witness_sha256"] != witness["witness_sha256"]
    assert changed["rules_sha256"] == witness["rules_sha256"]
    adjusted = _validate(embargo_seconds=1)
    assert adjusted["rows_sha256"] == witness["rows_sha256"]
    assert adjusted["witness_sha256"] != witness["witness_sha256"]


def test_hash_does_not_collapse_distinct_finite_integers_to_float_precision():
    rows = _rows()
    rows[0]["features"]["momentum"] = 2 ** 53
    witness = _validate(rows)
    rows[0]["features"]["momentum"] += 1
    assert _validate(rows)["rows_sha256"] != witness["rows_sha256"]


def test_receipt_is_json_safe_and_does_not_overstate_declared_timing_validation():
    witness = _validate()
    assert witness["schema_version"] == "icarus-aura-temporal-witness-v1"
    assert witness["scope"] == "DECLARED_TEMPORAL_CONTRACT_ONLY"
    assert witness["execution_authorized"] is False
    assert witness["production_decision_authorized"] is False
    assert witness["source_authenticity_verified"] is False
    assert witness["feature_generation_causality_verified"] is False
    assert witness["statistical_independence_verified"] is False
    assert all(witness["checks"].values())
    assert json.loads(json.dumps(witness, allow_nan=False)) == witness
    body = {key: value for key, value in witness.items() if key != "witness_sha256"}
    assert _digest(body) == witness["witness_sha256"]
