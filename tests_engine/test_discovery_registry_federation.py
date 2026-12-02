"""Existing collector receipts only; source access is never initiated here."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

import pytest

from icarus_engine.discovery_registry.contracts import Candidate, QualificationState
from icarus_engine.discovery_registry.federation import ProviderFederator
from icarus_engine.discovery_registry.service import DiscoveryRegistryService


NOW = datetime(2026, 10, 11, 21, 20, tzinfo=timezone.utc)


def candidate(url="https://api.twelvedata.com/time_series", **kwargs):
    return Candidate.minimum(candidate_id=hashlib.sha256(url.encode()).hexdigest(),
                             canonical_name="Twelve Data", endpoint_or_tool_url=url, **kwargs)


def files(tmp_path, *, status="COLLECTED_PARTIAL", pages=1, age=timedelta(minutes=5),
          endpoint_count=2, **entry_extra):
    tmp_path.mkdir(parents=True, exist_ok=True)
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"operations": [
        {"provider": "twelve", "id": "twelve:get:/time_series", "method": "GET", "path": "/time_series"},
        {"provider": "twelve", "id": "twelve:get:/quote", "method": "GET", "path": "/quote"},
        {"provider": "fred", "id": "fred:get:/series", "method": "GET", "path": "/series"},
    ]}))
    latest = tmp_path / "latest"
    latest.mkdir(parents=True, exist_ok=True)
    receipt = {"completed_at_utc": (NOW - age).isoformat(), "providers": {"twelve": {
        "status": status, "collected_pages": pages, "substantive_work_performed": pages != 0,
        "endpoint_count": endpoint_count, **entry_extra}}}
    (latest / "twelve.json").write_text(json.dumps(receipt))
    return catalog, latest


def federator(paths):
    return ProviderFederator(*paths, now=lambda: NOW)


def test_existing_provider_links_without_network_or_downloader_call(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("federation attempted provider network I/O")
    import urllib.request
    import socket
    monkeypatch.setattr(urllib.request, "urlopen", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    paths = files(tmp_path)
    links = federator(paths).links_for([candidate()])
    assert {link.operation_id for link in links} == {"twelve:get:/time_series"}
    raw = (paths[1] / "twelve.json").read_bytes()
    assert all(link.status == "COLLECTED_PARTIAL" for link in links)
    assert all(link.metadata["receipt_sha256"] == hashlib.sha256(raw).hexdigest() for link in links)
    assert all(link.metadata["receipt_path"] == str(paths[1] / "twelve.json") for link in links)
    assert links[0].metadata["operation_path_match"] == "EXACT"
    assert links[0].metadata["operation_verified"] is False


def test_openapi_path_parameter_matches_one_candidate_segment(tmp_path):
    catalog, latest = files(tmp_path, endpoint_count=3,
                             verified_operations=["twelve:get:/aggs/{ticker}"])
    payload = json.loads(catalog.read_text())
    payload["operations"].append({"provider": "twelve", "id": "twelve:get:/aggs/{ticker}",
                                  "method": "GET", "path": "/aggs/{ticker}"})
    catalog.write_text(json.dumps(payload))
    f = federator((catalog, latest))
    links = f.links_for([candidate("https://api.twelvedata.com/aggs/AAPL")])
    assert len(links) == 1
    assert links[0].metadata["operation_path_match"] == "TEMPLATE"
    assert len(f.evidence_events(links)) == 1


def test_openapi_path_parameter_does_not_match_multiple_segments(tmp_path):
    catalog, latest = files(tmp_path, endpoint_count=3,
                             verified_operations=["twelve:get:/aggs/{ticker}"])
    payload = json.loads(catalog.read_text())
    payload["operations"].append({"provider": "twelve", "id": "twelve:get:/aggs/{ticker}",
                                  "method": "GET", "path": "/aggs/{ticker}"})
    catalog.write_text(json.dumps(payload))
    f = federator((catalog, latest))
    assert f.links_for([candidate("https://api.twelvedata.com/aggs/AAPL/extra")]) == ()


def test_provider_aggregate_without_operation_proof_does_not_advance_candidate(tmp_path):
    f = federator(files(tmp_path))
    events = f.evidence_events(f.links_for([candidate()]))
    assert events == ()


def test_positive_operation_specific_receipt_produces_access_event(tmp_path):
    f = federator(files(tmp_path, verified_operations=["twelve:get:/time_series"]))
    events = f.evidence_events(f.links_for([candidate()]))
    assert len(events) == 1
    assert events[0].old_state is QualificationState.DISCOVERED
    assert events[0].new_state is QualificationState.ACCESS_TESTED
    assert events[0].to_dict()["execution_authorized"] is False
    assert events[0].metadata["operation_id"] == "twelve:get:/time_series"


def test_matching_operation_blocker_or_non_substantive_work_never_advances(tmp_path):
    blocked = federator(files(tmp_path / "blocked", verified_operations=["twelve:get:/time_series"],
                              blocked=[{"operation": "twelve:get:/time_series", "failure_code": "403"}]))
    assert blocked.evidence_events(blocked.links_for([candidate()])) == ()
    non_substantive = federator(files(tmp_path / "empty", substantive_work_performed=False,
                                      verified_operations=["twelve:get:/time_series"]))
    assert non_substantive.evidence_events(non_substantive.links_for([candidate()])) == ()


def test_candidate_endpoint_links_only_matching_operation_path(tmp_path):
    f = federator(files(tmp_path, verified_operations=["twelve:get:/quote"]))
    candidate_links = f.links_for([candidate("https://api.twelvedata.com/time_series")])
    assert [link.operation_id for link in candidate_links] == ["twelve:get:/time_series"]
    assert f.evidence_events(candidate_links) == ()
    quote = candidate("https://api.twelvedata.com/quote")
    quote_links = f.links_for([quote])
    assert [link.operation_id for link in quote_links] == ["twelve:get:/quote"]
    assert len(f.evidence_events(quote_links)) == 1


def test_candidate_endpoint_does_not_match_a_distinct_trailing_slash_route(tmp_path):
    f = federator(files(tmp_path, verified_operations=["twelve:get:/time_series"]))

    trailing_slash = candidate("https://api.twelvedata.com/time_series/")

    assert f.links_for([trailing_slash]) == ()
    assert f.evidence_events(f.links_for([trailing_slash])) == ()


def test_unrelated_endpoint_path_has_no_provider_operation_links(tmp_path):
    f = federator(files(tmp_path, verified_operations=["twelve:get:/time_series"]))
    assert f.links_for([candidate("https://api.twelvedata.com/unrelated")]) == ()


@pytest.mark.parametrize("status,pages,extra", [
    ("BLOCKED_MISSING_CREDENTIAL", 0, {}), ("BLOCKED_AUTHENTICATION", 1, {}),
    ("QUOTA_OR_RATE_LIMIT_PAUSED", 1, {}), ("COLLECTED_PARTIAL", 0, {}),
    ("COLLECTED_PARTIAL", True, {}), ("COLLECTED_PARTIAL", -1, {}),
    ("UNRECOGNIZED_SUCCESS", 1, {}),
])
def test_blockers_and_malformed_page_counts_never_become_success(tmp_path, status, pages, extra):
    f = federator(files(tmp_path, status=status, pages=pages, **extra))
    assert f.evidence_events(f.links_for([candidate()])) == ()


@pytest.mark.parametrize("age", [timedelta(hours=7), timedelta(minutes=-1)])
def test_stale_or_future_receipts_cannot_advance(tmp_path, age):
    f = federator(files(tmp_path, age=age))
    links = f.links_for([candidate()])
    assert f.evidence_events(links) == ()
    assert links[0].status in {"STALE_PROVIDER_EVIDENCE", "MALFORMED_PROVIDER_EVIDENCE"}


@pytest.mark.parametrize("raw", ["{bad json", "{}", "null", '{"providers": {"fred": {}}}',
    '{"completed_at_utc":"2026-10-11T21:00:00", "providers": {"twelve": {"status":"COLLECTED_PARTIAL", "collected_pages":1}}}'])
def test_malformed_or_wrong_provider_receipt_is_only_a_blocker(tmp_path, raw):
    paths = files(tmp_path)
    (paths[1] / "twelve.json").write_text(raw)
    f = federator(paths)
    assert f.evidence_events(f.links_for([candidate()])) == ()


def test_receipt_mutation_between_link_and_event_is_detected(tmp_path):
    paths = files(tmp_path)
    f = federator(paths)
    links = f.links_for([candidate()])
    (paths[1] / "twelve.json").write_text("{}")
    assert f.evidence_events(links) == ()


def test_blocker_added_after_link_creation_prevents_qualification(tmp_path):
    paths = files(tmp_path, verified_operations=["twelve:get:/time_series"])
    f = federator(paths)
    links = f.links_for([candidate()])
    receipt_path = paths[1] / "twelve.json"
    receipt = json.loads(receipt_path.read_text())
    receipt["providers"]["twelve"]["blocked"] = [
        {"operation": "twelve:get:/time_series", "failure_code": "403"}
    ]
    receipt_path.write_text(json.dumps(receipt))
    assert f.evidence_events(links) == ()


def test_exact_domain_and_provider_name_only_not_fuzzy_or_host_suffix(tmp_path):
    f = federator(files(tmp_path))
    bad = Candidate.minimum(candidate_id="a" * 64, canonical_name="Twelve Data scraper",
                            endpoint_or_tool_url="https://twelvedata.com.evil.example/news")
    assert f.links_for([bad]) == ()
    # Matching a provider's name can establish a link, not access on another transport.
    wrapper = candidate("https://apify.com/acme/twelve")
    links = f.links_for([wrapper])
    assert links == ()


def test_missing_or_contradictory_endpoint_count_never_promotes_access(tmp_path):
    f = federator(files(tmp_path / "missing", endpoint_count=None,
                        verified_operations=["twelve:get:/time_series"]))
    assert f.readiness()["providers"]["twelve"]["status"] == "MALFORMED_PROVIDER_EVIDENCE"
    assert f.evidence_events(f.links_for([candidate()])) == ()

    f = federator(files(tmp_path / "contradictory", endpoint_count=1,
                        verified_operations=["twelve:get:/time_series", "twelve:get:/quote"]))
    assert f.readiness()["providers"]["twelve"]["status"] == "MALFORMED_PROVIDER_EVIDENCE"
    assert f.evidence_events(f.links_for([candidate()])) == ()


def test_service_federation_does_not_promote_a_count_mismatch(tmp_path):
    catalog, latest = files(tmp_path, age=timedelta(0), endpoint_count=999,
                             verified_operations=["twelve:get:/time_series"])
    receipt = json.loads((latest / "twelve.json").read_text())
    receipt["completed_at_utc"] = datetime.now(timezone.utc).isoformat()
    (latest / "twelve.json").write_text(json.dumps(receipt))
    service = DiscoveryRegistryService(tmp_path)
    service.store.upsert_candidates([candidate()])
    result = service.federate_existing_providers(catalog, latest)
    assert result["provider_links"] == 1
    assert result["events_recorded"] == 0
    assert result["readiness"]["providers"]["twelve"]["endpoint_count_matches_catalog"] is False
    assert result["readiness"]["providers"]["twelve"]["ready"] is False
    assert service.store.candidate(candidate().candidate_id).qualification_state is QualificationState.DISCOVERED
    assert service.snapshot()["qualification_events"] == 0
    service.close()


def test_service_federation_does_not_promote_a_missing_count(tmp_path):
    catalog, latest = files(tmp_path, age=timedelta(0), endpoint_count=None,
                             verified_operations=["twelve:get:/time_series"])
    receipt = json.loads((latest / "twelve.json").read_text())
    receipt["completed_at_utc"] = datetime.now(timezone.utc).isoformat()
    (latest / "twelve.json").write_text(json.dumps(receipt))
    service = DiscoveryRegistryService(tmp_path)
    service.store.upsert_candidates([candidate()])
    result = service.federate_existing_providers(catalog, latest)
    assert result["provider_links"] == 1
    assert result["events_recorded"] == 0
    assert result["readiness"]["providers"]["twelve"]["status"] == "MALFORMED_PROVIDER_EVIDENCE"
    assert service.store.candidate(candidate().candidate_id).qualification_state is QualificationState.DISCOVERED
    service.close()


def test_service_federation_is_idempotent_and_preserves_qualification(tmp_path):
    catalog, latest = files(tmp_path, age=timedelta(0),
                             verified_operations=["twelve:get:/time_series"])
    # Use actual now for the service's clock and a fresh receipt.
    receipt = json.loads((latest / "twelve.json").read_text())
    receipt["completed_at_utc"] = datetime.now(timezone.utc).isoformat()
    (latest / "twelve.json").write_text(json.dumps(receipt))
    service = DiscoveryRegistryService(tmp_path)
    service.store.upsert_candidates([candidate()])
    first = service.federate_existing_providers(catalog, latest)
    second = service.federate_existing_providers(catalog, latest)
    assert first["events_recorded"] == 1 and second["events_recorded"] == 0
    assert service.store.candidate(candidate().candidate_id).qualification_state is QualificationState.ACCESS_TESTED
    assert service.snapshot()["qualification_events"] == 1
    assert service.snapshot()["provider_links"] == 1
    assert first["execution_authorized"] is False
    assert first["readiness"]["providers"]["twelve"]["ready"] is True
    assert first["readiness"]["providers"]["twelve"]["recorded_stance"]["production_data_stance"] == "NOT_AUTHORIZED"
    assert first["readiness"]["execution_authorized"] is False
    service.close()


@pytest.mark.parametrize("url", ["http://api.twelvedata.com/unrelated", "https://api.twelvedata.com:8443/unrelated",
                               "https://www.api.twelvedata.com/unrelated"])
def test_provider_hostname_does_not_prove_another_transport(tmp_path, url):
    f = federator(files(tmp_path))
    links = f.links_for([candidate(url)])
    assert links == ()
    assert f.evidence_events(links) == ()


def test_operation_denials_remain_separate_from_provider_aggregate(tmp_path):
    f = federator(files(tmp_path, blocked=[{"operation": "twelve:get:/time_series", "failure_code": "403",
                                         "message": "SECRET_SENTINEL"}]))
    links = {link.operation_id: link for link in f.links_for([candidate()])}
    assert links["twelve:get:/time_series"].metadata["operation_blockers"] == ["403"]
    assert "SECRET_SENTINEL" not in str([link.to_dict() for link in links.values()])
    assert f.evidence_events(tuple(links.values())) == ()


def bybit_files(tmp_path, *, verified_category="spot", endpoint_count=4):
    catalog, latest = files(tmp_path)
    catalog.write_text(json.dumps({"operations": [
        {"provider": "bybit", "id": f"bybit:get:/v5/market/kline:{category}",
         "method": "GET", "path": "/v5/market/kline", "parameters": [
             {"location": "query", "name": "category", "required": True, "example": category},
             {"location": "query", "name": "symbol", "required": True, "example": None},
         ]}
        for category in ("spot", "linear", "inverse", "option")
    ]}))
    (latest / "bybit.json").write_text(json.dumps({
        "completed_at_utc": NOW.isoformat(), "providers": {"bybit": {
            "status": "COLLECTED_PARTIAL", "collected_pages": 1,
            "substantive_work_performed": True, "endpoint_count": endpoint_count,
            "verified_operations": [f"bybit:get:/v5/market/kline:{verified_category}"],
        }}}))
    return catalog, latest


@pytest.mark.parametrize("query", [
    "category=option&symbol=BTC-OPTION", "symbol=BTCUSDT", "category=&symbol=BTCUSDT",
    "category=spot&category=option", "category=spot&category=spot",
])
def test_spot_access_cannot_qualify_another_or_ambiguous_query_variant(tmp_path, query):
    f = federator(bybit_files(tmp_path))
    links = f.links_for([candidate("https://api.bybit.com/v5/market/kline?" + query)])
    assert links  # Preserve ancestry even when operation access cannot be established.
    assert f.evidence_events(links) == ()


@pytest.mark.parametrize("category", ["spot", "option"])
def test_matching_query_variant_qualifies_only_its_verified_operation(tmp_path, category):
    f = federator(bybit_files(tmp_path, verified_category=category))
    links = f.links_for([candidate(
        f"https://api.bybit.com/v5/market/kline?symbol=BTCUSDT&category={category}")])
    events = f.evidence_events(links)
    assert len(events) == 1
    assert events[0].metadata["operation_id"] == f"bybit:get:/v5/market/kline:{category}"
    assert events[0].metadata["operation_query_bindings"] == {"category": category}
    assert events[0].to_dict()["execution_authorized"] is False
    assert events[0].to_dict()["production_decision_authorized"] is False


@pytest.mark.parametrize("host", ["twelvedata.com", "www.twelvedata.com"])
def test_marketing_host_keeps_ancestry_without_api_access_evidence(tmp_path, host):
    f = federator(files(tmp_path, verified_operations=["twelve:get:/time_series"]))
    links = f.links_for([candidate(f"https://{host}/time_series")])
    assert len(links) == 1
    assert links[0].metadata["transport_access_evidence"] is False
    assert f.evidence_events(links) == ()


def test_bybit_marketing_host_does_not_borrow_api_origin_evidence(tmp_path):
    f = federator(bybit_files(tmp_path))
    links = f.links_for([candidate("https://bybit.com/v5/market/kline?category=spot")])
    assert links
    assert f.evidence_events(links) == ()


def test_persisted_legacy_links_cannot_bypass_current_provenance_checks(tmp_path):
    from dataclasses import replace

    f = federator(files(tmp_path, verified_operations=["twelve:get:/time_series"]))
    current = f.links_for([candidate()])[0]
    legacy = replace(current, metadata=dict(current.metadata) | {"federation_revision": "registry-federation-v3"})
    assert f.evidence_events([legacy]) == ()


def test_indistinguishable_variant_descriptors_cannot_prove_access(tmp_path):
    catalog, latest = bybit_files(tmp_path, verified_category="option")
    payload = json.loads(catalog.read_text())
    # The linear descriptor no longer distinguishes itself from the option one.
    payload["operations"][1]["parameters"][0]["example"] = "option"
    catalog.write_text(json.dumps(payload))
    f = federator((catalog, latest))
    links = f.links_for([candidate("https://api.bybit.com/v5/market/kline?category=option")])
    assert links
    assert f.evidence_events(links) == ()


def test_singleton_id_qualified_variant_still_requires_its_query_binding(tmp_path):
    catalog, latest = bybit_files(tmp_path, endpoint_count=1)
    payload = json.loads(catalog.read_text())
    payload["operations"] = payload["operations"][:1]
    catalog.write_text(json.dumps(payload))
    f = federator((catalog, latest))
    for query, expected_count in (("category=option", 0), ("category=spot", 1), ("", 0)):
        assert len(f.evidence_events(f.links_for([candidate(
            "https://api.bybit.com/v5/market/kline?" + query)]))) == expected_count


@pytest.mark.parametrize("example", [None, ""])
def test_missing_variant_value_in_catalog_cannot_qualify_empty_query(tmp_path, example):
    catalog, latest = bybit_files(tmp_path)
    payload = json.loads(catalog.read_text())
    payload["operations"][0]["parameters"][0]["example"] = example
    catalog.write_text(json.dumps(payload))
    f = federator((catalog, latest))
    links = f.links_for([candidate("https://api.bybit.com/v5/market/kline?category=")])
    assert links
    assert f.evidence_events(links) == ()


@pytest.mark.parametrize("suffix", [":443", ":8443", "", ".evil.example"])
def test_api_origin_binding_preserves_effective_https_origin(tmp_path, suffix):
    f = federator(files(tmp_path, verified_operations=["twelve:get:/time_series"]))
    links = f.links_for([candidate(f"https://api.twelvedata.com{suffix}/time_series")])
    events = f.evidence_events(links)
    assert len(events) == (1 if suffix in {"", ":443"} else 0)
    if events:
        assert events[0].metadata["api_origin"] == "https://api.twelvedata.com"


def standby_receipt(**overrides):
    """Exact shape written by tools/provider_exhaustive_collection.py:main."""
    record = {
        "schema_version": "icarus-provider-owner-standby-v1",
        "run_id": "providers-46630530939-1-twelve",
        "provider": "twelve",
        "credential_present": True,
        "preferred_repository": "reppiks490/Icarus-engine",
        "status": "STANDBY_PREFERRED_OWNER",
        "execution_authorized": False,
        "chatgpt_tokens_used": 0,
        "paid_model_calls": 0,
        "databento_excluded": True,
    }
    record.update(overrides)
    return record


def standby_files(tmp_path, **overrides):
    catalog, latest = files(tmp_path)
    (latest / "twelve.json").write_text(json.dumps(standby_receipt(**overrides)))
    return catalog, latest


def test_owner_standby_receipt_is_readiness_state_not_malformed(tmp_path):
    catalog, latest = standby_files(tmp_path)
    f = federator((catalog, latest))
    links = f.links_for([candidate()])
    raw = (latest / "twelve.json").read_bytes()
    assert links
    assert all(link.status == "STANDBY_PREFERRED_OWNER" for link in links)
    assert all(link.metadata["receipt_status"] == "STANDBY_PREFERRED_OWNER" for link in links)
    assert all(link.metadata["receipt_sha256"] == hashlib.sha256(raw).hexdigest() for link in links)
    assert all(link.metadata["preferred_repository"] == "reppiks490/Icarus-engine" for link in links)
    assert all(link.metadata["credential_present"] is True for link in links)
    assert all(link.metadata["completed_at_utc"] is None for link in links)
    # Ownership deferral never proves an operation reached the provider.
    assert f.evidence_events(links) == ()


@pytest.mark.parametrize("overrides", [
    {"provider": "fred"},
    {"schema_version": "icarus-provider-owner-standby-v2"},
    {"status": "COLLECTED_PARTIAL"},
    {"preferred_repository": "evil/example"},
    {"preferred_repository": "reppiks490/Icarus "},
    {"execution_authorized": True},
    {"chatgpt_tokens_used": 1},
    {"paid_model_calls": True},
    {"databento_excluded": False},
    {"credential_present": "yes"},
    {"run_id": "../escape"},
    {"unexpected": "field"},
])
def test_invalid_owner_standby_receipt_stays_malformed_and_never_qualifies(tmp_path, overrides):
    catalog, latest = standby_files(tmp_path, **overrides)
    f = federator((catalog, latest))
    links = f.links_for([candidate()])
    assert all(link.status == "MALFORMED_PROVIDER_EVIDENCE" for link in links)
    assert f.evidence_events(links) == ()


def test_owner_standby_must_match_the_provider_ownership_map(tmp_path):
    catalog, latest = standby_files(tmp_path, preferred_repository="reppiks490/Icarus")
    f = federator((catalog, latest))
    # twelve is an Engine-owned provider; an Icarus deferral would invert ownership.
    assert f._receipt("twelve")["status"] == "MALFORMED_PROVIDER_EVIDENCE"
    (latest / "intrinio.json").write_text(json.dumps(standby_receipt(
        provider="intrinio", run_id="providers-1-intrinio",
        preferred_repository="reppiks490/Icarus-engine")))
    assert f._receipt("intrinio")["status"] == "MALFORMED_PROVIDER_EVIDENCE"
    (latest / "intrinio.json").write_text(json.dumps(standby_receipt(
        provider="intrinio", run_id="providers-2-intrinio",
        preferred_repository="reppiks490/Icarus")))
    assert f._receipt("intrinio")["status"] == "STANDBY_PREFERRED_OWNER"


def test_owner_standby_rejects_providers_outside_the_shared_catalog(tmp_path):
    catalog, latest = standby_files(tmp_path)
    (latest / "databento.json").write_text(json.dumps(standby_receipt(
        provider="databento", run_id="providers-1-databento",
        preferred_repository="reppiks490/Icarus-engine")))
    f = federator((catalog, latest))
    assert f._receipt("databento")["status"] == "MALFORMED_PROVIDER_EVIDENCE"


def test_stale_receipt_keeps_the_underlying_blocker_status(tmp_path):
    f = federator(files(tmp_path, status="BLOCKED_MISSING_CREDENTIAL", pages=0, age=timedelta(hours=7)))
    links = f.links_for([candidate()])
    assert links
    assert all(link.status == "STALE_PROVIDER_EVIDENCE" for link in links)
    assert all(link.metadata["receipt_status"] == "BLOCKED_MISSING_CREDENTIAL" for link in links)
    assert all(link.metadata["receipt_fresh"] is False for link in links)
    assert f.evidence_events(links) == ()


def test_fresh_authentication_blocker_is_reported_with_freshness(tmp_path):
    f = federator(files(tmp_path, status="BLOCKED_AUTHENTICATION", pages=0))
    links = f.links_for([candidate()])
    assert links
    assert all(link.status == "BLOCKED_AUTHENTICATION" for link in links)
    assert all(link.metadata["receipt_fresh"] is True for link in links)
    assert f.evidence_events(links) == ()


ROOT = Path(__file__).parents[1]


def test_retrieval_candidates_never_link_mutation_operations(tmp_path):
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"operations": [
        {"provider": "twelve", "id": "twelve:post:/batch", "method": "POST", "path": "/batch"},
        {"provider": "intrinio", "id": "intrinio:post:/securities/screen", "method": "POST", "path": "/securities/screen"},
        {"provider": "intrinio", "id": "intrinio:get:/securities/{identifier}", "method": "GET", "path": "/securities/{identifier}"},
        {"provider": "tickstream", "id": "tickstream:post:/exec/order", "method": "POST", "path": "/exec/order"},
    ]}))
    f = ProviderFederator(catalog, tmp_path / "latest", now=lambda: NOW)
    for url in ("https://api.twelvedata.com/batch",
                "https://api-v2.intrinio.com/securities/screen",
                "https://api.tick-stream.xyz/exec/order"):
        assert f.links_for([candidate(url)]) == (), url
    links = f.links_for([candidate("https://api-v2.intrinio.com/securities/AAPL")])
    assert [(link.operation_id, link.metadata["operation_path_match"]) for link in links] == [
        ("intrinio:get:/securities/{identifier}", "TEMPLATE")]


def test_exact_literal_route_dominates_a_matching_template(tmp_path):
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"operations": [
        {"provider": "intrinio", "id": "intrinio:get:/securities/{identifier}", "method": "GET", "path": "/securities/{identifier}"},
        {"provider": "intrinio", "id": "intrinio:get:/securities/screen", "method": "GET", "path": "/securities/screen"},
    ]}))
    f = ProviderFederator(catalog, tmp_path / "latest", now=lambda: NOW)
    links = f.links_for([candidate("https://api-v2.intrinio.com/securities/screen")])
    assert [(link.operation_id, link.metadata["operation_path_match"]) for link in links] == [
        ("intrinio:get:/securities/screen", "EXACT")]


def test_real_catalog_never_links_a_mutation_operation():
    from icarus_engine.discovery_registry import federation as module
    catalog = json.loads((ROOT / "config" / "provider_endpoint_catalog.json").read_text())
    mutations = []
    for operation in catalog["operations"]:
        if operation["method"] != "GET":
            provider = operation.get("provider") or operation["id"].split(":", 1)[0]
            mutations.append((operation["id"], provider, operation["path"]))
    assert len(mutations) == 6
    f = ProviderFederator(ROOT / "config" / "provider_endpoint_catalog.json",
                          ROOT / "automation_intelligence" / "provider_collection_v1" / "latest")
    for operation_id, provider, path in mutations:
        assert f.links_for([candidate(module._PROVIDER_API_ORIGINS[provider] + path)]) == (), operation_id


def test_forged_persisted_link_to_a_mutation_operation_cannot_qualify(tmp_path):
    from dataclasses import replace
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"operations": [
        {"provider": "tickstream", "id": "tickstream:get:/bars", "method": "GET", "path": "/bars"},
        {"provider": "tickstream", "id": "tickstream:post:/exec/order", "method": "POST", "path": "/exec/order"},
    ]}))
    latest = tmp_path / "latest"
    latest.mkdir()
    receipt = {"completed_at_utc": (NOW - timedelta(minutes=5)).isoformat(), "providers": {
        "tickstream": {"status": "COLLECTED_PARTIAL", "collected_pages": 2,
                       "substantive_work_performed": True, "endpoint_count": 2,
                       "verified_operations": ["tickstream:get:/bars",
                                               "tickstream:post:/exec/order"]}}}
    (latest / "tickstream.json").write_text(json.dumps(receipt))
    f = ProviderFederator(catalog, latest, now=lambda: NOW)
    links = f.links_for([candidate("https://api.tick-stream.xyz/bars")])
    assert len(links) == 1
    # The genuine retrieval link still qualifies.
    assert [event.new_state for event in f.evidence_events(links)] == [QualificationState.ACCESS_TESTED]
    metadata = dict(links[0].metadata)
    metadata.update(operation_path="/exec/order", operation_method="POST",
                    operation_path_match="EXACT", operation_verified=True)
    forged = replace(links[0], operation_id="tickstream:post:/exec/order", metadata=metadata)
    assert f.evidence_events([forged]) == ()
    stale_path = replace(links[0], metadata={**links[0].metadata, "operation_path": "/retired"})
    assert f.evidence_events([stale_path]) == ()
    missing_bindings = dict(links[0].metadata)
    missing_bindings.pop("operation_query_bindings")
    assert f.evidence_events([replace(links[0], metadata=missing_bindings)]) == ()


def test_forged_query_match_on_a_persisted_link_cannot_qualify(tmp_path):
    from dataclasses import replace
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"operations": [
        {"provider": "bybit", "id": f"bybit:get:/v5/market/kline:{category}", "method": "GET",
         "path": "/v5/market/kline",
         "parameters": [{"name": "category", "location": "query", "required": True,
                         "example": category}]}
        for category in ("spot", "linear")]}))
    latest = tmp_path / "latest"
    latest.mkdir()
    receipt = {"completed_at_utc": (NOW - timedelta(minutes=5)).isoformat(), "providers": {
        "bybit": {"status": "COLLECTED_PARTIAL", "collected_pages": 2,
                  "substantive_work_performed": True, "credential_present": False,
                  "endpoint_count": 2,
                  "verified_operations": ["bybit:get:/v5/market/kline:spot"]}}}
    (latest / "bybit.json").write_text(json.dumps(receipt))
    f = ProviderFederator(catalog, latest, now=lambda: NOW)
    genuine = f.links_for([candidate("https://api.bybit.com/v5/market/kline?category=spot")])
    assert [event.new_state for event in f.evidence_events(genuine)] == [QualificationState.ACCESS_TESTED]
    plain = f.links_for([candidate("https://api.bybit.com/v5/market/kline")])
    assert plain and all(link.metadata["operation_query_match"] is False for link in plain)
    spot = next(link for link in plain if link.operation_id.endswith(":spot"))
    doctored = replace(spot, metadata={**spot.metadata, "operation_query_match": True})
    assert f.evidence_events([doctored]) == ()
    # An empty stored binding set cannot erase the catalog's required discriminator.
    erased = replace(spot, metadata={**spot.metadata, "operation_query_bindings": {},
                                     "operation_query_match": True})
    assert f.evidence_events([erased]) == ()
    # A stored variant value cannot move the verified spot operation to linear.
    linear = f.links_for([candidate("https://api.bybit.com/v5/market/kline?category=linear")])
    spot_on_linear = next(link for link in linear if link.operation_id.endswith(":spot"))
    moved = replace(spot_on_linear, metadata={**spot_on_linear.metadata,
        "operation_query_bindings": {"category": "linear"}, "operation_query_match": True})
    assert f.evidence_events([moved]) == ()


def test_persisted_link_cannot_repoint_candidate_location(tmp_path):
    from dataclasses import replace

    f = federator(bybit_files(tmp_path, verified_category="spot"))
    links = f.links_for([candidate("https://api.bybit.com/v5/market/kline?category=spot")])
    spot = next(link for link in links if link.operation_id.endswith(":spot"))
    assert len(f.evidence_events([spot])) == 1

    def repointed(url):
        return replace(spot, metadata={**spot.metadata, "candidate_identity_url": url})

    assert f.evidence_events([repointed(
        "https://api.bybit.com/not/a/kline/route?category=spot")]) == ()
    assert f.evidence_events([repointed(
        "https://evil.example/v5/market/kline?category=spot")]) == ()
    assert f.evidence_events([repointed(
        "https://api.bybit.com/v5/market/kline/BTC?category=spot")]) == ()
    assert f.evidence_events([replace(spot, metadata={
        **spot.metadata, "operation_path_match": "TEMPLATE"})]) == ()


def test_federation_origins_match_the_collector_configuration():
    from urllib.parse import urlsplit
    from icarus_engine.discovery_registry import federation as module
    from tools.provider_exhaustive_collection import PROVIDERS
    assert set(module._PROVIDER_API_ORIGINS) == set(PROVIDERS) == set(module.PROVIDER_DOMAINS)
    assert set(module._NAMES.values()) == set(PROVIDERS)
    assert set(module._PREFERRED_OWNER_BY_PROVIDER) <= set(PROVIDERS)
    for provider, spec in PROVIDERS.items():
        base = urlsplit(spec["base"])
        assert module._PROVIDER_API_ORIGINS[provider] == f"{base.scheme}://{base.netloc}", provider
        assert base.hostname in module.PROVIDER_DOMAINS[provider], provider


def test_real_catalog_path_template_links_with_empty_bindings_and_advances(tmp_path):
    from icarus_engine.discovery_registry import federation as module
    catalog = ROOT / "config" / "provider_endpoint_catalog.json"
    latest = tmp_path / "latest"
    latest.mkdir()
    (latest / "quiver.json").write_text(json.dumps({
        "completed_at_utc": (NOW - timedelta(minutes=5)).isoformat(),
        "providers": {"quiver": {
            "status": "COLLECTED_PARTIAL", "collected_pages": 2,
            "substantive_work_performed": True, "credential_present": False,
            "endpoint_count": 40,
            "verified_operations": ["quiver:get:/beta/historical/allpatents/"]}}}))
    f = ProviderFederator(catalog, latest, now=lambda: NOW)
    url = module._PROVIDER_API_ORIGINS["quiver"] + "/beta/historical/allpatents/AAPL"
    links = f.links_for([candidate(url)])
    assert [(link.operation_id, link.metadata["operation_path_match"]) for link in links] == [
        ("quiver:get:/beta/historical/allpatents/", "TEMPLATE")]
    assert links[0].metadata["operation_query_bindings"] == {}
    assert links[0].metadata["operation_query_match"] is True
    events = f.evidence_events(links)
    assert [event.metadata["operation_id"] for event in events] == [
        "quiver:get:/beta/historical/allpatents/"]


def test_duplicate_operation_ids_make_the_catalog_unavailable(tmp_path):
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"operations": [
        {"id": "twelve:get:/time_series", "method": "GET", "path": "/time_series"},
        {"id": "twelve:get:/time_series", "method": "GET", "path": "/time_series"},
    ]}))
    latest = tmp_path / "latest"
    latest.mkdir()
    result = ProviderFederator(catalog, latest, now=lambda: NOW).readiness()
    assert result["catalog_available"] is False
    assert result["catalog"]["operations_total"] == 0
    assert result["summary"]["ready"] == 0
    with pytest.raises(ValueError):
        ProviderFederator(catalog, latest, now=lambda: NOW).links_for([])


def test_operation_provider_identity_mismatch_makes_the_catalog_unavailable(tmp_path):
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"operations": [
        {"provider": "twelve", "id": "fred:get:/series", "method": "GET", "path": "/series"},
    ]}))
    latest = tmp_path / "latest"
    latest.mkdir()
    result = ProviderFederator(catalog, latest, now=lambda: NOW).readiness()
    assert result["catalog_available"] is False
    assert result["catalog"]["operations_total"] == 0


def test_malformed_operation_id_is_quarantined_not_ready(tmp_path):
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"operations": [
        {"id": "twelve:get", "method": "GET", "path": "/time_series"},
    ]}))
    latest = tmp_path / "latest"
    latest.mkdir()
    result = ProviderFederator(catalog, latest, now=lambda: NOW).readiness()
    assert result["catalog_available"] is True
    assert result["catalog"]["operations_total"] == 0
    assert result["catalog"]["rejected_operations"] == 1
    assert ProviderFederator(catalog, latest, now=lambda: NOW).links_for([]) == ()
    (latest / "twelve.json").write_text(json.dumps({
        "completed_at_utc": (NOW - timedelta(minutes=5)).isoformat(),
        "providers": {"twelve": {
            "status": "COLLECTED_PARTIAL", "collected_pages": 2,
            "substantive_work_performed": True, "endpoint_count": 1,
            "verified_operations": ["twelve:get"]}}}))
    entry = ProviderFederator(catalog, latest, now=lambda: NOW).readiness()["providers"]["twelve"]
    assert entry["collection_fresh"] is True
    assert entry["advanceable_operations"] == 0
    assert entry["ready"] is False


def test_wrong_route_id_is_quarantined_not_ready(tmp_path):
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"operations": [
        {"id": "twelve:get:/wrong", "method": "GET", "path": "/time_series"},
    ]}))
    latest = tmp_path / "latest"
    latest.mkdir()
    result = ProviderFederator(catalog, latest, now=lambda: NOW).readiness()
    assert result["catalog_available"] is True
    assert result["catalog"]["operations_total"] == 0
    assert result["catalog"]["rejected_operations"] == 1


@pytest.mark.parametrize("path", [
    "/time_series?x=1", "/../time_series", "//time_series", "/time series",
])
def test_malformed_operation_paths_are_quarantined(tmp_path, path):
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"operations": [
        {"id": f"twelve:get:{path}", "method": "GET", "path": path},
    ]}))
    latest = tmp_path / "latest"
    latest.mkdir()
    result = ProviderFederator(catalog, latest, now=lambda: NOW).readiness()
    assert result["catalog_available"] is True
    assert result["catalog"]["operations_total"] == 0
    assert result["catalog"]["rejected_operations"] == 1


def test_malformed_parameters_are_quarantined(tmp_path):
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"operations": [
        {"id": "twelve:get:/time_series", "method": "GET", "path": "/time_series",
         "parameters": "not-a-list"},
    ]}))
    latest = tmp_path / "latest"
    latest.mkdir()
    result = ProviderFederator(catalog, latest, now=lambda: NOW).readiness()
    assert result["catalog_available"] is True
    assert result["catalog"]["operations_total"] == 0
    assert result["catalog"]["rejected_operations"] == 1


def test_unmapped_provider_operations_are_censused_not_silently_covered(tmp_path):
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"operations": [
        {"id": "twelve:get:/time_series", "method": "GET", "path": "/time_series"},
        {"id": "ghost:get:/series", "method": "GET", "path": "/series"},
    ]}))
    latest = tmp_path / "latest"
    latest.mkdir()
    result = ProviderFederator(catalog, latest, now=lambda: NOW).readiness()
    assert result["catalog_available"] is True
    assert result["catalog"]["raw_operations_total"] == 2
    assert result["catalog"]["operations_total"] == 1
    assert result["catalog"]["unmapped_operations"] == 1
    assert result["catalog"]["unmapped_providers"] == ["ghost"]


def test_evidence_events_with_no_links_never_reads_the_catalog(tmp_path):
    f = ProviderFederator(tmp_path / "missing.json", tmp_path, now=lambda: NOW)
    assert f.evidence_events(()) == ()


def test_link_bindings_are_rederived_from_its_recorded_candidate_url(tmp_path):
    from dataclasses import replace
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"operations": [
        {"provider": "bybit", "id": f"bybit:get:/v5/market/kline:{category}", "method": "GET",
         "path": "/v5/market/kline",
         "parameters": [{"name": "category", "location": "query", "required": True,
                         "example": category}]}
        for category in ("spot", "linear")]}))
    latest = tmp_path / "latest"
    latest.mkdir()
    receipt = {"completed_at_utc": (NOW - timedelta(minutes=5)).isoformat(), "providers": {
        "bybit": {"status": "COLLECTED_PARTIAL", "collected_pages": 2,
                  "substantive_work_performed": True, "credential_present": False,
                  "endpoint_count": 2,
                  "verified_operations": ["bybit:get:/v5/market/kline:spot"]}}}
    (latest / "bybit.json").write_text(json.dumps(receipt))
    f = ProviderFederator(catalog, latest, now=lambda: NOW)
    plain = f.links_for([candidate("https://api.bybit.com/v5/market/kline")])
    spot = next(link for link in plain if link.operation_id.endswith(":spot"))
    doctored = replace(spot, metadata={**spot.metadata, "operation_query_match": True,
                                       "operation_query_values": {"category": ["spot"]}})
    assert f.evidence_events([doctored]) == ()
    assert "category=spot" not in doctored.metadata["candidate_identity_url"]


def test_every_admitted_get_links_and_can_advance_under_fresh_receipts(tmp_path):
    import re
    from urllib.parse import urlencode

    from icarus_engine.discovery_registry import federation as module
    catalog_path = ROOT / "config" / "provider_endpoint_catalog.json"
    latest = tmp_path / "latest"
    latest.mkdir()
    f = ProviderFederator(catalog_path, latest, now=lambda: NOW)
    operations = f._operations()
    raw_counts = f._catalog_meta["raw_operations_by_provider"]
    candidate_urls = set()
    for provider, entries in operations.items():
        for operation in entries:
            if operation["method"] != "GET":
                continue
            path = re.sub(r"\{[^/{}]+\}", "X", operation["path"])
            query = urlencode(operation["query_bindings"] or {})
            candidate_urls.add(module._PROVIDER_API_ORIGINS[provider] + path
                               + ("?" + query if query else ""))
    candidates = {url: candidate(url) for url in sorted(candidate_urls)}
    oldest = (NOW - timedelta(minutes=5)).isoformat()
    for provider, entries in operations.items():
        verified = [operation["id"] for operation in entries
                    if operation["method"] == "GET"]
        (latest / f"{provider}.json").write_text(json.dumps({
            "completed_at_utc": oldest,
            "providers": {provider: {
                "status": "COLLECTED_PARTIAL", "collected_pages": 2,
                "substantive_work_performed": True, "credential_present": False,
                "endpoint_count": raw_counts[provider],
                "verified_operations": verified}}}))
    f = ProviderFederator(catalog_path, latest, now=lambda: NOW)
    links = f.links_for(candidates.values())
    linked_ids = {link.operation_id for link in links}
    admitted_get_ids = {operation["id"] for entries in operations.values()
                        for operation in entries if operation["method"] == "GET"}
    assert linked_ids == admitted_get_ids
    events = f.evidence_events(links)
    assert {event.candidate_id for event in events} == {c.candidate_id for c in candidates.values()}
    readiness = f.readiness()
    assert readiness["summary"]["ready"] == len(operations) == 11
    assert all(entry["ready"] for entry in readiness["providers"].values())
    # Pinned behavior counts for the committed catalog: unique candidates and
    # the links they produce when sibling query variants share one path.
    assert len(candidates) == 1066
    assert len(links) == 1265
    assert len(events) == len(candidates)


def test_real_catalog_round_trip_through_service_and_store(tmp_path):
    from icarus_engine.discovery_registry import federation as module
    catalog_path = ROOT / "config" / "provider_endpoint_catalog.json"
    operations = json.loads(catalog_path.read_text())["operations"]
    retrieval = [operation for operation in operations
                 if (operation.get("provider") or operation["id"].split(":", 1)[0]) == "twelve"
                 and operation["method"] == "GET" and "{" not in operation["path"]]
    urls = sorted({module._PROVIDER_API_ORIGINS["twelve"] + operation["path"]
                   for operation in retrieval})
    assert len(urls) == len(retrieval) == 181
    latest = tmp_path / "latest"
    latest.mkdir()
    receipt = {"completed_at_utc": datetime.now(timezone.utc).isoformat(), "providers": {
        "twelve": {"status": "COLLECTED_PARTIAL", "collected_pages": 3,
                   "substantive_work_performed": True, "credential_present": True,
                   "endpoint_count": 185,
                   "verified_operations": ["twelve:get:/time_series", "twelve:get:/quote"]}}}
    (latest / "twelve.json").write_text(json.dumps(receipt))
    candidates = [candidate(url) for url in urls]
    f = ProviderFederator(catalog_path, latest)
    links = f.links_for(candidates)
    assert {link.operation_id for link in links} == {operation["id"] for operation in retrieval}
    assert all(link.provider_id == "twelve" for link in links)
    assert all(link.metadata["operation_method"] == "GET" for link in links)
    assert all(link.status == "COLLECTED_PARTIAL" for link in links)
    assert sum(link.metadata["operation_verified"] for link in links) == 2
    service = DiscoveryRegistryService(tmp_path)
    service.store.upsert_candidates(candidates)
    first = service.federate_existing_providers(catalog_path, latest)
    second = service.federate_existing_providers(catalog_path, latest)
    assert first["links_recorded"] == len(links)
    assert first["events_recorded"] == 2
    assert second["events_recorded"] == 0
    assert first["readiness"]["providers"]["twelve"]["ready"] is True
    assert first["readiness"]["providers"]["twelve"]["advanceable_operations"] == 2
    assert service.snapshot()["qualification_events"] == 2
    service.close()
