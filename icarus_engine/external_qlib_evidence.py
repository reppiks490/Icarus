"""Read a pinned Qlib execution artifact for the existing ASCENDANCY panel.

An independently obtained receipt digest binds this read to a particular
recorded run. Hashes prove byte integrity, not market usefulness or entitlement.
Reading this module never imports Qlib, starts a job, or changes trading state.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
from typing import Any, Mapping

SCHEMA = "icarus-qlib-native-execution-v1"
PROJECTION_SCHEMA = "icarus-qlib-execution-evidence-v1"
RECEIPT_NAME = "native_receipt.json"
MAX_RECEIPT_BYTES = 128 * 1024
MAX_ARTIFACT_BYTES = 16 * 1024 * 1024
MAX_TOTAL_BYTES = 64 * 1024 * 1024
MAX_ARTIFACTS = 128
MAX_ENTRIES = 256
HEX40 = re.compile(r"[0-9a-f]{40}\Z")
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
SEGMENT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}\Z")
UTC_TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|\+00:00)\Z")
CHECKS = frozenset({
    "upstream_dump_executed", "structural_binary_parity",
    "native_calendar_readback", "native_instrument_readback",
    "native_feature_readback", "native_expression_readback",
    "native_model_fit", "native_model_predict", "chronological_split_verified",
})
REQUIRED_ARTIFACTS = frozenset({
    "raw/synthetic-bars.csv", "staged/manifest.json", "staged/qlib-bars.csv",
    "staged/candidate_handoff/handoff.json",
    "staged/candidate_handoff/evidence_record.json",
    "prepared/prepare_manifest.json", "prepared/qlib_input/NQH2026.csv",
    "native/calendars/5min.txt", "native/instruments/all.txt",
    "experiment_plan.json", "structural_verification.json", "readback.json",
    "model.json", "predictions.csv", "environment.json",
    *(f"native/features/nqh2026/{field}.5min.bin"
      for field in ("open", "high", "low", "close", "volume", "factor")),
})
DENIED_FLAGS = ("model_approved", "forecasting_validated", "market_validated", "execution_authorized")
SOURCE_FLAGS = ("producer_tree_clean", "qlib_tree_clean", "qlib_import_verified")
RECEIPT_KEYS = frozenset({
    "schema_version", "status", "evidence_kind", "data_kind", "producer_repository",
    "producer_revision", "qlib_repository", "qlib_revision", "qlib_version", "fixture_id",
    "synthetic_data", "contract_id", "frequency", "rows", "train_rows", "test_rows", "checks",
    "model_trained", *DENIED_FLAGS, "authority_granted", "created_at_utc", "handoff_id",
    "runner_sha256", "qlib_dump_sha256", *SOURCE_FLAGS, "source_files", "artifacts",
})
PRODUCER_SOURCE_PATHS = frozenset({
    "icarus_engine/__init__.py", "icarus_engine/external_qlib_native.py",
    "icarus_engine/external_qlib_prepare.py", "icarus_engine/external_qlib_verify.py",
    "icarus_engine/external_research.py", "icarus_engine/external_research_verify.py",
})
ENV_KEYS = (
    "ICARUS_QLIB_NATIVE_EVIDENCE_ROOT",
    "ICARUS_QLIB_NATIVE_RECEIPT_SHA256",
    "ICARUS_QLIB_NATIVE_PRODUCER_REVISION",
    "ICARUS_QLIB_NATIVE_UPSTREAM_REVISION",
)


class NativeEvidenceRejected(ValueError):
    """A stable, non-sensitive rejection code suitable for a status panel."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise NativeEvidenceRejected(code)


def _matches(pattern, value) -> bool:
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _unique(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, "DUPLICATE_JSON_KEY")
        result[key] = value
    return result


def _nonfinite(_value):
    raise NativeEvidenceRejected("NONFINITE_JSON_NUMBER")


def _json(raw: bytes):
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_nonfinite)
    except NativeEvidenceRejected:
        raise
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise NativeEvidenceRejected("INVALID_RECEIPT_JSON") from exc


def _is_link(info) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    )


def _signature(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _safe_root(root) -> Path:
    try:
        path = Path(root)
        _require(path.is_absolute(), "ARTIFACT_ROOT_NOT_ABSOLUTE")
        for item in (path, *path.parents):
            info = item.lstat()
            _require(not _is_link(info) and stat.S_ISDIR(info.st_mode), "UNSAFE_ARTIFACT_ROOT")
        return path
    except (OSError, TypeError, ValueError) as exc:
        if isinstance(exc, NativeEvidenceRejected):
            raise
        raise NativeEvidenceRejected("ARTIFACT_ROOT_UNAVAILABLE") from exc


def _path_text(value) -> str:
    _require(isinstance(value, str) and len(value) <= 512, "UNSAFE_ARTIFACT_PATH")
    parts = value.split("/")
    _require(1 <= len(parts) <= 8 and all(_matches(SEGMENT, part) for part in parts),
             "UNSAFE_ARTIFACT_PATH")
    _require(all(part not in {".", ".."} and not part.endswith(".") for part in parts),
             "UNSAFE_ARTIFACT_PATH")
    return value


def _read_regular(path: Path, maximum: int, *, capture: bool = False):
    """Bound reads and refuse linked, special, or changing files."""
    try:
        before = path.lstat()
        _require(not _is_link(before) and stat.S_ISREG(before.st_mode), "UNSAFE_ARTIFACT_FILE")
        _require(before.st_size <= maximum, "ARTIFACT_TOO_LARGE")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        fd = os.open(path, flags)
        with os.fdopen(fd, "rb") as stream:
            opened = os.fstat(stream.fileno())
            _require(stat.S_ISREG(opened.st_mode) and _signature(before) == _signature(opened),
                     "ARTIFACT_CHANGED_DURING_READ")
            digest = hashlib.sha256()
            size = 0
            chunks = []
            while True:
                block = stream.read(min(65536, maximum - size + 1))
                if not block:
                    break
                size += len(block)
                _require(size <= maximum, "ARTIFACT_TOO_LARGE")
                digest.update(block)
                if capture:
                    chunks.append(block)
            after = os.fstat(stream.fileno())
        final = path.lstat()
        _require(_signature(before) == _signature(after) == _signature(final),
                 "ARTIFACT_CHANGED_DURING_READ")
        return digest.hexdigest(), size, b"".join(chunks) if capture else None, _signature(final)
    except OSError as exc:
        raise NativeEvidenceRejected("ARTIFACT_UNAVAILABLE") from exc


def _inventory(root: Path):
    files = set()
    directories = set()
    pending = [(root, "")]
    entries = 0
    try:
        while pending:
            folder, prefix = pending.pop()
            with os.scandir(folder) as items:
                for item in items:
                    entries += 1
                    _require(entries <= MAX_ENTRIES, "ARTIFACT_INVENTORY_TOO_LARGE")
                    relative = _path_text(prefix + item.name)
                    info = item.stat(follow_symlinks=False)
                    _require(not _is_link(info), "UNSAFE_ARTIFACT_FILE")
                    if stat.S_ISDIR(info.st_mode):
                        directories.add(relative)
                        pending.append((Path(item.path), relative + "/"))
                    else:
                        _require(stat.S_ISREG(info.st_mode), "UNSAFE_ARTIFACT_FILE")
                        files.add(relative)
    except OSError as exc:
        raise NativeEvidenceRejected("ARTIFACT_UNAVAILABLE") from exc
    return files, directories


def _observation_time(value) -> datetime:
    _require(_matches(UTC_TIME, value), "INVALID_RECEIPT_TIME")
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise NativeEvidenceRejected("INVALID_RECEIPT_TIME") from exc


def read_qlib_execution_evidence(
    root, *, expected_receipt_sha256: str, expected_producer_revision: str,
    expected_qlib_revision: str, now: datetime | None = None, max_age_seconds: int = 86400,
) -> dict[str, Any]:
    """Verify a separately pinned artifact and project its recorded result.

    The caller must obtain all expectations independently of the artifact root.
    Stale evidence retains its historical result with freshness=STALE. Future
    timestamps are rejected. This is not a native process or market-data probe.
    """
    _require(_matches(HEX64, expected_receipt_sha256), "EXPECTED_RECEIPT_DIGEST_INVALID")
    _require(_matches(HEX40, expected_producer_revision), "EXPECTED_PRODUCER_REVISION_INVALID")
    _require(_matches(HEX40, expected_qlib_revision), "EXPECTED_QLIB_REVISION_INVALID")
    _require(type(max_age_seconds) is int and 0 < max_age_seconds <= 365 * 86400,
             "INVALID_FRESHNESS_BOUND")
    observed_now = datetime.now(timezone.utc) if now is None else now
    _require(isinstance(observed_now, datetime) and observed_now.tzinfo is not None
             and observed_now.utcoffset() is not None, "INVALID_OBSERVATION_CLOCK")
    folder = _safe_root(root)
    receipt_hash, _, raw, receipt_stat = _read_regular(folder / RECEIPT_NAME, MAX_RECEIPT_BYTES, capture=True)
    _require(receipt_hash == expected_receipt_sha256, "RECEIPT_DIGEST_MISMATCH")
    receipt = _json(raw)
    _require(isinstance(receipt, dict) and receipt.get("schema_version") == SCHEMA,
             "UNSUPPORTED_RECEIPT_SCHEMA")
    _require(set(receipt) == RECEIPT_KEYS, "RECEIPT_FIELDS_MISMATCH")
    _require(receipt.get("status") == "PASS", "NATIVE_RUN_NOT_PASSED")
    _require(receipt.get("producer_repository") == "reppiks490/Icarus"
             and receipt.get("producer_revision") == expected_producer_revision,
             "PRODUCER_IDENTITY_MISMATCH")
    _require(receipt.get("qlib_repository") == "microsoft/qlib"
             and receipt.get("qlib_revision") == expected_qlib_revision
             and receipt.get("qlib_version") == "0.9.7", "QLIB_IDENTITY_MISMATCH")
    _require(receipt.get("evidence_kind") == "SYNTHETIC_INTEROPERABILITY"
             and receipt.get("data_kind") == "synthetic"
             and receipt.get("synthetic_data") is True
             and receipt.get("fixture_id") == "icarus-qlib-synthetic-bars-v1",
             "DATASET_KIND_MISMATCH")
    _require(receipt.get("contract_id") == "NQH2026" and receipt.get("frequency") == "5min",
             "FIXTURE_IDENTITY_MISMATCH")
    for key, expected in (("rows", 24), ("train_rows", 16), ("test_rows", 8)):
        _require(type(receipt.get(key)) is int and receipt[key] == expected, "FIXTURE_SPLIT_MISMATCH")
    checks = receipt.get("checks")
    _require(isinstance(checks, dict) and set(checks) == CHECKS
             and all(value is True for value in checks.values()), "NATIVE_CHECKS_INCOMPLETE")
    _require(receipt.get("model_trained") is True, "NATIVE_MODEL_NOT_TRAINED")
    _require(receipt.get("authority_granted") == "NONE"
             and all(receipt.get(flag) is False for flag in DENIED_FLAGS), "AUTHORITY_ESCALATION")
    _require(all(receipt.get(flag) is True for flag in SOURCE_FLAGS), "SOURCE_BINDING_INCOMPLETE")
    for field in ("handoff_id", "runner_sha256", "qlib_dump_sha256"):
        _require(_matches(HEX64, receipt.get(field)), "SOURCE_DIGEST_INVALID")
    source_files = receipt.get("source_files")
    _require(isinstance(source_files, list) and 1 <= len(source_files) <= 32,
             "SOURCE_FILES_INVALID")
    source_paths = set()
    for source in source_files:
        _require(isinstance(source, dict) and set(source) == {"path", "sha256"}, "SOURCE_FILES_INVALID")
        source_path = _path_text(source["path"])
        _require(source_path not in source_paths and _matches(HEX64, source["sha256"]),
                 "SOURCE_FILES_INVALID")
        source_paths.add(source_path)
    _require(source_paths == PRODUCER_SOURCE_PATHS, "SOURCE_FILES_INVALID")
    _require({"path": "icarus_engine/external_qlib_native.py", "sha256": receipt["runner_sha256"]}
             in source_files, "RUNNER_DIGEST_MISMATCH")
    created = _observation_time(receipt.get("created_at_utc"))
    age = (observed_now.astimezone(timezone.utc) - created).total_seconds()
    _require(age >= 0, "RECEIPT_FROM_FUTURE")

    artifacts = receipt.get("artifacts")
    _require(isinstance(artifacts, list) and 1 <= len(artifacts) <= MAX_ARTIFACTS,
             "ARTIFACT_MANIFEST_INVALID")
    declared = {}
    folded = set()
    total = 0
    for artifact in artifacts:
        _require(isinstance(artifact, dict) and set(artifact) == {"path", "sha256", "size_bytes"},
                 "ARTIFACT_MANIFEST_INVALID")
        relative = _path_text(artifact["path"])
        _require(relative.casefold() != RECEIPT_NAME and relative.casefold() not in folded,
                 "DUPLICATE_ARTIFACT_PATH")
        folded.add(relative.casefold())
        _require(_matches(HEX64, artifact["sha256"]), "ARTIFACT_DIGEST_INVALID")
        size = artifact["size_bytes"]
        _require(type(size) is int and 0 <= size <= MAX_ARTIFACT_BYTES, "ARTIFACT_SIZE_INVALID")
        total += size
        _require(total <= MAX_TOTAL_BYTES, "ARTIFACT_BUDGET_EXCEEDED")
        declared[relative] = artifact
    _require(REQUIRED_ARTIFACTS.issubset(declared), "REQUIRED_ARTIFACT_MISSING")
    files, directories = _inventory(folder)
    expected_directories = {"/".join(path.split("/")[:index])
                            for path in declared for index in range(1, len(path.split("/")))}
    _require(files == set(declared) | {RECEIPT_NAME} and directories == expected_directories,
             "ARTIFACT_INVENTORY_MISMATCH")
    artifact_stats = {}
    for relative, artifact in declared.items():
        actual_hash, actual_size, _, artifact_stat = _read_regular(folder / relative, artifact["size_bytes"])
        _require(actual_hash == artifact["sha256"] and actual_size == artifact["size_bytes"],
                 "ARTIFACT_DIGEST_MISMATCH")
        artifact_stats[relative] = artifact_stat
    # Do not return a passing observation if the trust root changes while reading.
    final_hash, _, _, final_stat = _read_regular(folder / RECEIPT_NAME, MAX_RECEIPT_BYTES)
    _require(final_hash == receipt_hash and final_stat == receipt_stat
             and _inventory(folder) == (files, directories),
             "ARTIFACT_CHANGED_DURING_READ")
    try:
        for relative, verified_stat in artifact_stats.items():
            current = (folder / relative).lstat()
            _require(not _is_link(current) and stat.S_ISREG(current.st_mode)
                     and _signature(current) == verified_stat, "ARTIFACT_CHANGED_DURING_READ")
    except OSError as exc:
        raise NativeEvidenceRejected("ARTIFACT_UNAVAILABLE") from exc
    return {
        "schema_version": PROJECTION_SCHEMA,
        "status": "PASS", "evidence_state": "VERIFIED_RECEIPT", "error_code": None,
        "freshness": "FRESH" if age <= max_age_seconds else "STALE",
        "created_at_utc": created.isoformat().replace("+00:00", "Z"),
        "age_seconds": round(age, 3), "max_age_seconds": max_age_seconds,
        "dataset_kind": "synthetic", "evidence_kind": "SYNTHETIC_INTEROPERABILITY",
        "fixture_id": receipt["fixture_id"], "rows": 24, "train_rows": 16, "test_rows": 8,
        "contract_id": "NQH2026", "frequency": "5min",
        "producer_repository": "reppiks490/Icarus", "producer_revision": expected_producer_revision,
        "qlib_repository": "microsoft/qlib", "qlib_revision": expected_qlib_revision,
        "qlib_version": "0.9.7", "receipt_sha256": receipt_hash,
        "handoff_id": receipt["handoff_id"], "artifact_count": len(artifacts), "bytes_verified": total,
        "native_runtime_executed": True, "structural_binary_parity": True,
        "native_checks": {key: True for key in sorted(CHECKS)},
        "model_trained": True, "model_approved": False, "forecasting_validated": False,
        "market_validated": False, "execution_authorized": False,
        "production_decision_authorized": False, "authority_granted": "NONE",
        "verification_scope": "Pinned recorded run and artifact integrity; synthetic interoperability only.",
    }


def configured_qlib_evidence(*, environ: Mapping[str, str] | None = None, now=None) -> dict[str, Any]:
    """Fail isolated projection for the existing authenticated capability route."""
    config = os.environ if environ is None else environ
    values = [config.get(key, "") for key in ENV_KEYS]
    empty = {
        "schema_version": PROJECTION_SCHEMA, "status": "NOT_CONFIGURED",
        "evidence_state": "UNAVAILABLE", "error_code": None, "freshness": "UNKNOWN",
        "dataset_kind": None, "native_runtime_executed": None, "structural_binary_parity": None,
        "model_trained": None, "model_approved": False, "forecasting_validated": False,
        "market_validated": False, "execution_authorized": False,
        "production_decision_authorized": False, "authority_granted": "NONE",
    }
    if not any(values):
        return empty
    if not all(isinstance(value, str) and value.strip() for value in values):
        return {**empty, "status": "CONFIGURATION_ERROR", "error_code": "CONFIGURATION_INCOMPLETE"}
    try:
        return read_qlib_execution_evidence(values[0], expected_receipt_sha256=values[1],
            expected_producer_revision=values[2], expected_qlib_revision=values[3], now=now)
    except NativeEvidenceRejected as exc:
        return {**empty, "status": "REJECTED", "error_code": exc.code}
