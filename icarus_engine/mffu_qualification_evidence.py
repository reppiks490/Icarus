"""Pure validation for a local, non-authorizing MFFU rules-evidence manifest.

The manifest is an operator-supplied provenance envelope.  It can make exact
dated rules evidence reviewable for display and preflight, but it cannot prove
firm identity, account ownership, broker connectivity, or execution authority.
This module intentionally performs no filesystem, database, network, or broker
I/O and never treats an input ``*_verified`` flag as evidence.
"""
from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any, cast
from urllib.parse import urlsplit


SCHEMA_VERSION = "icarus.mffu-qualification-evidence/1"
STATUS_UNVERIFIED = "UNVERIFIED"
STATUS_REVIEWABLE = "RULES_EVIDENCE_REVIEWABLE"
MAX_OBSERVED_AGE_SECONDS = 7 * 24 * 60 * 60
MAX_MANIFEST_WALK_DEPTH = 64
MAX_MANIFEST_WALK_NODES = 4096

_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
_ACCOUNT_ALIAS = re.compile(r"[A-Za-z][A-Za-z0-9 ._:-]{0,63}\Z")
_OFFICIAL_HTTPS_HOSTS = {
    "myfundedfutures.com",
    "www.myfundedfutures.com",
    "help.myfundedfutures.com",
}
_PROFILE_KEYS = {"program", "stage", "size_usd", "variant", "purchase_cohort"}
_MANIFEST_KEYS = {
    "schema_version",
    "captured_at",
    "nt_account_alias",
    "selected_profile",
    "agreement",
    "sources",
    "owner_attestation",
}
_AGREEMENT_KEYS = {
    "profile",
    "effective_at",
    "expires_at",
    "observed_at",
    "document_sha256",
    "terms_sha256",
    "conflicts",
}
_SOURCE_KEYS = {"source_id", "kind", "uri", "sha256"}
_OWNER_KEYS = {"attested", "attested_at", "scope"}
_SENSITIVE_PARTS = (
    "password",
    "passwd",
    "credential",
    "secret",
    "token",
    "pin",
    "account_number",
    "accountnumber",
    "account_no",
    "accountno",
)


def _result(blockers: set[str], *, alias: str | None = None) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "status": STATUS_REVIEWABLE if not blockers else STATUS_UNVERIFIED,
        "blockers": sorted(blockers),
        "nt_account_alias": alias,
        "firm_identity_verified": False,
        "execution_authorized": False,
        "new_intents_blocked": True,
    }


def _walk_for_forbidden_keys(value: Any, blockers: set[str]) -> bool:
    """Bound every visited node and enqueue before schema access or equality."""
    pending: list[tuple[Any, int]] = [(value, 0)]
    seen: set[int] = set()
    scheduled = 1
    while pending:
        current, depth = pending.pop()
        if depth > MAX_MANIFEST_WALK_DEPTH:
            blockers.add("EVIDENCE_SHAPE_DEPTH_EXCEEDED")
            return False
        if not isinstance(current, (dict, list)):
            continue
        identity = id(current)
        if identity in seen:
            blockers.add("EVIDENCE_SHAPE_CYCLE")
            return False
        seen.add(identity)
        if scheduled + len(current) > MAX_MANIFEST_WALK_NODES:
            blockers.add("EVIDENCE_SHAPE_NODE_LIMIT_EXCEEDED")
            return False
        scheduled += len(current)
        if isinstance(current, dict):
            for key, child in current.items():
                if not isinstance(key, str):
                    blockers.add("UNSUPPORTED_SCHEMA_FIELDS")
                else:
                    lowered = key.casefold()
                    if lowered.endswith("_verified") or lowered.endswith("_authorized") or any(
                        part in lowered for part in _SENSITIVE_PARTS
                    ):
                        blockers.add("FORBIDDEN_SENSITIVE_OR_AUTHORITY_FIELD")
                pending.append((child, depth + 1))
        else:
            pending.extend((child, depth + 1) for child in current)
    return True


def _keys_are_exact(value: Any, expected: set[str], blockers: set[str]) -> bool:
    if not isinstance(value, dict):
        blockers.add("UNSUPPORTED_SCHEMA")
        return False
    actual = set(value)
    if actual - expected:
        blockers.add("UNSUPPORTED_SCHEMA_FIELDS")
    if expected - actual:
        blockers.add("REQUIRED_EVIDENCE_FIELD_MISSING")
    return actual == expected


def _timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.endswith("Z") or len(value) > 40:
        return None
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(None):
        return None
    return parsed


def _validation_now(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() != timezone.utc.utcoffset(None):
            return None
        return value
    return _timestamp(value)


def _valid_digest(value: Any) -> bool:
    return isinstance(value, str) and _SHA256.fullmatch(value) is not None


def _valid_source_uri(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        return False
    return (
        parts.scheme == "https"
        and parts.hostname in _OFFICIAL_HTTPS_HOSTS
        and parts.netloc.casefold() == parts.hostname
        and port is None
        and parts.username is None
        and parts.password is None
        and not parts.query
        and not parts.fragment
    )


def _valid_profile(value: Any, blockers: set[str], *, selected: bool) -> bool:
    if not _keys_are_exact(value, _PROFILE_KEYS, blockers):
        return False
    valid = True
    for field in ("program", "stage"):
        item = value[field]
        if not isinstance(item, str) or not item or item.strip() != item:
            blockers.add("PROFILE_TERMS_INVALID")
            valid = False
    if not isinstance(value["stage"], str) or value["stage"] not in {"Evaluation", "Sim Funded"}:
        blockers.add("UNSUPPORTED_STAGE")
        valid = False
    if type(value["size_usd"]) is not int or value["size_usd"] <= 0:
        blockers.add("PROFILE_TERMS_INVALID")
        valid = False
    for field in ("variant", "purchase_cohort"):
        item = value[field]
        if item is not None and (not isinstance(item, str) or not item or item.strip() != item):
            blockers.add("PROFILE_TERMS_INVALID")
            valid = False
    if selected and value.get("stage") == "Live":
        blockers.add("UNSUPPORTED_STAGE")
    return valid


def validate_mffu_qualification_evidence(
    manifest: Any,
    selected_profile: Any,
    *,
    now: datetime | str,
) -> dict[str, Any]:
    """Validate one exact local MFFU evidence envelope without authorizing it.

    ``selected_profile`` is the caller's current plan selection and ``now`` is
    supplied by the caller so the result is deterministic in tests and replay.
    A complete envelope returns ``RULES_EVIDENCE_REVIEWABLE`` only; all output
    authority fields remain false and new intents remain blocked.
    """
    blockers: set[str] = set()
    if not _walk_for_forbidden_keys(manifest, blockers):
        return _result(blockers)
    if not _walk_for_forbidden_keys(selected_profile, blockers):
        return _result(blockers)
    current = _validation_now(now)
    if current is None:
        blockers.add("VALIDATION_TIME_INVALID")

    if not isinstance(manifest, dict):
        blockers.add("UNSUPPORTED_SCHEMA")
        return _result(blockers)
    manifest = cast(dict[str, Any], manifest)
    if not _keys_are_exact(manifest, _MANIFEST_KEYS, blockers):
        return _result(blockers)
    if manifest.get("schema_version") != SCHEMA_VERSION:
        blockers.add("UNSUPPORTED_SCHEMA_VERSION")

    alias = manifest.get("nt_account_alias")
    if (
        not isinstance(alias, str)
        or alias != alias.strip()
        or not _ACCOUNT_ALIAS.fullmatch(alias)
        or alias.isdigit()
    ):
        blockers.add("NT_ACCOUNT_ALIAS_INVALID")
        alias = None

    selected_valid = _valid_profile(selected_profile, blockers, selected=True)
    manifest_profile = manifest.get("selected_profile")
    manifest_profile_valid = _valid_profile(manifest_profile, blockers, selected=False)
    if selected_valid and manifest_profile_valid and selected_profile != manifest_profile:
        blockers.add("SELECTED_PROFILE_MISMATCH")

    captured_at = _timestamp(manifest.get("captured_at"))
    if captured_at is None:
        blockers.add("EVIDENCE_TIMESTAMP_INVALID")
    elif current is not None and captured_at > current:
        blockers.add("EVIDENCE_FROM_FUTURE")

    agreement_value = manifest.get("agreement")
    agreement_valid = _keys_are_exact(agreement_value, _AGREEMENT_KEYS, blockers)
    agreement = cast(dict[str, Any], agreement_value) if agreement_valid else None
    agreement_profile_valid = False
    effective_at = expires_at = observed_at = None
    if agreement is not None:
        agreement_profile_valid = _valid_profile(agreement["profile"], blockers, selected=False)
        if manifest_profile_valid and agreement_profile_valid and agreement["profile"] != manifest_profile:
            blockers.add("AGREEMENT_PROFILE_MISMATCH")
        effective_at = _timestamp(agreement["effective_at"])
        expires_at = _timestamp(agreement["expires_at"])
        observed_at = _timestamp(agreement["observed_at"])
        if effective_at is None or expires_at is None or observed_at is None:
            blockers.add("EVIDENCE_TIMESTAMP_INVALID")
        elif effective_at >= expires_at:
            blockers.add("EVIDENCE_DATE_RANGE_INVALID")
        elif observed_at < effective_at or observed_at >= expires_at:
            blockers.add("EVIDENCE_DATE_RANGE_INVALID")
        if not _valid_digest(agreement["document_sha256"]) or not _valid_digest(agreement["terms_sha256"]):
            blockers.add("EVIDENCE_DOCUMENT_HASH_INVALID")
        if agreement["conflicts"] != []:
            blockers.add("CONFLICTING_TERMS")
    if captured_at is not None and observed_at is not None and captured_at != observed_at:
        blockers.add("EVIDENCE_TIMESTAMP_MISMATCH")

    if current is not None:
        if effective_at is not None and current < effective_at:
            blockers.add("EVIDENCE_NOT_YET_EFFECTIVE")
        if expires_at is not None and current >= expires_at:
            blockers.add("EVIDENCE_EXPIRED")
        if observed_at is not None:
            age = (current - observed_at).total_seconds()
            if age < 0:
                blockers.add("EVIDENCE_FROM_FUTURE")
            elif age > MAX_OBSERVED_AGE_SECONDS:
                blockers.add("EVIDENCE_STALE")

    sources = manifest.get("sources")
    source_ids: set[str] = set()
    agreement_sources: list[dict[str, Any]] = []
    rules_sources: list[dict[str, Any]] = []
    if not isinstance(sources, list) or not sources or len(sources) > 32:
        blockers.add("SOURCE_SET_INVALID")
    else:
        for source in sources:
            if not _keys_are_exact(source, _SOURCE_KEYS, blockers):
                continue
            source = cast(dict[str, Any], source)
            source_id = source["source_id"]
            if not isinstance(source_id, str) or not source_id or source_id.strip() != source_id:
                blockers.add("SOURCE_DESCRIPTOR_INVALID")
            elif source_id in source_ids:
                blockers.add("CONFLICTING_SOURCE_DIGESTS")
            else:
                source_ids.add(source_id)
            if not isinstance(source["kind"], str) or source["kind"] not in {"agreement", "rules"}:
                blockers.add("SOURCE_DESCRIPTOR_INVALID")
            elif source["kind"] == "agreement":
                agreement_sources.append(source)
            else:
                rules_sources.append(source)
            if not _valid_source_uri(source["uri"]):
                blockers.add("SOURCE_DESCRIPTOR_INVALID")
            if not _valid_digest(source["sha256"]):
                blockers.add("EVIDENCE_SOURCE_HASH_INVALID")
    if not agreement_sources:
        blockers.add("AGREEMENT_SOURCE_MISSING")
    elif len(agreement_sources) != 1:
        blockers.add("SOURCE_SET_AMBIGUOUS")
    elif agreement is not None and agreement["document_sha256"] != agreement_sources[0]["sha256"]:
        blockers.add("SOURCE_DOCUMENT_HASH_MISMATCH")
    if not rules_sources:
        blockers.add("RULES_SOURCE_MISSING")
    elif len(rules_sources) != 1:
        blockers.add("SOURCE_SET_AMBIGUOUS")
    elif agreement is not None and agreement["terms_sha256"] != rules_sources[0]["sha256"]:
        blockers.add("SOURCE_TERMS_HASH_MISMATCH")

    owner_value = manifest.get("owner_attestation")
    owner_valid = _keys_are_exact(owner_value, _OWNER_KEYS, blockers)
    owner = cast(dict[str, Any], owner_value) if owner_valid else None
    if owner is not None:
        if owner["attested"] is not True or owner["scope"] != "MFFU_EVALUATION_RULES_EVIDENCE":
            blockers.add("OWNER_ATTESTATION_MISSING")
        owner_at = _timestamp(owner["attested_at"])
        if owner_at is None:
            blockers.add("OWNER_ATTESTATION_TIMESTAMP_INVALID")
        elif current is not None:
            if owner_at > current:
                blockers.add("OWNER_ATTESTATION_FROM_FUTURE")
            elif (current - owner_at).total_seconds() > MAX_OBSERVED_AGE_SECONDS:
                blockers.add("OWNER_ATTESTATION_STALE")
        if effective_at is not None and observed_at is not None and owner_at is not None:
            if not effective_at <= owner_at <= observed_at:
                blockers.add("OWNER_ATTESTATION_DATE_OUT_OF_RANGE")
    else:
        blockers.add("OWNER_ATTESTATION_MISSING")

    return _result(blockers, alias=alias)


__all__ = [
    "MAX_OBSERVED_AGE_SECONDS",
    "SCHEMA_VERSION",
    "STATUS_REVIEWABLE",
    "STATUS_UNVERIFIED",
    "validate_mffu_qualification_evidence",
]
