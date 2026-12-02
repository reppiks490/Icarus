"""Readiness is a projection of committed receipts, never authority to collect."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

from icarus_engine.discovery_registry import licensing
from icarus_engine.discovery_registry.federation import (
    PROVIDER_DOMAINS,
    READINESS_SCHEMA,
    ProviderFederator,
)

ROOT = Path(__file__).parents[1]
NOW = datetime(2026, 12, 1, 18, 0, tzinfo=timezone.utc)
STATUSES = {"COLLECTED_PARTIAL", "BLOCKED_MISSING_CREDENTIAL", "BLOCKED_AUTHENTICATION",
            "QUOTA_OR_RATE_LIMIT_PAUSED", "NO_READY_JOBS", "STALE_PROVIDER_EVIDENCE",
            "MISSING_PROVIDER_EVIDENCE", "MALFORMED_PROVIDER_EVIDENCE",
            "STANDBY_PREFERRED_OWNER"}
OPERATIONS = [
    {"provider": "twelve", "id": "twelve:get:/time_series", "method": "GET", "path": "/time_series"},
    {"provider": "tickstream", "id": "tickstream:get:/bars", "method": "GET", "path": "/bars"},
    {"provider": "tickstream", "id": "tickstream:post:/exec/order", "method": "POST", "path": "/exec/order"},
]


def collection(provider, *, status="COLLECTED_PARTIAL", pages=1, substantive=None,
               minutes=5, verified=(), blocked=(), credential=True, endpoint_count="auto"):
    if endpoint_count == "auto":
        endpoint_count = sum(operation["provider"] == provider for operation in OPERATIONS)
    return {
        "schema_version": "provider-collection-receipt-v1",
        "completed_at_utc": (NOW - timedelta(minutes=minutes)).isoformat(),
        "providers": {provider: {
            "status": status,
            "collected_pages": pages,
            "substantive_work_performed": pages > 0 if substantive is None else substantive,
            "credential_present": credential,
            "endpoint_count": endpoint_count,
            "verified_operations": list(verified),
            "blocked": list(blocked),
        }},
    }


def standby(provider="bybit", repository="reppiks490/Icarus-engine"):
    return {
        "schema_version": "icarus-provider-owner-standby-v1",
        "run_id": "run-20261201",
        "provider": provider,
        "credential_present": False,
        "preferred_repository": repository,
        "status": "STANDBY_PREFERRED_OWNER",
        "execution_authorized": False,
        "chatgpt_tokens_used": 0,
        "paid_model_calls": 0,
        "databento_excluded": True,
    }


def projection(tmp_path, receipts, operations=OPERATIONS):
    latest = tmp_path / "latest"
    latest.mkdir(parents=True, exist_ok=True)
    for provider, payload in receipts.items():
        (latest / f"{provider}.json").write_text(
            payload if isinstance(payload, str) else json.dumps(payload))
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"operations": operations}))
    return ProviderFederator(catalog, latest, now=lambda: NOW).readiness()


def test_fresh_collection_with_a_catalog_get_operation_is_ready(tmp_path):
    result = projection(tmp_path, {"twelve": collection(
        "twelve", pages=2, verified=["twelve:get:/time_series"])})
    entry = result["providers"]["twelve"]
    assert result["schema_version"] == READINESS_SCHEMA
    assert result["catalog_available"] is True
    assert entry["status"] == "COLLECTED_PARTIAL"
    assert entry["collection_fresh"] is True
    assert entry["ready"] is True
    assert entry["verified_operations"] == 1
    assert entry["advanceable_operations"] == 1
    assert len(entry["receipt_sha256"]) == 64
    assert entry["completed_at_utc"].endswith("Z")
    assert result["summary"]["ready"] == 1
    assert result["summary"]["collection_fresh"] == 1
    assert result["summary"]["providers_total"] == len(PROVIDER_DOMAINS)
    assert result["execution_authorized"] is False
    assert result["production_decision_authorized"] is False


def test_fresh_collection_without_a_verified_operation_cannot_advance(tmp_path):
    result = projection(tmp_path, {"twelve": collection("twelve", pages=2, verified=[])})
    entry = result["providers"]["twelve"]
    assert entry["collection_fresh"] is True
    assert entry["ready"] is False
    assert entry["advanceable_operations"] == 0
    assert result["summary"]["collection_fresh"] == 1
    assert result["summary"]["ready"] == 0


def test_receipt_endpoint_count_must_match_the_catalog_raw_count(tmp_path):
    matching = projection(tmp_path / "matching", {"twelve": collection(
        "twelve", pages=2, verified=["twelve:get:/time_series"], endpoint_count=1)})
    entry = matching["providers"]["twelve"]
    assert entry["receipt_endpoint_count"] == 1
    assert entry["catalog_raw_operations"] == 1
    assert entry["endpoint_count_matches_catalog"] is True
    assert entry["ready"] is True
    assert matching["summary"]["endpoint_counts_matched"] == 1
    assert matching["summary"]["endpoint_count_mismatches"] == 0

    mismatched = projection(tmp_path / "mismatched", {"twelve": collection(
        "twelve", pages=2, verified=["twelve:get:/time_series"], endpoint_count=2)})
    entry = mismatched["providers"]["twelve"]
    assert entry["collection_fresh"] is True
    assert entry["endpoint_count_matches_catalog"] is False
    assert entry["ready"] is False
    assert mismatched["summary"]["endpoint_counts_matched"] == 0
    assert mismatched["summary"]["endpoint_count_mismatches"] == 1


def test_zero_operation_provider_is_compared_as_zero_not_missing(tmp_path):
    result = projection(tmp_path, {"twelve": collection("twelve", endpoint_count=0)},
                        operations=[{"provider": "tickstream", "id": "tickstream:get:/bars",
                                     "method": "GET", "path": "/bars"}])
    entry = result["providers"]["twelve"]
    assert entry["catalog_raw_operations"] == 0
    assert entry["endpoint_count_matches_catalog"] is True
    assert result["catalog"]["raw_operations_by_provider"]["twelve"] == 0


def test_collection_receipt_must_declare_an_endpoint_count(tmp_path):
    result = projection(tmp_path, {"twelve": collection(
        "twelve", pages=2, verified=["twelve:get:/time_series"], endpoint_count=None)})
    assert result["providers"]["twelve"]["status"] == "MALFORMED_PROVIDER_EVIDENCE"
    assert result["providers"]["twelve"]["ready"] is False


def test_verified_operations_cannot_exceed_the_declared_endpoint_count(tmp_path):
    result = projection(tmp_path / "contradictory", {"twelve": collection(
        "twelve", pages=2, endpoint_count=1,
        verified=["twelve:get:/time_series", "twelve:get:/quote"])})
    assert result["providers"]["twelve"]["status"] == "MALFORMED_PROVIDER_EVIDENCE"


def test_malformed_receipt_endpoint_count_is_bounded(tmp_path):
    result = projection(tmp_path, {"twelve": collection(
        "twelve", pages=2, verified=["twelve:get:/time_series"], endpoint_count=True)})
    assert result["providers"]["twelve"]["status"] == "MALFORMED_PROVIDER_EVIDENCE"
    assert result["providers"]["twelve"]["ready"] is False


def test_verified_operations_outside_the_catalog_cannot_make_a_receipt_ready(tmp_path):
    result = projection(tmp_path, {"tickstream": collection(
        "tickstream", pages=3,
        verified=["tickstream:post:/exec/order", "tickstream:get:/retired"])})
    entry = result["providers"]["tickstream"]
    assert entry["collection_fresh"] is True
    assert entry["verified_operations"] == 2
    assert entry["advanceable_operations"] == 0
    assert entry["ready"] is False


def test_blocked_verified_operation_cannot_advance_while_collection_is_fresh(tmp_path):
    result = projection(tmp_path, {"twelve": collection(
        "twelve", pages=2, verified=["twelve:get:/time_series"],
        blocked=[{"operation": "twelve:get:/time_series", "failure_code": "403"}])})
    entry = result["providers"]["twelve"]
    assert entry["collection_fresh"] is True
    assert entry["ready"] is False
    assert entry["advanceable_operations"] == 0
    assert entry["operation_blockers"] == {"twelve:get:/time_series": ["403"]}


def test_stale_blocked_receipt_counts_as_blocked_and_never_ready(tmp_path):
    result = projection(tmp_path, {"fmp": collection(
        "fmp", status="BLOCKED_MISSING_CREDENTIAL", pages=0, minutes=400,
        blocked=[{"operation": "fmp:get:/quote", "failure_code": "MISSING_CREDENTIAL"}])})
    entry = result["providers"]["fmp"]
    assert entry["status"] == "STALE_PROVIDER_EVIDENCE"
    assert entry["receipt_status"] == "BLOCKED_MISSING_CREDENTIAL"
    assert entry["receipt_fresh"] is False
    assert entry["ready"] is False
    assert entry["operation_blocker_count"] == 1
    assert result["summary"]["blocked"] == 1
    assert result["summary"]["stale"] == 1


def test_credential_presence_with_authentication_failure_is_never_ready(tmp_path):
    result = projection(tmp_path, {"intrinio": collection(
        "intrinio", status="BLOCKED_AUTHENTICATION", pages=0, credential=True)})
    entry = result["providers"]["intrinio"]
    assert entry["credential_present"] is True
    assert entry["ready"] is False
    assert result["summary"]["ready"] == 0


def test_owner_standby_is_counted_separately_with_its_repository(tmp_path):
    result = projection(tmp_path, {"bybit": standby()})
    entry = result["providers"]["bybit"]
    assert entry["status"] == "STANDBY_PREFERRED_OWNER"
    assert entry["preferred_repository"] == "reppiks490/Icarus-engine"
    assert entry["collected_pages"] == 0
    assert entry["ready"] is False
    assert result["summary"]["standby"] == 1
    assert result["summary"]["blocked"] == 0


def test_missing_and_malformed_receipts_are_bounded(tmp_path):
    result = projection(tmp_path, {"quiver": "{not json"})
    assert result["providers"]["quiver"]["status"] == "MALFORMED_PROVIDER_EVIDENCE"
    assert result["providers"]["eodhd"]["status"] == "MISSING_PROVIDER_EVIDENCE"
    assert result["summary"]["missing_or_malformed"] == len(PROVIDER_DOMAINS)
    assert result["summary"]["ready"] == 0


def test_absent_catalog_cannot_confirm_readiness(tmp_path):
    latest = tmp_path / "latest"
    latest.mkdir()
    (latest / "twelve.json").write_text(json.dumps(
        collection("twelve", pages=2, verified=["twelve:get:/time_series"])))
    result = ProviderFederator(tmp_path / "missing.json", latest,
                               now=lambda: NOW).readiness()
    assert result["catalog_available"] is False
    assert result["providers"]["twelve"]["collection_fresh"] is True
    assert result["providers"]["twelve"]["ready"] is False
    assert result["summary"]["ready"] == 0


def test_readiness_attaches_recorded_licensing_without_granting_authority(tmp_path):
    result = projection(tmp_path, {"twelve": collection(
        "twelve", pages=2, verified=["twelve:get:/time_series"])})
    assert result["licensing_status"] == "AVAILABLE"
    assert result["licensing_reviewed"] == 0
    stance = result["providers"]["twelve"]["recorded_stance"]
    assert stance["production_data_stance"] == "NOT_AUTHORIZED"
    assert stance["review"] == "OUTSTANDING"
    assert stance["review_evidence"] is None
    assert stance["redistribution_stance"] in {"UNKNOWN", "PROHIBITED"}
    assert result["licensing_missing"] == []
    assert result["licensing_unexpected"] == []
    assert result["execution_authorized"] is False
    assert result["production_decision_authorized"] is False


def test_readiness_without_a_licensing_ledger_stays_access_only(tmp_path):
    latest = tmp_path / "latest"
    latest.mkdir()
    (latest / "twelve.json").write_text(json.dumps(
        collection("twelve", pages=2, verified=["twelve:get:/time_series"])))
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"operations": OPERATIONS}))
    result = ProviderFederator(catalog, latest, now=lambda: NOW).readiness(
        tmp_path / "absent.json")
    assert result["licensing_status"] == "UNAVAILABLE"
    assert result["licensing_missing"] == []
    assert result["licensing_unexpected"] == []
    assert result["providers"]["twelve"]["recorded_stance"] is None
    assert result["providers"]["twelve"]["ready"] is True
    assert result["production_decision_authorized"] is False


def test_receipt_verifying_only_an_ambiguous_variant_is_not_ready(tmp_path):
    latest = tmp_path / "latest"
    latest.mkdir()
    (latest / "twelve.json").write_text(json.dumps(collection(
        "twelve", pages=2, verified=["twelve:get:/time_series"])))
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"operations": [
        {"provider": "twelve", "id": "twelve:get:/time_series", "method": "GET", "path": "/time_series"},
        {"provider": "twelve", "id": "twelve:get:/time_series:alt", "method": "GET", "path": "/time_series"},
    ]}))
    entry = ProviderFederator(catalog, latest, now=lambda: NOW).readiness()["providers"]["twelve"]
    assert entry["collection_fresh"] is True
    assert entry["verified_operations"] == 1
    assert entry["advanceable_operations"] == 0
    assert entry["ready"] is False


def test_real_catalog_path_template_read_is_linkable_and_ready(tmp_path):
    catalog = ROOT / "config" / "provider_endpoint_catalog.json"
    f = ProviderFederator(catalog, ROOT / "automation_intelligence" /
                          "provider_collection_v1" / "latest")
    templates = [operation for operation in f._operations()["quiver"]
                 if operation["id_route_match"] is False]
    # The SDK ids carry a trailing slash instead of the `{symbol}` template.
    # They are path templates, not ambiguous query variants.
    assert len(templates) == 14
    assert all(operation["method"] == "GET" for operation in templates)
    assert all(operation["query_bindings"] == {} for operation in templates)
    newest = next(operation for operation in templates
                  if operation["id"] == "quiver:get:/beta/historical/allpatents/")
    latest = tmp_path / "latest"
    latest.mkdir()
    (latest / "quiver.json").write_text(json.dumps(
        collection("quiver", pages=2, verified=[newest["id"]], endpoint_count=40)))
    entry = ProviderFederator(catalog, latest, now=lambda: NOW).readiness()["providers"]["quiver"]
    assert entry["collection_fresh"] is True
    assert entry["verified_operations"] == 1
    assert entry["advanceable_operations"] == 1
    assert entry["catalog_operations"] == 38
    assert entry["catalog_linkable_operations"] == 38
    assert entry["ready"] is True


def test_real_catalog_census_accounts_for_every_get_and_mutation():
    result = ProviderFederator(
        ROOT / "config" / "provider_endpoint_catalog.json",
        ROOT / "automation_intelligence" / "provider_collection_v1" / "latest",
    ).readiness()
    census = result["catalog"]
    assert census["raw_operations_total"] == 1105
    assert census["operations_total"] == 1103
    assert census["rejected_operations"] == 2
    assert census["rejected_operation_ids"] == [
        "quiver:get:/beta/live/insiders?ticker=",
        "quiver:get:/beta/live/wallstreetbets?count_all=true"]
    assert census["operations_by_method"] == {"GET": 1097, "POST": 6}
    assert census["get_operations"] == 1097
    assert census["linkable_get_operations"] == 1097
    assert census["unlinkable_get_operations"] == 0
    assert census["non_get_operations"] == 6
    assert census["id_route_mismatches"] == 14
    assert len(census["id_route_mismatch_ids"]) == 14
    assert census["unmapped_operations"] == 0
    assert census["provenance_providers"] == ["eodhd", "intrinio", "massive", "tickstream"]
    assert census["provenance_sources"] == {
        "eodhd": "openapi.yaml", "intrinio": "intrinio-openapi.json",
        "massive": "massive-openapi.json"}
    # The source files are not committed, so no declared hash is verifiable.
    assert census["provenance_verified"] == []
    assert census["raw_operations_by_provider"]["twelve"] == 185
    assert census["raw_operations_by_provider"]["quiver"] == 40


def test_readiness_verifies_a_committed_provenance_source(tmp_path):
    source = tmp_path / "source.json"
    source.write_text('{"ok": true}')
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({
        "operations": OPERATIONS,
        "provenance": {"twelve": {"file": "source.json", "sha256": digest}},
    }))
    latest = tmp_path / "latest"
    latest.mkdir()
    result = ProviderFederator(catalog, latest, now=lambda: NOW).readiness()
    assert result["catalog"]["provenance_sources"] == {"twelve": "source.json"}
    assert result["catalog"]["provenance_verified"] == ["twelve"]


def test_provenance_source_directory_can_live_outside_the_catalog(tmp_path):
    source_dir = tmp_path / "sources"
    source_dir.mkdir()
    source = source_dir / "spec.json"
    source.write_text('{"openapi": "3.1.0"}')
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    catalog_dir = tmp_path / "catalog"
    catalog_dir.mkdir()
    catalog = catalog_dir / "catalog.json"
    catalog.write_text(json.dumps({
        "operations": OPERATIONS,
        "provenance": {"twelve": {"file": "spec.json", "sha256": digest}},
    }))
    latest = tmp_path / "latest"
    latest.mkdir()
    result = ProviderFederator(catalog, latest, now=lambda: NOW,
                               provenance_dir=source_dir).readiness()
    assert result["catalog"]["provenance_verified"] == ["twelve"]
    default = ProviderFederator(catalog, latest, now=lambda: NOW).readiness()
    assert default["catalog"]["provenance_verified"] == []

    source.write_text('{"openapi": "stale"}')
    stale = ProviderFederator(catalog, latest, now=lambda: NOW,
                              provenance_dir=source_dir).readiness()
    assert stale["catalog"]["provenance_verified"] == []


def test_oversized_provenance_source_is_not_hashed_or_verified(tmp_path, monkeypatch):
    from icarus_engine.discovery_registry import federation
    source_dir = tmp_path / "sources"
    source_dir.mkdir()
    source = source_dir / "spec.json"
    source.write_text("x" * 17)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    monkeypatch.setattr(federation, "_MAX_PROVENANCE_BYTES", 16)
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({
        "operations": OPERATIONS,
        "provenance": {"twelve": {"file": "spec.json", "sha256": digest}},
    }))
    latest = tmp_path / "latest"
    latest.mkdir()
    result = ProviderFederator(catalog, latest, now=lambda: NOW,
                               provenance_dir=source_dir).readiness()
    assert result["catalog"]["provenance_sources"] == {"twelve": "spec.json"}
    assert result["catalog"]["provenance_verified"] == []


def test_readiness_reports_an_incomplete_licensing_ledger(tmp_path):
    payload = json.loads(licensing.DEFAULT_PATH.read_text())
    payload["providers"].pop("twelve")
    payload["providers"]["ghost"] = dict(next(iter(payload["providers"].values())))
    ledger_path = tmp_path / "ledger.json"
    ledger_path.write_text(json.dumps(payload))
    latest = tmp_path / "latest"
    latest.mkdir()
    (latest / "twelve.json").write_text(json.dumps(
        collection("twelve", pages=2, verified=["twelve:get:/time_series"])))
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"operations": OPERATIONS}))
    result = ProviderFederator(catalog, latest, now=lambda: NOW).readiness(ledger_path)
    assert result["licensing_status"] == "INCOMPLETE"
    assert result["licensing_missing"] == ["twelve"]
    assert result["licensing_unexpected"] == ["ghost"]
    assert result["providers"]["twelve"]["recorded_stance"] is None
    assert result["licensing_reviewed"] == 0


def test_real_committed_receipts_project_consistently():
    result = ProviderFederator(
        ROOT / "config" / "provider_endpoint_catalog.json",
        ROOT / "automation_intelligence" / "provider_collection_v1" / "latest",
    ).readiness()
    providers = result["providers"]
    assert result["catalog_available"] is True
    assert set(providers) == set(PROVIDER_DOMAINS)
    assert all(entry["status"] in STATUSES for entry in providers.values())
    summary = result["summary"]
    assert summary["providers_total"] == len(providers)
    assert summary["ready"] <= summary["collection_fresh"]
    assert summary["ready"] == sum(entry["ready"] for entry in providers.values())
    assert summary["blocked"] == sum(str(entry["receipt_status"] or "").startswith("BLOCKED")
                                     for entry in providers.values())
    assert summary["endpoint_counts_matched"] == 10
    assert summary["endpoint_count_mismatches"] == 0
    assert providers["bybit"]["endpoint_count_matches_catalog"] is None
    assert all(entry["endpoint_count_matches_catalog"] is True
               for provider, entry in providers.items() if provider != "bybit")
    for entry in providers.values():
        assert entry["ready"] is False or entry["advanceable_operations"] >= 1
