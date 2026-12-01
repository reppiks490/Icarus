from __future__ import annotations

import pytest

from icarus_engine.discovery_registry.contracts import CatalogEntry, PolicyState, SourceClass
from icarus_engine.discovery_registry.policy import PolicyTriage


def entry(
    *,
    url: str = "https://example.com/tool",
    description: str = "",
    name: str = "Example",
    catalog_id: str = "api-mega-list",
) -> CatalogEntry:
    return CatalogEntry(
        entry_id="e1",
        snapshot_id="s1",
        catalog_id=catalog_id,
        source_path="README.md",
        canonical_name=name,
        endpoint_or_tool_url=url,
        description=description,
        raw_row_sha256="a" * 64,
        source_order=1,
    )


def test_explicit_circumvention_is_rejected():
    decision = PolicyTriage().evaluate(
        entry(description="Bypass Bloomberg paywall and extract premium content")
    )
    assert decision.policy_state is PolicyState.REJECTED
    assert decision.reason_code == "EXPLICIT_ACCESS_CONTROL_CIRCUMVENTION"


def test_ordinary_scraper_is_review_required_not_auto_allowed():
    item = entry(
        url="https://apify.com/acme/news",
        description="Extract public news headlines",
    )
    decision = PolicyTriage().evaluate(item)
    assert decision.policy_state is PolicyState.REVIEW_REQUIRED
    assert PolicyTriage().classify_source(item) is SourceClass.SCRAPER_ACTOR


def test_ai_tools_default_to_capability_only():
    item = entry(
        url="https://example.com/ai",
        description="Coding assistant",
        catalog_id="ai-agent-tools",
    )
    defaults = PolicyTriage().candidate_defaults(item, catalog_id="ai-agent-tools")
    assert defaults["capability_only"] is True
    assert defaults["source_class"] is SourceClass.AI_TOOL


def test_marketing_claims_do_not_auto_allow():
    for phrase in ("free official API", "best real-time feed", "no login required"):
        assert PolicyTriage().evaluate(entry(description=phrase)).policy_state is PolicyState.REVIEW_REQUIRED


def test_explicit_credential_theft_and_malware_are_rejected():
    for phrase in (
        "Harvest API tokens and passwords from private sessions",
        "Spyware agent for collecting hidden credentials",
        "Malware utility for token theft",
    ):
        assert PolicyTriage().evaluate(entry(description=phrase)).policy_state is PolicyState.REJECTED


def test_mcp_capability_is_not_misclassified_as_generic_scraper():
    item = entry(
        url="https://apify.com/acme/finance-mcp",
        description="MCP server exposing research tools to AI agents",
    )
    assert PolicyTriage().classify_source(item) is SourceClass.MCP_CAPABILITY


def test_opaque_directional_predictions_default_to_challenger_only():
    item = entry(description="AI stock prediction with LONG/SHORT trade calls and confidence scores")
    defaults = PolicyTriage().candidate_defaults(item, catalog_id="api-mega-list")
    assert defaults["challenger_only"] is True
    assert defaults["policy_state"] is PolicyState.REVIEW_REQUIRED


@pytest.mark.parametrize("url", [
    "https://api.massive.com/v3/aggs/ticker/AAPL/range/1/day",
    "https://financialmodelingprep.com/stable/quote",
    "https://api-v2.intrinio.com/securities",
    "https://data.alpaca.markets/v2/stocks/bars",
    "https://api.tiingo.com/tiingo/daily/AAPL/prices",
])
def test_commercial_vendor_hosts_are_classified_as_licensed_feed_adapters(url):
    item = entry(url=url)
    assert PolicyTriage().classify_source(item) is SourceClass.LICENSED_FEED
    # The class is descriptive: recognising a vendor is not a licence or access.
    assert PolicyTriage().evaluate(item).policy_state is PolicyState.REVIEW_REQUIRED
    defaults = PolicyTriage().candidate_defaults(item, catalog_id="api-mega-list")
    assert defaults["source_class"] is SourceClass.LICENSED_FEED
    assert defaults["capability_only"] is False
    assert defaults["challenger_only"] is False
    assert defaults["policy_state"] is PolicyState.REVIEW_REQUIRED


@pytest.mark.parametrize("url", [
    "https://publicreporting.cftc.gov/resource/gpe5-46if.json",
    "https://api.stlouisfed.org/fred/series",
    "https://api.exchange.coinbase.com/products/BTC-USD/trades",
    "https://api.bybit.com/v5/market/kline",
    "https://data.sec.gov/submissions/CIK0000320193.json",
])
def test_official_public_endpoints_are_classified_without_licence_claims(url):
    item = entry(url=url)
    assert PolicyTriage().classify_source(item) is SourceClass.OFFICIAL_PUBLIC_API
    assert PolicyTriage().evaluate(item).policy_state is PolicyState.REVIEW_REQUIRED


@pytest.mark.parametrize("url", [
    "https://bybit.com/v5/market/kline",
    "https://polygon.io/dashboard",
    "https://twelvedata.com/pricing",
    "https://alpaca.markets/marketing",
    "https://api.massive.com.evil.example/v3/aggs",
    "https://not-twelve.example/api.twelvedata.com",
])
def test_marketing_and_lookalike_hosts_stay_unknown(url):
    assert PolicyTriage().classify_source(entry(url=url)) is SourceClass.UNKNOWN


def test_trailing_root_dot_is_the_same_api_host():
    assert PolicyTriage().classify_source(
        entry(url="https://api.twelvedata.com./time_series")) is SourceClass.LICENSED_FEED
    assert PolicyTriage().classify_source(
        entry(url="https://publicreporting.cftc.gov./resource/x.json")) is SourceClass.OFFICIAL_PUBLIC_API


def test_policy_taxonomy_covers_every_admitted_provider_api_origin():
    from icarus_engine.discovery_registry.federation import _PROVIDER_API_ORIGINS

    for provider, origin in _PROVIDER_API_ORIGINS.items():
        source_class = PolicyTriage().classify_source(entry(url=origin))
        assert source_class in {SourceClass.LICENSED_FEED, SourceClass.OFFICIAL_PUBLIC_API}, provider


def test_ai_tool_catalog_keeps_capability_precedence_over_host_taxonomy():
    mcp = entry(url="https://github.com/acme/market-mcp", catalog_id="ai-agent-tools",
                description="MCP server exposing market data tools")
    assert PolicyTriage().classify_source(mcp) is SourceClass.MCP_CAPABILITY
    tool = entry(url="https://api.twelvedata.com/time_series", catalog_id="ai-agent-tools",
                 description="Coding assistant")
    assert PolicyTriage().classify_source(tool) is SourceClass.AI_TOOL


def test_provider_marketing_domains_never_borrow_feed_classification():
    from urllib.parse import urlsplit

    from icarus_engine.discovery_registry import federation

    for provider, domains in federation.PROVIDER_DOMAINS.items():
        origin_host = urlsplit(federation._PROVIDER_API_ORIGINS[provider]).hostname
        for domain in domains:
            if domain == origin_host:
                continue
            source = PolicyTriage().classify_source(entry(url=f"https://{domain}"))
            if domain == "fred.stlouisfed.org":
                # FRED's public data host, distinct from the bare marketing site.
                assert source is SourceClass.OFFICIAL_PUBLIC_API
            else:
                assert source is SourceClass.UNKNOWN, (provider, domain)
