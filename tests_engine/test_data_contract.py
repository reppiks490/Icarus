"""Shared minimum-data-contract declarations and typed refusals."""
from __future__ import annotations

import pytest

from icarus_engine.data_contract import (
    CONTRACT_SCHEMA,
    DataContractError,
    parse_data_contract,
    require_data_contract,
    validate_data_contract,
)


def _contract(**overrides):
    contract = {
        "schema_version": CONTRACT_SCHEMA,
        "name": "nq-research-bars",
        "required_fields": ["open", "high", "low", "close"],
        "numeric_fields": ["open", "high", "low", "close"],
        "min_observations": 2,
        "max_age_seconds": 120,
        "required_capabilities": ["sub_bar_timing"],
        "timestamp_field": "timestamp",
    }
    contract.update(overrides)
    return contract


def _rows():
    return [
        {"timestamp": 0, "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5},
        {"timestamp": 60, "open": 1.5, "high": 2.5, "low": 1.0, "close": 2.0},
    ]


def _codes(result):
    return {item["code"] for item in result["failures"]}


def test_valid_contract_reports_exact_coverage_and_no_authority():
    result = require_data_contract(
        _contract(),
        _rows(),
        as_of=120,
        capabilities={"sub_bar_timing": True, "trade_prints": False},
    )
    assert result["ok"] is True
    assert result["checked_rows"] == 2
    assert result["latest_observed_at"] == "1970-01-01T00:01:00+00:00"
    assert result["contract"]["name"] == "nq-research-bars"
    assert result["authority"] == "research_only"
    assert result["execution_authorized"] is False
    assert result["production_decision_authorized"] is False


def test_missing_null_non_numeric_and_insufficient_rows_all_fail_closed():
    rows = [
        {"timestamp": 0, "open": 1.0, "high": None, "low": "nope", "close": 1.5},
    ]
    result = validate_data_contract(
        _contract(required_fields=["open", "high", "low", "close", "volume"]),
        rows,
        as_of=120,
        capabilities={"sub_bar_timing": True},
    )
    assert result["ok"] is False
    assert {"insufficient_rows", "missing_field", "null_field", "non_numeric"} <= _codes(result)
    assert next(item for item in result["failures"] if item["code"] == "missing_field")["field"] == "volume"
    with pytest.raises(DataContractError) as error:
        require_data_contract(_contract(required_fields=["volume"], numeric_fields=[]), rows, as_of=120)
    assert error.value.to_dict()["ok"] is False


def test_stale_future_and_missing_timestamps_are_distinct():
    stale = validate_data_contract(_contract(), _rows(), as_of=1000)
    assert "stale_observation" in _codes(stale)
    future = validate_data_contract(_contract(), _rows(), as_of=30)
    assert "future_observation" in _codes(future)
    missing = validate_data_contract(
        _contract(required_fields=["open"], numeric_fields=[]),
        [{"open": 1.0}, {"open": 2.0}],
        as_of=120,
    )
    assert "missing_timestamp" in _codes(missing)
    naive = validate_data_contract(
        _contract(required_fields=["open"], numeric_fields=[], max_age_seconds=None),
        [{"open": 1.0, "timestamp": "2026-10-16T12:00:00"}],
        as_of=None,
    )
    assert "missing_timestamp" in _codes(naive)


def test_freshness_requires_an_explicit_decision_instant():
    result = validate_data_contract(_contract(), _rows())
    assert result["ok"] is False
    assert "missing_as_of" in _codes(result)


def test_duplicate_and_unordered_timestamps_are_distinct_failures():
    duplicate = validate_data_contract(
        _contract(min_observations=2),
        [
            {"timestamp": 60, "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5},
            {"timestamp": 60, "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5},
        ],
        as_of=120,
        capabilities={"sub_bar_timing": True},
    )
    assert {"duplicate_timestamp", "insufficient_rows"} <= _codes(duplicate)
    unordered = validate_data_contract(
        _contract(min_observations=2),
        [
            {"timestamp": 60, "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5},
            {"timestamp": 0, "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5},
        ],
        as_of=120,
        capabilities={"sub_bar_timing": True},
    )
    assert "unordered_timestamp" in _codes(unordered)


def test_required_capability_must_be_declared_true():
    result = validate_data_contract(
        _contract(required_capabilities=["book_depth"]),
        _rows(),
        as_of=120,
        capabilities={"sub_bar_timing": True, "book_depth": False},
    )
    assert result["ok"] is False
    assert _codes(result) == {"capability_missing"}
    assert result["failures"][0]["field"] == "book_depth"


def test_invalid_contract_declarations_raise_and_unknown_fields_are_rejected():
    with pytest.raises(ValueError, match="required_fields cannot be empty"):
        parse_data_contract(_contract(required_fields=[]))
    with pytest.raises(ValueError, match="subset of required_fields"):
        parse_data_contract(_contract(numeric_fields=["volume"]))
    with pytest.raises(ValueError, match="unsupported data contract fields"):
        parse_data_contract({**_contract(), "mystery": True})
    with pytest.raises(ValueError, match="min_observations"):
        parse_data_contract(_contract(min_observations=True))
    with pytest.raises(ValueError, match="schema_version"):
        parse_data_contract(_contract(schema_version="other"))
