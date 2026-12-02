"""Declared minimum-data contracts for research jobs.

A research job may declare what its input must contain before the job runs:
required fields, a minimum observation count, a freshness bound, and the data
capabilities it needs.  The same declaration is checked the same way for every
feed, so an unsupported or incomplete input produces a typed refusal instead of
a job that silently runs on less than it claimed.

This module is research-only.  Passing a contract is not evidence of provider
entitlement, source authenticity, or execution authority.
"""
from __future__ import annotations

import copy
import math
from datetime import datetime, timezone
from typing import Any, Mapping

__all__ = [
    "CONTRACT_SCHEMA",
    "DataContractError",
    "parse_data_contract",
    "require_data_contract",
    "validate_data_contract",
]

CONTRACT_SCHEMA = "icarus-minimum-data-contract-v1"
_CONTRACT_KEYS = {
    "schema_version",
    "name",
    "required_fields",
    "numeric_fields",
    "min_observations",
    "max_age_seconds",
    "required_capabilities",
    "allow_null",
    "timestamp_field",
}


class DataContractError(ValueError):
    """A declared contract was not met; carries the typed failure report."""

    def __init__(self, result: Mapping[str, Any]):
        self.result = copy.deepcopy(dict(result))
        codes = ", ".join(sorted({item["code"] for item in self.result.get("failures", [])}))
        super().__init__(f"data contract not met: {codes or 'unknown failure'}")

    def to_dict(self) -> dict[str, Any]:
        return dict(self.result)


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    out = value.strip()
    if len(out) > 160:
        raise ValueError(f"{name} exceeds 160 characters")
    return out


def _text_tuple(value: Any, name: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"{name} must be a list of strings")
    rows = []
    for item in value:
        rows.append(_text(item, f"{name} item"))
    if len(rows) != len(set(rows)):
        raise ValueError(f"{name} must not contain duplicates")
    return tuple(rows)


def parse_data_contract(value: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and normalize one contract declaration.

    Contract errors raise ``ValueError`` because they are a caller/programming
    error; input that fails a valid contract is reported by
    ``validate_data_contract`` (and raised as ``DataContractError`` by
    ``require_data_contract``).
    """
    if not isinstance(value, Mapping):
        raise ValueError("data contract must be an object")
    unknown = set(value) - _CONTRACT_KEYS
    if unknown:
        raise ValueError("unsupported data contract fields: " + ", ".join(sorted(unknown)))
    if value.get("schema_version") not in (None, CONTRACT_SCHEMA):
        raise ValueError(f"data contract schema_version must be {CONTRACT_SCHEMA!r}")
    required = _text_tuple(value.get("required_fields"), "required_fields")
    if not required:
        raise ValueError("required_fields cannot be empty")
    numeric = _text_tuple(value.get("numeric_fields", ()), "numeric_fields")
    if not set(numeric).issubset(required):
        raise ValueError("numeric_fields must be a subset of required_fields")
    minimum = value.get("min_observations", 1)
    if isinstance(minimum, bool) or not isinstance(minimum, int) or minimum < 0:
        raise ValueError("min_observations must be a non-negative integer")
    max_age = value.get("max_age_seconds")
    if max_age is not None:
        if isinstance(max_age, bool) or not isinstance(max_age, (int, float)):
            raise ValueError("max_age_seconds must be numeric or null")
        if not math.isfinite(float(max_age)) or float(max_age) < 0:
            raise ValueError("max_age_seconds must be finite and non-negative")
        max_age = float(max_age)
    capabilities = _text_tuple(value.get("required_capabilities", ()), "required_capabilities")
    allow_null = value.get("allow_null", False)
    if type(allow_null) is not bool:
        raise ValueError("allow_null must be a boolean")
    return {
        "schema_version": CONTRACT_SCHEMA,
        "name": _text(value.get("name"), "name"),
        "required_fields": required,
        "numeric_fields": numeric,
        "min_observations": minimum,
        "max_age_seconds": max_age,
        "required_capabilities": capabilities,
        "allow_null": allow_null,
        "timestamp_field": _text(value.get("timestamp_field", "observed_at"), "timestamp_field"),
    }


def schema_for_source_minutes(minutes: int) -> str:
    """Fidelity schema of a bar series from its finest source interval."""
    if isinstance(minutes, bool) or not isinstance(minutes, int) or minutes <= 0:
        raise ValueError("source minutes must be a positive integer")
    if minutes <= 1:
        return "ohlcv-1m"
    if minutes <= 60:
        return "ohlcv-1h"
    return "bars_intraday"


def _instant(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, bool) or value is None:
        return None
    elif isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            return None
        try:
            parsed = datetime.fromtimestamp(float(value), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def validate_data_contract(
    contract: Mapping[str, Any],
    rows: Iterable[Mapping[str, Any]],
    *,
    as_of: Any = None,
    capabilities: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Check rows against a parsed contract and return every typed failure.

    ``as_of`` is the decision/availability instant.  When omitted, the newest
    parsed row timestamp is used.  ``capabilities`` is a tag mapping such as the
    one in ``feeds.fidelity``; a required capability must be exactly ``True``.
    """
    parsed = parse_data_contract(contract)
    rows = list(rows)
    failures: list[dict[str, str]] = []

    def fail(code: str, detail: str, field: str = "") -> None:
        failures.append({"code": code, "field": field, "detail": detail})

    timestamps: list[datetime] = []
    missing_reported: set[str] = set()
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            fail("row_not_object", f"row {index} is not an object", "rows")
            continue
        for field in parsed["required_fields"]:
            if field not in row:
                if field not in missing_reported:
                    missing_reported.add(field)
                    fail("missing_field", f"required field {field!r} is absent", field)
                continue
            value = row[field]
            if value is None:
                if not parsed["allow_null"]:
                    fail("null_field", f"required field {field!r} is null", field)
                continue
            if field in parsed["numeric_fields"]:
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    fail("non_numeric", f"field {field!r} is not numeric", field)
                elif not math.isfinite(float(value)):
                    fail("non_numeric", f"field {field!r} is not finite", field)
        stamp = _instant(row.get(parsed["timestamp_field"]))
        if stamp is None:
            fail(
                "missing_timestamp",
                f"row {index} lacks a timezone-aware {parsed['timestamp_field']!r}",
                parsed["timestamp_field"],
            )
        else:
            timestamps.append(stamp)

    distinct = len(set(timestamps))
    if distinct < parsed["min_observations"]:
        fail(
            "insufficient_rows",
            f"{distinct} distinct observed timestamps < required {parsed['min_observations']}",
            "rows",
        )
    if len(timestamps) != distinct:
        fail("duplicate_timestamp", "rows share an observation timestamp", parsed["timestamp_field"])
    if timestamps != sorted(timestamps):
        fail("unordered_timestamp", "row timestamps are not ascending", parsed["timestamp_field"])
    latest = max(timestamps) if timestamps else None
    reference = _instant(as_of) if as_of is not None else None
    if as_of is not None and reference is None:
        fail("invalid_as_of", "as_of is not a timezone-aware instant", "as_of")
    if parsed["max_age_seconds"] is not None and as_of is None:
        fail(
            "missing_as_of",
            "max_age_seconds requires an explicit as_of decision instant",
            "as_of",
        )
    if reference is not None:
        if latest is not None and latest > reference:
            fail(
                "future_observation",
                f"newest observation {latest.isoformat()} is after as_of {reference.isoformat()}",
                parsed["timestamp_field"],
            )
        if parsed["max_age_seconds"] is not None and latest is not None:
            age = (reference - latest).total_seconds()
            if age > parsed["max_age_seconds"]:
                fail(
                    "stale_observation",
                    f"newest observation is {int(age)}s old; limit is {parsed['max_age_seconds']}s",
                    parsed["timestamp_field"],
                )
    caps = capabilities if isinstance(capabilities, Mapping) else {}
    for capability in parsed["required_capabilities"]:
        if caps.get(capability) is not True:
            fail(
                "capability_missing",
                f"required data capability {capability!r} is not declared",
                capability,
            )

    unique = {(item["code"], item["field"], item["detail"]): item for item in failures}
    failures = [unique[key] for key in sorted(unique)]
    return {
        "schema_version": "icarus-data-contract-check-v1",
        "contract": parsed,
        "ok": not failures,
        "checked_rows": len(rows),
        "latest_observed_at": latest.isoformat() if latest else None,
        "as_of": reference.isoformat() if reference else None,
        "failures": failures,
        "authority": "research_only",
        "execution_authorized": False,
        "production_decision_authorized": False,
    }


def require_data_contract(
    contract: Mapping[str, Any],
    rows: Iterable[Mapping[str, Any]],
    *,
    as_of: Any = None,
    capabilities: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Return the check result, or raise ``DataContractError`` if it failed."""
    result = validate_data_contract(contract, rows, as_of=as_of, capabilities=capabilities)
    if not result["ok"]:
        raise DataContractError(result)
    return result
