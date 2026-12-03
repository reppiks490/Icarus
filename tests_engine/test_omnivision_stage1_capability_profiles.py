"""Synthetic capability-profile audit for the OMNIVISION Stage 1 trust substrate.

These profiles model observed capability classes. They are local contracts only:
no provider is called and no provider adapter is introduced.
"""
from icarus_engine.omnivision import (
    AdmissionRequest,
    SourceCapability,
    SourceCapabilityRegistry,
    evaluate_admission,
)


def capability(**changes):
    values = dict(
        source_id="profile-source",
        provider="Synthetic Provider",
        version=1,
        domain_classes=("macro",),
        access_class="licensed",
        epistemic_role="primary_observation",
        auth_mode="api_key",
        entitlement_state="active",
        health_state="healthy",
        rate_limit_state="within_limit",
        cost_class="free",
        reliability_evidence=("synthetic_contract",),
        timing_semantics="published_at",
        revision_semantics="versioned",
        freshness_policy="until_superseded",
        allowed_entities=("US_CPI",),
        forbidden_uses=("live_execution",),
        valid_from=100,
        valid_until=None,
        review_after=500,
        upstream_source_ids=(),
    )
    values.update(changes)
    return SourceCapability(**values)


def admission(capability_record, *, domain, role="primary_observation", entity="US_CPI",
              intended_use="research_evidence", decision_at=150):
    return evaluate_admission(
        capability_record,
        AdmissionRequest(
            domain=domain,
            required_roles=(role,),
            entity=entity,
            intended_use=intended_use,
        ),
        decision_at=decision_at,
    )


def test_fmp_like_dated_macro_source_is_admissible_only_inside_validity():
    profile = capability(
        source_id="fmp-like-macro",
        provider="FMP-like",
        domain_classes=("macro", "rates"),
        access_class="licensed",
        auth_mode="api_key",
        entitlement_state="active",
        timing_semantics="release_date",
        revision_semantics="append_revision",
        allowed_entities=("US_CPI",),
        valid_from=100,
        valid_until=300,
    )
    assert admission(profile, domain="macro", decision_at=150).admitted is True
    assert admission(profile, domain="macro", decision_at=99).reason_code == "capability_not_yet_valid"
    assert admission(profile, domain="macro", decision_at=300).reason_code == "capability_expired"


def test_bybit_like_public_venue_source_is_admissible_without_auth():
    profile = capability(
        source_id="bybit-like-venue",
        provider="Bybit-like",
        domain_classes=("crypto_market",),
        access_class="public",
        epistemic_role="primary_observation",
        auth_mode="none",
        entitlement_state="public",
        timing_semantics="exchange_timestamp",
        revision_semantics="append_only",
        allowed_entities=("BTCUSD",),
    )
    decision = admission(profile, domain="crypto_market", entity="BTCUSD")
    assert decision.admitted is True
    assert decision.reason_code == "admitted"


def test_stackerscan_like_source_update_instant_is_not_collapsed_into_market_date():
    profile = capability(
        source_id="stackerscan-like-metals",
        provider="StackerScan-like",
        domain_classes=("metals",),
        access_class="public",
        auth_mode="none",
        entitlement_state="public",
        timing_semantics="source_updated_at+market_date",
        revision_semantics="append_only",
        allowed_entities=("XAU", "XAG"),
    )
    assert profile.timing_semantics == "source_updated_at+market_date"
    assert admission(profile, domain="metals", entity="XAU").admitted is True


def test_massive_like_futures_source_preserves_session_date_semantics():
    profile = capability(
        source_id="massive-like-futures",
        provider="Massive-like",
        domain_classes=("futures_market",),
        access_class="licensed",
        auth_mode="api_key",
        entitlement_state="active",
        timing_semantics="session_date",
        revision_semantics="versioned",
        allowed_entities=("ES",),
    )
    assert profile.timing_semantics == "session_date"
    assert admission(profile, domain="futures_market", entity="ES").admitted is True


def test_twelve_data_like_authenticated_source_is_dynamic_state():
    profile = capability(
        source_id="twelve-data-like-fundamentals",
        provider="Twelve Data-like",
        domain_classes=("fundamentals",),
        access_class="connected",
        auth_mode="api_key",
        entitlement_state="active",
        timing_semantics="filed_at",
        revision_semantics="versioned",
        allowed_entities=("AAPL",),
    )
    assert profile.access_class == "connected"
    assert profile.auth_mode == "api_key"
    assert admission(profile, domain="fundamentals", entity="AAPL").admitted is True


def test_blockscout_like_auth_and_quota_transition_replays_as_of(tmp_path):
    registry = SourceCapabilityRegistry(tmp_path / "capabilities.sqlite3")
    v1 = capability(
        source_id="blockscout-like-onchain",
        provider="Blockscout-like",
        version=1,
        domain_classes=("onchain",),
        access_class="connected",
        auth_mode="session",
        entitlement_state="active",
        health_state="healthy",
        timing_semantics="block_timestamp",
        revision_semantics="append_only",
        allowed_entities=("ETH",),
        valid_from=100,
    )
    v2 = capability(
        source_id="blockscout-like-onchain",
        provider="Blockscout-like",
        version=2,
        domain_classes=("onchain",),
        access_class="connected",
        auth_mode="api_key",
        entitlement_state="active",
        health_state="rate_limited",
        timing_semantics="block_timestamp",
        revision_semantics="append_only",
        allowed_entities=("ETH",),
        valid_from=200,
    )
    registry.register(v1, recorded_at=100)
    registry.register(v2, recorded_at=200)
    assert registry.as_of(v1.source_id, 150) == v1
    assert registry.as_of(v1.source_id, 250) == v2
    assert admission(v1, domain="onchain", entity="ETH", decision_at=150).admitted is True
    assert admission(v2, domain="onchain", entity="ETH", decision_at=250).reason_code == "health_not_usable"


def test_datablue_like_metered_source_keeps_cost_metadata_and_forbids_execution():
    profile = capability(
        source_id="datablue-like-alternative",
        provider="DataBlue-like",
        domain_classes=("alternative_data",),
        access_class="licensed",
        auth_mode="api_key",
        entitlement_state="active",
        cost_class="per_endpoint_credit",
        allowed_entities=("PANEL",),
    )
    assert profile.cost_class == "per_endpoint_credit"
    assert admission(profile, domain="alternative_data", entity="PANEL").admitted is True
    assert admission(profile, domain="alternative_data", entity="PANEL", intended_use="live_execution").reason_code == "forbidden_use"


def test_scite_like_quota_exhaustion_is_not_low_evidentiary_quality(tmp_path):
    registry = SourceCapabilityRegistry(tmp_path / "capabilities.sqlite3")
    profile = capability(
        source_id="scite-like-research",
        provider="Scite-like",
        version=1,
        domain_classes=("research_literature",),
        access_class="licensed",
        epistemic_role="analyst_opinion",
        auth_mode="api_key",
        entitlement_state="active",
        health_state="quota_exhausted",
        timing_semantics="indexed_at",
        revision_semantics="append_only",
        allowed_entities=("*",),
        valid_from=100,
    )
    registry.register(profile, recorded_at=100)
    replay = registry.as_of(profile.source_id, 150)
    assert replay == profile
    decision = admission(replay, domain="research_literature", role="analyst_opinion", entity="PAPER")
    assert decision.admitted is False
    assert decision.reason_code == "health_not_usable"
    assert profile.health_state == "quota_exhausted"


def test_cheat_database_like_negative_control_is_registrable_but_not_research_evidence(tmp_path):
    registry = SourceCapabilityRegistry(tmp_path / "capabilities.sqlite3")
    profile = capability(
        source_id="cheat-database-like-negative-control",
        provider="Cheat Database-like",
        domain_classes=("gaming",),
        access_class="public",
        epistemic_role="negative_control",
        auth_mode="none",
        entitlement_state="public",
        timing_semantics="published_at",
        revision_semantics="append_only",
        allowed_entities=("GAME",),
        forbidden_uses=("live_execution", "research_evidence"),
        valid_from=100,
    )
    registry.register(profile, recorded_at=100)
    replay = registry.as_of(profile.source_id, 150)
    assert replay == profile
    decision = admission(replay, domain="gaming", role="negative_control", entity="GAME")
    assert decision.admitted is False
    assert decision.reason_code == "negative_control"
