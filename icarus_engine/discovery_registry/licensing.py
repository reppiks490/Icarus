"""Machine-checkable licensing ledger for shared collector providers.

This module only reads a committed metadata ledger. It never calls a provider,
never handles a credential value and never grants entitlement, entitlement
review, redistribution or production-data authority. A provider entry records
what the federation knows: its licence class, the redistribution stance, how raw
payloads may be persisted, whether production-data authority exists and whether
the review is outstanding. Unknown rights stay explicit.
"""
from __future__ import annotations

import json
from pathlib import Path
import re

SCHEMA = "icarus-provider-licensing-v1"
AUTHORITY = "RESEARCH_METADATA_ONLY"
DEFAULT_PATH = Path(__file__).parents[2] / "config" / "provider_licensing.json"
MAX_BYTES = 64 * 1024
LICENSE_CLASSES = frozenset(("COMMERCIAL_SUBSCRIPTION", "PUBLIC_GOVERNMENT_API", "PUBLIC_VENUE_API"))
REDISTRIBUTION_STANCES = frozenset(("PROHIBITED", "UNKNOWN"))
RAW_PERSISTENCE_STANCES = frozenset(("ENCRYPTED_ARTIFACT_ONLY",))
PRODUCTION_DATA_STANCES = frozenset(("AUTHORIZED", "NOT_AUTHORIZED"))
REVIEW_STANCES = frozenset(("OUTSTANDING", "REVIEWED"))
_TOP_KEYS = frozenset(("schema_version", "authority", "execution_authorized",
                       "production_decision_authorized", "policy", "providers"))
_REQUIRED_ENTRY_KEYS = frozenset(("license_class", "redistribution", "raw_persistence",
                                  "production_data", "review", "credential_required"))
_ENTRY_KEYS = _REQUIRED_ENTRY_KEYS | {"review_evidence"}
_PROVIDER = re.compile(r"[a-z0-9_]{1,32}\Z")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate licensing key")
        result[key] = value
    return result


def _fail():
    raise ValueError("invalid provider licensing ledger")


def _entry(provider, value):
    if not isinstance(value, dict) or not _REQUIRED_ENTRY_KEYS <= set(value) <= _ENTRY_KEYS:
        _fail()
    if value["license_class"] not in LICENSE_CLASSES:
        _fail()
    if value["redistribution"] not in REDISTRIBUTION_STANCES:
        _fail()
    if value["raw_persistence"] not in RAW_PERSISTENCE_STANCES:
        _fail()
    if value["production_data"] not in PRODUCTION_DATA_STANCES:
        _fail()
    if value["review"] not in REVIEW_STANCES:
        _fail()
    if type(value["credential_required"]) is not bool:
        _fail()
    evidence = value.get("review_evidence")
    if evidence is not None and (not isinstance(evidence, str) or not evidence.strip()
                                 or len(evidence) > 512):
        _fail()
    # A review outcome or a production-data grant must cite what was reviewed;
    # an uncited stance is an assertion, not a review, and a grant without a
    # completed review is exactly the state this ledger exists to prevent.
    if value["review"] == "REVIEWED" and not evidence:
        _fail()
    if value["production_data"] == "AUTHORIZED" and (
            value["review"] != "REVIEWED" or not evidence):
        _fail()
    return dict(value)


def load(path=None) -> dict:
    """Read and validate the ledger; raise on any tampering or unknown stance."""
    try:
        raw = Path(DEFAULT_PATH if path is None else path).read_bytes()
    except OSError:
        raise ValueError("provider licensing ledger is unavailable") from None
    if len(raw) > MAX_BYTES:
        _fail()
    try:
        payload = json.loads(raw, object_pairs_hook=_unique_object)
    except (ValueError, UnicodeError, RecursionError):
        _fail()
    if not isinstance(payload, dict) or set(payload) != _TOP_KEYS:
        _fail()
    if payload["schema_version"] != SCHEMA or payload["authority"] != AUTHORITY:
        _fail()
    for flag in ("execution_authorized", "production_decision_authorized"):
        if payload[flag] is not False:
            _fail()
    if not isinstance(payload["policy"], str) or not payload["policy"].strip():
        _fail()
    providers = payload["providers"]
    if not isinstance(providers, dict) or not providers:
        _fail()
    validated = {}
    for provider, value in providers.items():
        if not isinstance(provider, str) or not _PROVIDER.fullmatch(provider):
            _fail()
        validated[provider] = _entry(provider, value)
    return {"schema_version": SCHEMA, "authority": AUTHORITY,
            "execution_authorized": False, "production_decision_authorized": False,
            "policy": payload["policy"], "providers": validated}


def snapshot(path=None) -> dict:
    """Return a bounded status projection; malformed evidence stays unavailable."""
    try:
        ledger = load(path)
        return {"schema_version": SCHEMA, "status": "AVAILABLE", "reason": None,
                "provider_count": len(ledger["providers"]),
                "providers": ledger["providers"],
                "execution_authorized": False, "production_decision_authorized": False}
    except (ValueError, OSError):
        return {"schema_version": SCHEMA, "status": "UNAVAILABLE",
                "reason": "LICENSING_LEDGER_UNAVAILABLE", "provider_count": 0,
                "providers": {}, "execution_authorized": False,
                "production_decision_authorized": False}


def coverage(ledger: dict, provider_names) -> dict:
    """Compare ledger coverage with an authoritative provider list."""
    if not isinstance(ledger, dict) or not isinstance(ledger.get("providers"), dict):
        raise ValueError("coverage requires a validated ledger")
    expected = {str(name) for name in provider_names}
    recorded = set(ledger["providers"])
    return {"missing": sorted(expected - recorded), "extra": sorted(recorded - expected),
            "covered": sorted(expected & recorded)}


__all__ = [
    "AUTHORITY",
    "DEFAULT_PATH",
    "LICENSE_CLASSES",
    "MAX_BYTES",
    "PRODUCTION_DATA_STANCES",
    "RAW_PERSISTENCE_STANCES",
    "REDISTRIBUTION_STANCES",
    "REVIEW_STANCES",
    "SCHEMA",
    "coverage",
    "load",
    "snapshot",
]
