"""Receipt integrity and native-route tests; fixtures do not execute Qlib."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import urllib.error
import urllib.request

import pytest

from icarus_engine.external_qlib_evidence import (
    CHECKS, ENV_KEYS, NativeEvidenceRejected, REQUIRED_ARTIFACTS,
    configured_qlib_evidence, read_qlib_execution_evidence,
)

PRODUCER = "1" * 40
UPSTREAM = "da920b7f954f48ab1bb64117c976710de198373e"
NOW = datetime(2026, 12, 10, 2, 0, tzinfo=timezone.utc)
SOURCE_PATHS = (
    "icarus_engine/__init__.py", "icarus_engine/external_qlib_native.py",
    "icarus_engine/external_qlib_prepare.py", "icarus_engine/external_qlib_verify.py",
    "icarus_engine/external_research.py", "icarus_engine/external_research_verify.py",
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def bundle(tmp_path):
    """Unit-only declared bytes. This is never published as native-run evidence."""
    root = tmp_path / "artifact"
    root.mkdir()
    artifacts = []
    for relative in sorted(REQUIRED_ARTIFACTS):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = ("unit-test-artifact:" + relative + "\n").encode()
        path.write_bytes(raw)
        artifacts.append({"path": relative, "sha256": digest(raw), "size_bytes": len(raw)})
    receipt = {
        "schema_version": "icarus-qlib-native-execution-v1", "status": "PASS",
        "evidence_kind": "SYNTHETIC_INTEROPERABILITY", "data_kind": "synthetic",
        "producer_repository": "reppiks490/Icarus", "producer_revision": PRODUCER,
        "qlib_repository": "microsoft/qlib", "qlib_revision": UPSTREAM, "qlib_version": "0.9.7",
        "fixture_id": "icarus-qlib-synthetic-bars-v1", "synthetic_data": True,
        "contract_id": "NQH2026", "frequency": "5min", "rows": 24, "train_rows": 16, "test_rows": 8,
        "checks": {name: True for name in CHECKS}, "model_trained": True,
        "model_approved": False, "forecasting_validated": False, "market_validated": False,
        "execution_authorized": False, "authority_granted": "NONE",
        "created_at_utc": (NOW - timedelta(seconds=60)).isoformat().replace("+00:00", "Z"),
        "handoff_id": "a" * 64, "runner_sha256": "b" * 64, "qlib_dump_sha256": "c" * 64,
        "producer_tree_clean": True, "qlib_tree_clean": True, "qlib_import_verified": True,
        "source_files": [{"path": path, "sha256": "b" * 64} for path in SOURCE_PATHS],
        "artifacts": artifacts,
    }
    return root, receipt


def write_receipt(bundle):
    root, receipt = bundle
    raw = (json.dumps(receipt, sort_keys=True, allow_nan=False) + "\n").encode()
    (root / "native_receipt.json").write_bytes(raw)
    return digest(raw)


def read_bundle(bundle, **kwargs):
    expected = write_receipt(bundle)
    options = dict(expected_receipt_sha256=expected, expected_producer_revision=PRODUCER,
                   expected_qlib_revision=UPSTREAM, now=NOW)
    options.update(kwargs)
    return read_qlib_execution_evidence(bundle[0], **options)


def configure(monkeypatch, bundle):
    values = (str(bundle[0]), write_receipt(bundle), PRODUCER, UPSTREAM)
    for key, value in zip(ENV_KEYS, values):
        monkeypatch.setenv(key, value)


def test_validated_projection_keeps_execution_structural_and_authority_separate(bundle):
    before = {path.relative_to(bundle[0]): path.read_bytes() for path in bundle[0].rglob("*") if path.is_file()}
    result = read_bundle(bundle)
    assert result["status"] == "PASS" and result["evidence_state"] == "VERIFIED_RECEIPT"
    assert result["dataset_kind"] == "synthetic"
    assert result["native_runtime_executed"] is True and result["structural_binary_parity"] is True
    assert result["model_trained"] is True and result["model_approved"] is False
    assert result["market_validated"] is False and result["execution_authorized"] is False
    assert result["production_decision_authorized"] is False and result["authority_granted"] == "NONE"
    assert result["age_seconds"] == 60 and result["freshness"] == "FRESH"
    assert result["producer_revision"] == PRODUCER and result["qlib_revision"] == UPSTREAM
    assert "artifacts" not in result and "source_files" not in result
    assert str(bundle[0]) not in json.dumps(result)
    assert all((bundle[0] / path).read_bytes() == data for path, data in before.items())


@pytest.mark.parametrize("field,value,reason", [
    ("schema_version", "icarus-qlib-native-structural-verify-v1", "UNSUPPORTED_RECEIPT_SCHEMA"),
    ("status", "FAIL", "NATIVE_RUN_NOT_PASSED"),
    ("producer_revision", "2" * 40, "PRODUCER_IDENTITY_MISMATCH"),
    ("producer_repository", "unknown/producer", "PRODUCER_IDENTITY_MISMATCH"),
    ("qlib_revision", "3" * 40, "QLIB_IDENTITY_MISMATCH"),
    ("qlib_version", "unknown", "QLIB_IDENTITY_MISMATCH"),
    ("data_kind", "market", "DATASET_KIND_MISMATCH"),
    ("synthetic_data", 1, "DATASET_KIND_MISMATCH"),
    ("fixture_id", "unrelated-fixture", "DATASET_KIND_MISMATCH"),
    ("contract_id", "NQ", "FIXTURE_IDENTITY_MISMATCH"),
    ("rows", "24", "FIXTURE_SPLIT_MISMATCH"),
    ("train_rows", True, "FIXTURE_SPLIT_MISMATCH"),
    ("test_rows", 7, "FIXTURE_SPLIT_MISMATCH"),
    ("model_trained", False, "NATIVE_MODEL_NOT_TRAINED"),
    ("model_approved", True, "AUTHORITY_ESCALATION"),
    ("forecasting_validated", True, "AUTHORITY_ESCALATION"),
    ("market_validated", True, "AUTHORITY_ESCALATION"),
    ("execution_authorized", True, "AUTHORITY_ESCALATION"),
    ("authority_granted", "RESEARCH", "AUTHORITY_ESCALATION"),
    ("producer_tree_clean", False, "SOURCE_BINDING_INCOMPLETE"),
    ("qlib_tree_clean", "true", "SOURCE_BINDING_INCOMPLETE"),
    ("qlib_import_verified", False, "SOURCE_BINDING_INCOMPLETE"),
    ("runner_sha256", "d" * 64, "RUNNER_DIGEST_MISMATCH"),
    ("source_files", [], "SOURCE_FILES_INVALID"),
    ("handoff_id", "short", "SOURCE_DIGEST_INVALID"),
    ("created_at_utc", "2026-12-10T01:59:00", "INVALID_RECEIPT_TIME"),
    ("created_at_utc", "2026-12-10T01:59:00+02:00", "INVALID_RECEIPT_TIME"),
    ("created_at_utc", "2026-12-10T02:00:01Z", "RECEIPT_FROM_FUTURE"),
])
def test_receipt_claims_fail_closed(bundle, field, value, reason):
    bundle[1][field] = value
    with pytest.raises(NativeEvidenceRejected, match=reason):
        read_bundle(bundle)


@pytest.mark.parametrize("change", [False, 1, "true", None])
def test_structural_success_never_substitutes_for_native_execution(bundle, change):
    bundle[1]["checks"]["native_model_predict"] = change
    with pytest.raises(NativeEvidenceRejected, match="NATIVE_CHECKS_INCOMPLETE"):
        read_bundle(bundle)


def test_unknown_authority_field_and_unrecognized_check_rejected(bundle):
    bundle[1]["production_decision_authorized"] = True
    with pytest.raises(NativeEvidenceRejected, match="RECEIPT_FIELDS_MISMATCH"):
        read_bundle(bundle)
    del bundle[1]["production_decision_authorized"]
    bundle[1]["checks"]["future_model_approval"] = True
    with pytest.raises(NativeEvidenceRejected, match="NATIVE_CHECKS_INCOMPLETE"):
        read_bundle(bundle)


def test_receipt_hash_is_an_independent_required_expectation(bundle):
    expected = write_receipt(bundle)
    bundle[1]["created_at_utc"] = "2026-12-10T01:58:00Z"
    write_receipt(bundle)
    with pytest.raises(NativeEvidenceRejected, match="RECEIPT_DIGEST_MISMATCH"):
        read_qlib_execution_evidence(bundle[0], expected_receipt_sha256=expected,
            expected_producer_revision=PRODUCER, expected_qlib_revision=UPSTREAM, now=NOW)


@pytest.mark.parametrize("corruption,reason", [
    ('{"status":"PASS","status":"FAIL"}', "DUPLICATE_JSON_KEY"),
    ('{"value":NaN}', "NONFINITE_JSON_NUMBER"),
    ('{"value":Infinity}', "NONFINITE_JSON_NUMBER"),
    ('{', "INVALID_RECEIPT_JSON"),
    ('[]', "UNSUPPORTED_RECEIPT_SCHEMA"),
])
def test_malformed_receipt_never_becomes_evidence(bundle, corruption, reason):
    raw = corruption.encode()
    (bundle[0] / "native_receipt.json").write_bytes(raw)
    with pytest.raises(NativeEvidenceRejected, match=reason):
        read_qlib_execution_evidence(bundle[0], expected_receipt_sha256=digest(raw),
            expected_producer_revision=PRODUCER, expected_qlib_revision=UPSTREAM, now=NOW)


@pytest.mark.parametrize("kind", ["changed", "missing", "extra", "empty_directory"])
def test_inventory_and_bytes_fail_closed(bundle, kind):
    target = bundle[0] / "model.json"
    if kind == "changed":
        target.write_bytes(b"x" * target.stat().st_size)
    elif kind == "missing":
        target.unlink()
    elif kind == "extra":
        (bundle[0] / "unexpected.json").write_text("{}")
    else:
        (bundle[0] / "unexpected").mkdir()
    with pytest.raises(NativeEvidenceRejected, match="ARTIFACT_(DIGEST|INVENTORY)_MISMATCH"):
        read_bundle(bundle)


@pytest.mark.parametrize("relative", ["../outside", "/absolute", "a\\b", "a/../b", ".hidden", "a//b"])
def test_manifest_traversal_is_rejected_before_open(bundle, relative):
    bundle[1]["artifacts"][0]["path"] = relative
    with pytest.raises(NativeEvidenceRejected, match="UNSAFE_ARTIFACT_PATH"):
        read_bundle(bundle)


def test_duplicate_case_insensitive_manifest_path_and_missing_required_path(bundle):
    bundle[1]["artifacts"].append(dict(bundle[1]["artifacts"][0]))
    with pytest.raises(NativeEvidenceRejected, match="DUPLICATE_ARTIFACT_PATH"):
        read_bundle(bundle)
    bundle[1]["artifacts"].pop()
    bundle[1]["artifacts"].pop()
    with pytest.raises(NativeEvidenceRejected, match="REQUIRED_ARTIFACT_MISSING"):
        read_bundle(bundle)


def test_manifest_sizes_are_bounded_not_boolean(bundle):
    bundle[1]["artifacts"][0]["size_bytes"] = True
    with pytest.raises(NativeEvidenceRejected, match="ARTIFACT_SIZE_INVALID"):
        read_bundle(bundle)


def test_receipt_age_does_not_rewrite_past_native_execution(bundle):
    result = read_bundle(bundle, now=NOW + timedelta(days=2))
    assert result["freshness"] == "STALE"
    assert result["native_runtime_executed"] is True
    assert result["status"] == "PASS" and result["market_validated"] is False
    with pytest.raises(NativeEvidenceRejected, match="INVALID_OBSERVATION_CLOCK"):
        read_bundle(bundle, now=NOW.replace(tzinfo=None))


def test_links_and_special_files_are_not_followed(bundle, tmp_path):
    target = bundle[0] / "model.json"
    original = tmp_path / "private-do-not-follow.json"
    target.rename(original)
    try:
        target.symlink_to(original)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation unavailable")
    with pytest.raises(NativeEvidenceRejected, match="UNSAFE_ARTIFACT_FILE"):
        read_bundle(bundle)
    target.unlink()
    if hasattr(os, "mkfifo"):
        os.mkfifo(target)
        with pytest.raises(NativeEvidenceRejected, match="UNSAFE_ARTIFACT_FILE"):
            read_bundle(bundle)


def test_linked_root_is_rejected(bundle, tmp_path):
    linked = tmp_path / "linked"
    try:
        linked.symlink_to(bundle[0], target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation unavailable")
    expected = write_receipt(bundle)
    with pytest.raises(NativeEvidenceRejected, match="UNSAFE_ARTIFACT_ROOT"):
        read_qlib_execution_evidence(linked, expected_receipt_sha256=expected,
            expected_producer_revision=PRODUCER, expected_qlib_revision=UPSTREAM, now=NOW)


def test_absent_or_partial_configuration_never_scans_disk(monkeypatch):
    monkeypatch.setattr("icarus_engine.external_qlib_evidence._safe_root",
                        lambda *_: pytest.fail("must not inspect disk"))
    missing = configured_qlib_evidence(environ={})
    assert missing["status"] == "NOT_CONFIGURED" and missing["native_runtime_executed"] is None
    partial = configured_qlib_evidence(environ={ENV_KEYS[0]: "/private/path"})
    assert partial["status"] == "CONFIGURATION_ERROR"
    invalid = dict(zip(ENV_KEYS, ["/private/path", "wrong", PRODUCER, UPSTREAM]))
    result = configured_qlib_evidence(environ=invalid)
    assert result["status"] == "REJECTED" and result["error_code"] == "EXPECTED_RECEIPT_DIGEST_INVALID"
    assert "/private/path" not in json.dumps(result)


def test_oversized_json_integer_is_isolated_as_invalid_evidence(bundle, monkeypatch):
    import sys
    limit = getattr(sys, "get_int_max_str_digits", lambda: 0)()
    if limit == 0:
        pytest.skip("interpreter has no integer conversion limit")
    raw = ('{"unexpected":' + '9' * (limit + 1) + '}').encode()
    (bundle[0] / "native_receipt.json").write_bytes(raw)
    config = dict(zip(ENV_KEYS, [str(bundle[0]), digest(raw), PRODUCER, UPSTREAM]))
    result = configured_qlib_evidence(environ=config, now=NOW)
    assert result["status"] == "REJECTED" and result["error_code"] == "INVALID_RECEIPT_JSON"


def test_artifact_mutated_after_its_hash_is_still_rejected(bundle, monkeypatch):
    from icarus_engine import external_qlib_evidence as reader
    original = reader._read_regular

    def change_earlier_file(path, *args, **kwargs):
        result = original(path, *args, **kwargs)
        if path.name == "structural_verification.json":
            earlier = bundle[0] / "environment.json"
            earlier.write_bytes(b"x" * earlier.stat().st_size)
        return result

    monkeypatch.setattr(reader, "_read_regular", change_earlier_file)
    with pytest.raises(NativeEvidenceRejected, match="ARTIFACT_CHANGED_DURING_READ"):
        read_bundle(bundle)


def test_native_capability_payload_is_extended_without_provider_count_inflation(bundle, monkeypatch):
    from icarus_engine.ascendancy.capabilities import capability_snapshot
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    baseline = capability_snapshot()
    bundle[1]["created_at_utc"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    configure(monkeypatch, bundle)
    current = capability_snapshot()
    assert current["providers"] == baseline["providers"]
    assert current["provider_count"] == baseline["provider_count"]
    assert current["verified_count"] == baseline["verified_count"]
    assert current["external_research"]["qlib"]["status"] == "PASS"
    (bundle[0] / "model.json").unlink()
    rejected = capability_snapshot()
    assert rejected["external_research"]["qlib"]["status"] == "REJECTED"
    assert rejected["providers"] == baseline["providers"]


def test_native_authenticated_http_route_exposes_only_bounded_projection(bundle, monkeypatch, tmp_path):
    from icarus_engine.runtime import Journal, Portfolio
    from icarus_engine.server import serve
    bundle[1]["created_at_utc"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    configure(monkeypatch, bundle)
    port = Portfolio(Journal(":memory:"), str(tmp_path / "runtime"))
    srv = serve(port, 0, token="qlib-evidence-test-owner", start=False)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def request(auth=True):
        headers = {"Authorization": "Bearer qlib-evidence-test-owner"} if auth else {}
        req = urllib.request.Request(base + "/api/ascendancy/capabilities", headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=10) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as exc:
            return exc.code, json.load(exc)

    try:
        assert request(False)[0] == 401
        status, body = request()
        assert status == 200 and body["external_research"]["qlib"]["status"] == "PASS"
        assert str(bundle[0]) not in json.dumps(body)
        assert body["execution_authorized"] is False
        (bundle[0] / "native_receipt.json").write_text("broken receipt")
        status, body = request()
        assert status == 200 and body["provider_count"] > 0
        assert body["external_research"]["qlib"]["error_code"] == "RECEIPT_DIGEST_MISMATCH"
        assert body["external_research"]["qlib"]["native_runtime_executed"] is None
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(5)
        port.journal.con.close()


def test_shipped_native_qlib_ui_contract():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node unavailable; required in native Qlib CI")
    test = Path(__file__).with_name("test_external_qlib_ui.cjs")
    result = subprocess.run([node, "--test", str(test)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
