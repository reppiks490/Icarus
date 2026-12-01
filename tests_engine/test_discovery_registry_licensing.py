"""The licensing ledger must cover every collector provider and grant nothing."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from icarus_engine.discovery_registry import licensing
from tools.provider_exhaustive_collection import PROVIDERS as COLLECTOR_PROVIDERS

ROOT = Path(__file__).parents[1]
CATALOG = ROOT / "config" / "provider_endpoint_catalog.json"


def _ledger():
    return json.loads(licensing.DEFAULT_PATH.read_text())


def _write(tmp_path, payload):
    path = tmp_path / "provider_licensing.json"
    path.write_text(json.dumps(payload) if not isinstance(payload, str) else payload)
    return path


def test_real_ledger_covers_every_collector_provider():
    ledger = licensing.load()
    assert licensing.coverage(ledger, COLLECTOR_PROVIDERS) == {
        "missing": [], "extra": [], "covered": sorted(COLLECTOR_PROVIDERS)}


def test_real_ledger_covers_every_endpoint_catalog_provider():
    operations = json.loads(CATALOG.read_text())["operations"]
    names = {operation.get("provider") or operation["id"].split(":", 1)[0]
             for operation in operations}
    assert names == set(COLLECTOR_PROVIDERS)
    assert licensing.coverage(licensing.load(), names)["missing"] == []


def test_ledger_grants_no_production_or_redistribution_authority():
    for provider, entry in licensing.load()["providers"].items():
        assert entry["production_data"] == "NOT_AUTHORIZED", provider
        assert entry["redistribution"] in {"PROHIBITED", "UNKNOWN"}, provider
        assert entry["raw_persistence"] == "ENCRYPTED_ARTIFACT_ONLY", provider


def test_credential_requirement_matches_collector_configuration():
    ledger = licensing.load()
    for provider, spec in COLLECTOR_PROVIDERS.items():
        assert ledger["providers"][provider]["credential_required"] is bool(spec["keys"]), provider


def test_snapshot_missing_or_invalid_ledger_is_unavailable(tmp_path):
    assert licensing.snapshot(tmp_path / "absent.json")["status"] == "UNAVAILABLE"
    assert licensing.snapshot(_write(tmp_path, "{bad json"))["status"] == "UNAVAILABLE"


@pytest.mark.parametrize("mutate", [
    lambda d: d.update(schema_version="icarus-provider-licensing-v2"),
    lambda d: d.update(authority="GRANTED"),
    lambda d: d.update(execution_authorized=True),
    lambda d: d.update(production_decision_authorized=True),
    lambda d: d.update(policy=""),
    lambda d: d["providers"]["bybit"].update(license_class="FREE"),
    lambda d: d["providers"]["bybit"].update(redistribution="ALLOWED"),
    lambda d: d["providers"]["bybit"].update(raw_persistence="RAW_ROWS"),
    lambda d: d["providers"]["bybit"].update(production_data="AUTHORIZED"),
    lambda d: d["providers"]["bybit"].update(review="REVIEWED"),
    lambda d: d["providers"]["bybit"].update(
        review="REVIEWED", production_data="AUTHORIZED"),
    lambda d: d["providers"]["bybit"].update(
        production_data="AUTHORIZED", review_evidence="uncited"),
    lambda d: d["providers"]["bybit"].update(review="SKIPPED"),
    lambda d: d["providers"]["bybit"].update(credential_required="yes"),
    lambda d: d["providers"]["bybit"].update(extra="field"),
    lambda d: d.update(extra="field"),
])
def test_tampered_ledger_fails_closed(tmp_path, mutate):
    payload = copy.deepcopy(_ledger())
    mutate(payload)
    with pytest.raises(ValueError):
        licensing.load(_write(tmp_path, payload))
    assert licensing.snapshot(_write(tmp_path, payload))["status"] == "UNAVAILABLE"


def test_duplicate_keys_and_oversized_ledger_fail_closed(tmp_path):
    raw = licensing.DEFAULT_PATH.read_text()
    duplicated = raw.replace('"schema_version": "icarus-provider-licensing-v1",',
                             '"schema_version": "icarus-provider-licensing-v1",\n  "schema_version": "icarus-provider-licensing-v1",', 1)
    with pytest.raises(ValueError):
        licensing.load(_write(tmp_path, duplicated))
    oversized = tmp_path / "big.json"
    oversized.write_bytes(b" " * (licensing.MAX_BYTES + 1))
    with pytest.raises(ValueError):
        licensing.load(oversized)


def test_reviewed_entry_records_a_cited_stance_without_runtime_authority(tmp_path):
    payload = copy.deepcopy(_ledger())
    payload["providers"]["intrinio"].update(
        review="REVIEWED", production_data="AUTHORIZED",
        review_evidence="vendor-license-review-2026-12-01")
    path = _write(tmp_path, payload)
    assert licensing.load(path)["providers"]["intrinio"]["production_data"] == "AUTHORIZED"
    snapshot = licensing.snapshot(path)
    assert snapshot["status"] == "AVAILABLE"
    assert snapshot["execution_authorized"] is False
    assert snapshot["production_decision_authorized"] is False


def test_missing_provider_entry_is_caught_by_coverage(tmp_path):
    payload = copy.deepcopy(_ledger())
    payload["providers"].pop("intrinio")
    ledger = licensing.load(_write(tmp_path, payload))
    assert licensing.coverage(ledger, COLLECTOR_PROVIDERS)["missing"] == ["intrinio"]


def test_coverage_rejects_an_unvalidated_ledger():
    with pytest.raises(ValueError):
        licensing.coverage({"providers": []}, ["bybit"])
