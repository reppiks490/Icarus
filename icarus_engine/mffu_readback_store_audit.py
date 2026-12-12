"""Compare one MFFU lifecycle scope in a pair of quiescent SQLite copies."""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3


MAX_MANIFEST_BYTES = 16 * 1024
MAX_STORE_BYTES = 1024 * 1024 * 1024
MAX_SCOPE_ROWS = 100_000
MAX_EVENT_ID_CHARS = 512
MAX_EVENT_ID_BYTES = 4 * MAX_EVENT_ID_CHARS
MAX_PAYLOAD_BYTES = 8192
SHA256 = re.compile(r"[0-9a-f]{64}")
FACT_TYPES = {"EXECUTION_UPDATE": "EXECUTION", "ORDER_UPDATE": "ORDER_OUTCOME"}


class AuditInputError(ValueError):
    """A stable reason code suitable for the operator report."""


def _report(status, *, reason=None, counts=None):
    return {
        "schema_version": "icarus-mffu-readback-store-audit-v1",
        "status": status,
        "reason": reason,
        "counts": counts,
        "history_complete": False,
        "reconciled_to_icarus_strategy_ledger": False,
        "execution_authorized": False,
    }


def _unique_keys(pairs):
    obj = {}
    for key, val in pairs:
        if key in obj:
            raise AuditInputError("MANIFEST_INVALID")
        obj[key] = val
    return obj


def _read_manifest(path):
    with path.open("rb") as stream:
        raw = stream.read(MAX_MANIFEST_BYTES + 1)
    if len(raw) > MAX_MANIFEST_BYTES:
        raise AuditInputError("MANIFEST_INVALID")
    data = json.loads(raw, object_pairs_hook=_unique_keys)
    if not isinstance(data, dict) or data.get("schema_version") != "icarus-mffu-readback-copy-pair-v1":
        raise AuditInputError("MANIFEST_INVALID")
    if data.get("capture") != "QUIESCENT_PAIRED_COPIES" or data.get("single_connection_cohort") is not True:
        raise AuditInputError("UNPROVEN_CAPTURE_COHORT")
    for name in ("account_name", "connection_id"):
        value = data.get(name)
        if not isinstance(value, str) or not value or len(value) > 256 or value.strip() != value:
            raise AuditInputError("MANIFEST_INVALID")
    return data


def _snapshot(root, descriptor):
    if not isinstance(descriptor, dict):
        raise AuditInputError("MANIFEST_INVALID")
    filename = descriptor.get("file")
    digest = descriptor.get("sha256")
    if (not isinstance(filename, str) or not filename or filename in (".", "..")
            or any(character in filename for character in ("/", "\\", ":", "\x00"))
            or not isinstance(digest, str) or not SHA256.fullmatch(digest)):
        raise AuditInputError("MANIFEST_INVALID")
    path = root / filename
    if path.is_symlink() or not path.is_file() or path.resolve().parent != root:
        raise AuditInputError("COPY_UNAVAILABLE")
    return path, digest


def _verify_copy(path, expected_digest):
    if any(path.with_name(path.name + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise AuditInputError("DATABASE_SIDECAR_PRESENT")
    size = path.stat().st_size
    if not 0 < size <= MAX_STORE_BYTES:
        raise AuditInputError("COPY_SIZE_INVALID")
    digest = hashlib.sha256()
    consumed = 0
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            consumed += len(chunk)
            if consumed > size:
                raise AuditInputError("COPY_CHANGED")
            digest.update(chunk)
    if consumed != size or digest.hexdigest() != expected_digest:
        raise AuditInputError("COPY_DIGEST_MISMATCH")


def _read_only(path):
    return sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True, timeout=0.5)


def _rows(db, query, *parameters, transform=None):
    result = {}
    for key, value in db.execute(query + " LIMIT ?", (*parameters, MAX_SCOPE_ROWS + 1)):
        if not isinstance(key, str) or not key or len(key) > MAX_EVENT_ID_CHARS or key in result:
            raise AuditInputError("STORE_SCHEMA_OR_ID_INVALID")
        if len(result) == MAX_SCOPE_ROWS:
            raise AuditInputError("SCOPE_ROW_LIMIT")
        result[key] = transform(key, value) if transform else value
    return result


def _receipt_fingerprint(event_id, payload):
    if not isinstance(payload, str) or len(payload) > MAX_PAYLOAD_BYTES:
        raise AuditInputError("RECEIPT_PAYLOAD_INVALID")
    raw = payload.encode("utf-8")
    if len(raw) > MAX_PAYLOAD_BYTES:
        raise AuditInputError("RECEIPT_PAYLOAD_INVALID")
    event = json.loads(payload)
    fact_type = FACT_TYPES.get(event.get("kind")) if isinstance(event, dict) else None
    if fact_type is None or event.get("event_id") != event_id:
        raise AuditInputError("RECEIPT_PAYLOAD_INVALID")
    return hashlib.sha256(raw).hexdigest(), fact_type


def _receipt_session(db, scope, receipts, legacy_session):
    """Resolve one complete cohort without deriving a key or exporting its binding."""
    table = db.execute(
        "SELECT type FROM sqlite_master WHERE name='receipt_profiles' COLLATE NOCASE"
    ).fetchone()
    if table is not None and table != ("table",):
        raise AuditInputError("RECEIPT_PROFILE_INVALID")
    profiles = _rows(
        db,
        "SELECT CASE WHEN length(CAST(event_id AS BLOB)) <= ? THEN event_id END, "
        "CASE WHEN length(CAST(profile_binding AS BLOB)) = ? THEN profile_binding END "
        "FROM receipt_profiles WHERE scope=?",
        MAX_EVENT_ID_BYTES, len("mffu-profile-v2:") + 64, scope,
    ) if table else {}
    if not profiles:
        # A paired v2 store with no surviving association cannot prove that
        # these receipts belong to the manifest's legacy connection label.
        if db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='profile_key_state' COLLATE NOCASE"
        ).fetchone():
            raise AuditInputError("RECEIPT_PROFILE_INCOMPLETE")
        return legacy_session
    if profiles.keys() != receipts.keys():
        raise AuditInputError("RECEIPT_PROFILE_INCOMPLETE")
    binding = next(iter(profiles.values()))
    if not isinstance(binding, str) or not re.fullmatch(r"mffu-profile-v2:[0-9a-f]{64}", binding):
        raise AuditInputError("RECEIPT_PROFILE_INVALID")
    if any(value != binding for value in profiles.values()):
        raise AuditInputError("RECEIPT_PROFILE_AMBIGUOUS")
    return hashlib.sha256(binding.encode("utf-8")).hexdigest()


def _compare(raw_path, normalized_path, scope, account_session):
    with closing(_read_only(raw_path)) as raw_db, closing(_read_only(normalized_path)) as normalized_db:
        for db in (raw_db, normalized_db):
            db.execute("PRAGMA query_only=ON")
            db.execute("PRAGMA trusted_schema=OFF")
        has_meta = normalized_db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='mffu_meta'"
        ).fetchone()
        session_format = normalized_db.execute(
            "SELECT 1 FROM mffu_meta WHERE key='account_session_hash_v1' AND value='1'"
        ).fetchone() if has_meta else None
        if session_format is None:
            raise AuditInputError("NORMALIZED_SESSION_FORMAT_UNSUPPORTED")
        receipts = _rows(
            raw_db,
            "SELECT CASE WHEN length(CAST(event_id AS BLOB)) <= ? THEN event_id END, "
            "CASE WHEN length(CAST(payload AS BLOB)) <= ? THEN payload END "
            "FROM receipts WHERE scope=?",
            MAX_EVENT_ID_BYTES, MAX_PAYLOAD_BYTES, scope,
            transform=_receipt_fingerprint,
        )
        account_session = _receipt_session(raw_db, scope, receipts, account_session)
        observations = _rows(
            normalized_db,
            "SELECT CASE WHEN length(CAST(external_id AS BLOB)) <= ? THEN external_id END, "
            "CASE WHEN length(CAST(payload_sha256 AS BLOB)) = 64 THEN payload_sha256 END "
            "FROM mffu_observations WHERE account_session=? AND kind='account_event'",
            MAX_EVENT_ID_BYTES, account_session,
        )
        facts = _rows(
            normalized_db,
            "SELECT CASE WHEN length(CAST(event_id AS BLOB)) <= ? THEN event_id END, "
            "CASE WHEN fact_type IN ('ORDER_OUTCOME', 'EXECUTION') THEN fact_type END "
            "FROM mffu_broker_facts WHERE account_session=?",
            MAX_EVENT_ID_BYTES, account_session,
        )
    if (any(not isinstance(digest, str) or not SHA256.fullmatch(digest) for digest in observations.values())
            or None in facts.values()):
        raise AuditInputError("NORMALIZED_ROW_INVALID")

    counts = dict.fromkeys((
        "matched", "receipt_only", "observation_without_fact", "fact_without_observation",
        "normalized_without_receipt", "digest_or_type_conflict",
    ), 0)
    events = receipts.keys() | observations.keys() | facts.keys()
    if len(events) > MAX_SCOPE_ROWS:
        raise AuditInputError("SCOPE_ROW_LIMIT")
    for event_id in events:
        observed, fact_present = event_id in observations, event_id in facts
        if event_id not in receipts:
            counts["normalized_without_receipt"] += 1
            continue
        digest, fact_type = receipts[event_id]
        if (observed and observations[event_id] != digest) or (fact_present and facts[event_id] != fact_type):
            counts["digest_or_type_conflict"] += 1
        elif observed and fact_present:
            counts["matched"] += 1
        elif observed:
            counts["observation_without_fact"] += 1
        elif fact_present:
            counts["fact_without_observation"] += 1
        else:
            counts["receipt_only"] += 1
    return counts


def audit_readback_copies(manifest_path):
    """Return aggregate consistency evidence without including account labels or events."""
    try:
        manifest_path = Path(manifest_path)
        manifest = _read_manifest(manifest_path)
        root = manifest_path.resolve().parent
        raw = _snapshot(root, manifest.get("raw"))
        normalized = _snapshot(root, manifest.get("normalized"))
        if raw[0].samefile(normalized[0]):
            raise AuditInputError("STORES_NOT_DISTINCT")
        copies = (raw, normalized)
        for copy in copies:
            _verify_copy(*copy)
        account = manifest["account_name"]
        scope = hashlib.sha256(f"MFFU|NinjaTrader|Simulation|{account}".encode("utf-8")).hexdigest()
        session_key = json.dumps([manifest["connection_id"], account], separators=(",", ":"))
        account_session = hashlib.sha256(session_key.encode("utf-8")).hexdigest()
        counts = _compare(raw[0], normalized[0], scope, account_session)
        for copy in copies:
            _verify_copy(*copy)
    except AuditInputError as exc:
        return _report("INDETERMINATE", reason=str(exc))
    except (OSError, ValueError, TypeError, RecursionError, sqlite3.Error):
        return _report("INDETERMINATE", reason="INPUT_UNREADABLE_OR_INVALID")

    total = sum(counts.values())
    status = "EMPTY_SCOPE" if not total else "MATCHED" if counts["matched"] == total else "DISCREPANCIES"
    return _report(status, counts=counts)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    result = audit_readback_copies(parser.parse_args(argv).manifest)
    print(json.dumps(result, sort_keys=True))
    return {"MATCHED": 0, "EMPTY_SCOPE": 1, "DISCREPANCIES": 1, "INDETERMINATE": 2}[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
