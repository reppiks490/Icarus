"""Fail-closed validation for the compact ICARUS control-state index (`state.json`).

`coordination/schemas/state-index.schema.json` proposes the shape but is not a
runtime dependency; this module enforces the same contract with the standard
library, in the same spirit as the receipt verifier: an unknown key, a missing
required key, a wrong constant, or an unparseable timestamp is invalid rather
than ignored. A valid index is a pointer layer only -- it carries no research
conclusion and grants no authority.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping

STATE_INDEX_SCHEMA_VERSION = "icarus-state-index-v1"
PIPELINE_POLICY_VERSION = "icarus-control-v1"

REQUIRED_KEYS = (
    "schema_version",
    "pipeline_policy_version",
    "repository_revision",
    "active_cycle",
    "latest_handoff",
    "evidence_manifest",
    "claims_manifest",
)
NULLABLE_STRING_KEYS = (
    "config_digest",
    "active_cycle",
    "latest_handoff",
    "evidence_manifest",
    "claims_manifest",
    "research_manifest",
    "verification_manifest",
    "updated_at",
)
ALLOWED_KEYS = frozenset(REQUIRED_KEYS + NULLABLE_STRING_KEYS + ("policy_epoch",))


def _is_optional_text(value: Any) -> bool:
    return value is None or (isinstance(value, str) and bool(value.strip()))


def _is_timestamp(value: Any) -> bool:
    if value is None:
        return True
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None


def validate_state_index(document: Any) -> dict[str, Any]:
    """Return {"status": "VALID"|"INVALID", "errors": [...]} without coercing anything."""
    errors: list[str] = []
    if not isinstance(document, Mapping):
        return {"status": "INVALID", "errors": ["state index must be a JSON object"]}

    unknown = sorted(set(document) - ALLOWED_KEYS)
    if unknown:
        errors.append("unknown keys: " + ", ".join(unknown))
    missing = [key for key in REQUIRED_KEYS if key not in document]
    if missing:
        errors.append("missing required keys: " + ", ".join(missing))

    if document.get("schema_version") != STATE_INDEX_SCHEMA_VERSION:
        errors.append(f"schema_version must be {STATE_INDEX_SCHEMA_VERSION!r}")
    if document.get("pipeline_policy_version") != PIPELINE_POLICY_VERSION:
        errors.append(f"pipeline_policy_version must be {PIPELINE_POLICY_VERSION!r}")

    revision = document.get("repository_revision")
    if not isinstance(revision, str) or not revision.strip():
        errors.append("repository_revision must be a non-empty string")

    epoch = document.get("policy_epoch")
    if isinstance(epoch, bool) or not (epoch is None or isinstance(epoch, (str, int))):
        errors.append("policy_epoch must be a string, an integer, or null")
    elif isinstance(epoch, str) and not epoch.strip():
        errors.append("policy_epoch must not be blank")

    for key in NULLABLE_STRING_KEYS:
        if key == "updated_at":
            if not _is_timestamp(document.get(key)):
                errors.append("updated_at must be an ISO-8601 timestamp with a UTC offset, or null")
        elif not _is_optional_text(document.get(key)):
            errors.append(f"{key} must be a non-empty string or null")

    return {"status": "VALID" if not errors else "INVALID", "errors": errors}
