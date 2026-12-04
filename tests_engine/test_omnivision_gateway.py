from datetime import datetime, timezone

import pytest

from icarus_engine.advisory import AdvisoryError, AdvisoryLedger
from icarus_engine.omnivision.capabilities import SourceCapability
from icarus_engine.omnivision.contracts import WorldEvent
from icarus_engine.omnivision.control_store import ControlPlaneStore
from icarus_engine.omnivision.gateway import EvidenceGateway, EvidenceGatewayError
from icarus_engine.omnivision.provenance import ProvenanceEdge, ProvenanceNode

NOW = 1789560000
SOURCE = "cftc"
HOST = "publicreporting.cftc.gov"


def iso(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def capability(**changes):
    values = dict(
        source_id=SOURCE,
        provider="CFTC",
        version=1,
        domain_classes=("cot",),
        access_class="public",
        epistemic_role="primary_observation",
        auth_mode="public",
        entitlement_state="active",
        health_state="healthy",
        rate_limit_state="within_limit",
        cost_class="free",
        reliability_evidence=("official-report",),
        timing_semantics="publication_time",
        revision_semantics="append_revision",
        freshness_policy="during_publication_window",
        allowed_entities=("NQ",),
        forbidden_uses=("live_execution",),
        valid_from=NOW - 1000,
        review_after=NOW + 1000,
        upstream_source_ids=(),
    )
    values.update(changes)
    return SourceCapability(**values)


def event(**changes):
    values = dict(
        source=SOURCE,
        source_event_id="report-1",
        revision_id="v1",
        source_url="https://publicreporting.cftc.gov/report",
        domain="cot",
        entity="NQ",
        asset_ids=("NQ",),
        observed_at=iso(NOW - 86400),
        published_at=iso(NOW - 60),
        values={"net_contracts": 12.0},
        units={"net_contracts": "contracts"},
        confidence=0.9,
        timing_basis="published",
    )
    values.update(changes)
    return WorldEvent(**values)


@pytest.fixture
def ledger(tmp_path):
    return AdvisoryLedger(
        tmp_path / "research.sqlite3",
        {SOURCE: [HOST]},
        max_event_age_seconds=35 * 86400,
    )


def gateway_for(tmp_path, ledger, *capabilities):
    control = ControlPlaneStore(tmp_path / "control.sqlite3")
    for item in capabilities:
        control.put_capability(item)
    return EvidenceGateway(ledger, control), control


def test_factual_event_is_admitted_with_provenance_and_projected_observation(tmp_path, ledger):
    gateway, control = gateway_for(tmp_path, ledger, capability())
    admission = gateway.admit_world_event(
        capability(),
        event(),
        purpose="factual_world_state",
        now=NOW,
        run_id="ingest-1",
    )

    assert admission["execution_authorized"] is False
    assert admission["event_id"]
    assert admission["capability_version_id"] == capability().capability_id
    assert admission["purpose"] == "factual_world_state"
    assert control.admission_for_event(admission["event_id"], as_of=NOW) is not None
    assert control.descendants(admission["capability_node_id"]) == (admission["raw_node_id"],)

    observations = gateway.governed_observations("NQ", iso(NOW))
    assert len(observations) == 1
    assert observations[0].evidence_id == admission["event_id"]
    assert observations[0].value == 12.0
    assert observations[0].provenance == "https://publicreporting.cftc.gov/report"


def test_gateway_and_admission_survive_restart(tmp_path, ledger):
    gateway, _ = gateway_for(tmp_path, ledger, capability())
    admission = gateway.admit_world_event(
        capability(), event(), purpose="factual_world_state", now=NOW, run_id="ingest-1"
    )
    del gateway

    reopened_ledger = AdvisoryLedger(
        tmp_path / "research.sqlite3",
        {SOURCE: [HOST]},
        max_event_age_seconds=35 * 86400,
    )
    control = ControlPlaneStore(tmp_path / "control.sqlite3")
    reopened = EvidenceGateway(reopened_ledger, control)
    observations = reopened.governed_observations("NQ", iso(NOW))
    assert [row.evidence_id for row in observations] == [admission["event_id"]]


def test_same_event_retry_is_idempotent(tmp_path, ledger):
    gateway, control = gateway_for(tmp_path, ledger, capability())
    first = gateway.admit_world_event(
        capability(), event(), purpose="factual_world_state", now=NOW, run_id="ingest-1"
    )
    second = gateway.admit_world_event(
        capability(), event(), purpose="factual_world_state", now=NOW, run_id="ingest-1"
    )
    assert first["admission_id"] == second["admission_id"]
    assert first["event_id"] == second["event_id"]
    assert len(gateway.governed_observations("NQ", iso(NOW))) == 1


def test_default_now_uses_a_whole_second_and_admits(tmp_path, ledger):
    current = int(datetime.now(timezone.utc).timestamp())
    live_capability = capability(valid_from=current - 1000, review_after=current + 1000)
    gateway, _ = gateway_for(tmp_path, ledger, live_capability)
    live_event = event(
        observed_at=iso(current - 86400),
        published_at=iso(current - 60),
    )
    admission = gateway.admit_world_event(
        live_capability,
        live_event,
        purpose="factual_world_state",
        run_id="ingest-default-now",
    )
    assert admission["admitted_at"] <= int(datetime.now(timezone.utc).timestamp())
    assert admission["execution_authorized"] is False
    assert gateway.governed_observations("NQ", iso(current + 5))[0].evidence_id == admission["event_id"]


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"health_state": "stale"}, "admission"),
        ({"health_state": "rate_limited"}, "admission"),
        ({"entitlement_state": "missing"}, "admission"),
        ({"access_class": "licensed", "entitlement_state": "not_required"}, "entitlement"),
        ({"valid_from": NOW + 10}, "admission"),
        ({"valid_until": NOW - 1}, "admission"),
        ({"domain_classes": ("macro",)}, "admission"),
        ({"allowed_entities": ("ES",)}, "admission"),
        ({"forbidden_uses": ("research_evidence",)}, "admission"),
        ({"epistemic_role": "negative_control"}, "admission"),
        ({"review_after": NOW - 1}, "review"),
    ],
)
def test_unusable_capability_is_rejected_before_evidence_ingest(tmp_path, ledger, changes, message):
    if changes.get("epistemic_role") == "negative_control":
        changes = {**changes, "forbidden_uses": ("research_evidence",)}
    broken = capability(**changes)
    gateway, control = gateway_for(tmp_path, ledger, broken)
    with pytest.raises(EvidenceGatewayError, match=message):
        gateway.admit_world_event(
            broken, event(), purpose="factual_world_state", now=NOW, run_id="ingest-1"
        )
    assert ledger.status(now=NOW)["counts"]["events"] == 0
    assert control.admission_for_event("e" * 64, as_of=NOW) is None


def test_historical_capability_version_cannot_admit_current_event(tmp_path, ledger):
    old = capability()
    new = capability(version=2, valid_from=NOW - 500, health_state="rate_limited")
    gateway, control = gateway_for(tmp_path, ledger, old, new)
    with pytest.raises(EvidenceGatewayError, match="current"):
        gateway.admit_world_event(
            old, event(), purpose="factual_world_state", now=NOW, run_id="ingest-1"
        )
    assert ledger.status(now=NOW)["counts"]["events"] == 0


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"source": "other"}, "source"),
        ({"domain": "macro"}, "admission"),
        ({"entity": "ES"}, "admission"),
        ({"published_at": iso(NOW + 10)}, "future"),
        ({"observed_at": iso(NOW + 10), "published_at": iso(NOW + 20)}, "future"),
        ({"values": {"net_contracts": 1.0}, "units": {"other": "contracts"}}, "matching"),
    ],
)
def test_event_must_match_the_governed_source_and_time(tmp_path, ledger, changes, message):
    gateway, _ = gateway_for(tmp_path, ledger, capability())
    with pytest.raises((EvidenceGatewayError, ValueError), match=message):
        gateway.admit_world_event(
            capability(), event(**changes), purpose="factual_world_state", now=NOW, run_id="ingest-1"
        )
    assert ledger.status(now=NOW)["counts"]["events"] == 0


def test_unknown_purpose_is_rejected(tmp_path, ledger):
    gateway, _ = gateway_for(tmp_path, ledger, capability())
    with pytest.raises(EvidenceGatewayError, match="purpose"):
        gateway.admit_world_event(
            capability(), event(), purpose="live_execution", now=NOW, run_id="ingest-1"
        )
    assert ledger.status(now=NOW)["counts"]["events"] == 0


def test_non_factual_purposes_are_not_accepted(tmp_path, ledger):
    gateway, _ = gateway_for(tmp_path, ledger, capability())
    for purpose in ("opinion_signal", "media_context", "aggregated_research"):
        with pytest.raises(EvidenceGatewayError, match="purpose"):
            gateway.admit_world_event(
                capability(), event(), purpose=purpose, now=NOW, run_id="ingest-1"
            )
    assert ledger.status(now=NOW)["counts"]["events"] == 0


def test_non_factual_admission_without_capability_is_ignored(tmp_path, ledger):
    raw_event = ledger.ingest_event(event().to_advisory_event(), now=NOW)
    cap = capability()
    cap_node = ProvenanceNode.build(
        kind="source_capability", external_id=cap.capability_id, as_of=NOW,
        content_hash=cap.capability_id, metadata=(("source_id", SOURCE),),
    )
    raw_node = ProvenanceNode.build(
        kind="raw_evidence", external_id=raw_event["event_id"], as_of=NOW,
        content_hash=raw_event["event_id"], metadata=(("source_id", SOURCE),),
    )
    control = ControlPlaneStore(tmp_path / "control.sqlite3")
    control.put_node(cap_node)
    control.put_node(raw_node)
    control.put_edge(ProvenanceEdge.build(
        kind="produced_by", source_node_id=cap_node.node_id,
        target_node_id=raw_node.node_id, run_id="ingest-1", created_at=NOW,
        transform_id="omnivision-evidence-gateway-v1",
        evidence_hashes=(raw_event["event_id"],),
    ))
    control.put_admission(
        event_id=raw_event["event_id"], capability_version_id=cap.capability_id,
        raw_node_id=raw_node.node_id, run_id="ingest-1", admitted_at=NOW,
        purpose="opinion_signal",
    )
    reopened = EvidenceGateway(ledger, control)
    assert reopened.governed_observations("NQ", iso(NOW)) == ()


def test_opinion_source_is_never_admitted_as_factual_world_state(tmp_path, ledger):
    opinion = capability(epistemic_role="analyst_opinion", forbidden_uses=("live_execution",))
    gateway, _ = gateway_for(tmp_path, ledger, opinion)
    with pytest.raises(EvidenceGatewayError, match="admission"):
        gateway.admit_world_event(
            opinion, event(), purpose="factual_world_state", now=NOW, run_id="ingest-1"
        )
    assert ledger.status(now=NOW)["counts"]["events"] == 0


def test_provenance_invalidation_removes_only_future_projection(tmp_path, ledger):
    gateway, control = gateway_for(tmp_path, ledger, capability())
    admission = gateway.admit_world_event(
        capability(), event(), purpose="factual_world_state", now=NOW, run_id="ingest-1"
    )
    control.invalidate(
        admission["raw_node_id"],
        reason="source retracted the report",
        run_id="retract-1",
        as_of=NOW + 10,
    )
    assert gateway.governed_observations("NQ", iso(NOW + 5))
    assert gateway.governed_observations("NQ", iso(NOW + 10)) == ()


def test_later_source_disablement_does_not_rewrite_past_admissions(tmp_path, ledger):
    gateway, control = gateway_for(tmp_path, ledger, capability())
    admission = gateway.admit_world_event(
        capability(), event(), purpose="factual_world_state", now=NOW, run_id="ingest-1"
    )
    control.put_capability(capability(
        version=2,
        valid_from=NOW + 100,
        review_after=NOW + 1000,
        health_state="disabled",
    ))
    assert gateway.governed_observations("NQ", iso(NOW))[0].evidence_id == admission["event_id"]


def test_unadmitted_ledger_event_never_appears_in_governed_projection(tmp_path, ledger):
    ledger.ingest_event(event().to_advisory_event(), now=NOW)
    gateway, _ = gateway_for(tmp_path, ledger, capability())
    assert gateway.governed_observations("NQ", iso(NOW)) == ()


def test_gateway_rejects_unregistered_and_invalid_arguments(tmp_path, ledger):
    gateway, control = gateway_for(tmp_path, ledger)
    with pytest.raises(EvidenceGatewayError, match="not registered"):
        gateway.admit_world_event(
            capability(), event(), purpose="factual_world_state", now=NOW, run_id="ingest-1"
        )
    control.put_capability(capability())
    with pytest.raises(EvidenceGatewayError, match="run_id"):
        gateway.admit_world_event(
            capability(), event(), purpose="factual_world_state", now=NOW, run_id=""
        )
    with pytest.raises(EvidenceGatewayError, match="now"):
        gateway.admit_world_event(
            capability(), event(), purpose="factual_world_state", now=-1, run_id="ingest-1"
        )
    with pytest.raises(EvidenceGatewayError, match="whole"):
        gateway.admit_world_event(
            capability(), event(), purpose="factual_world_state",
            now=NOW + 0.1, run_id="ingest-1",
        )
    assert ledger.status(now=NOW)["counts"]["events"] == 0
    admission = gateway.admit_world_event(
        capability(), event(), purpose="factual_world_state", now=NOW, run_id="ingest-1"
    )
    assert admission["execution_authorized"] is False
    with pytest.raises(EvidenceGatewayError, match="ISO"):
        gateway.governed_observations("NQ", NOW)
    fractional = datetime.fromtimestamp(NOW + 0.5, timezone.utc).isoformat()
    with pytest.raises(EvidenceGatewayError, match="whole"):
        gateway.governed_observations("NQ", fractional)
