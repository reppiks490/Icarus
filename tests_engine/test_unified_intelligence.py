from __future__ import annotations

from itertools import permutations, product

import pytest

from icarus_engine.brain import SUBSYSTEMS
from icarus_engine.unified_intelligence import IntelligenceClaim, UnifiedIntelligenceSpine


def _claim(source: str, stance: float, **overrides):
    body = dict(
        source=source,
        source_kind="native",
        semantic_key="NQ:time_price_phase",
        stance=stance,
        confidence=0.8,
        evidence_class="derived",
        observed_at="2026-10-01T14:00:00Z",
        received_at="2026-10-01T14:00:01Z",
        regime="RTH",
        horizon_seconds=300,
        lineage=(source + ":root",),
        falsifiers=("future outcome disagrees",),
        details={"test": True},
    )
    body.update(overrides)
    return IntelligenceClaim(**body)


def test_unified_spine_preserves_disagreement_and_never_grants_authority():
    spine = UnifiedIntelligenceSpine()
    spine.ingest(_claim("chronofold", 0.9))
    spine.ingest(_claim("f4d3-lens", -0.7, source_kind="foreign_lens"))
    out = spine.snapshot()

    assert out["claim_count"] == 2
    assert out["fused_state"][0]["directional_conflict"] is True
    assert out["fused_state"][0]["effective_independent_families"] == 2
    assert out["execution_authorized"] is False
    assert out["production_decision_authorized"] is False

    foreign = next(row for row in out["source_contributions"] if row["source"] == "f4d3-lens")
    assert foreign["foreign_lens_quarantined"] is True
    assert foreign["predictive_incremental_information"] is None


def test_unified_spine_discounts_shared_ancestry_instead_of_double_counting():
    spine = UnifiedIntelligenceSpine()
    shared = ("same-market-record", "same-derived-feature")
    spine.ingest(_claim("psi", 0.6, lineage=shared, confidence=0.7))
    spine.ingest(_claim("apex", 0.7, lineage=shared, confidence=0.9))
    out = spine.snapshot()
    fused = out["fused_state"][0]

    assert fused["raw_claim_count"] == 2
    assert fused["effective_independent_families"] == 1
    assert fused["shared_ancestry_discounted"] == 1
    assert fused["consensus_stance"] == 0.7


def test_unified_spine_is_idempotent_and_causally_as_of():
    spine = UnifiedIntelligenceSpine()
    first = spine.ingest(_claim("chronofold", 0.4))
    second = spine.ingest(_claim("chronofold", 0.4))
    assert first["idempotent"] is False
    assert second["idempotent"] is True

    before_receipt = spine.snapshot(as_of="2026-10-01T14:00:00Z")
    after_receipt = spine.snapshot(as_of="2026-10-01T14:00:01Z")
    assert before_receipt["claim_count"] == 0
    assert after_receipt["claim_count"] == 1


def test_unified_spine_reports_structural_novelty_without_calling_it_edge():
    spine = UnifiedIntelligenceSpine()
    spine.ingest(_claim("chronofold", 0.4, semantic_key="shared"))
    spine.ingest(_claim("psi", 0.5, semantic_key="shared"))
    spine.ingest(_claim("f4d3-lens", 0.8, source_kind="foreign_lens", semantic_key="foreign-only"))

    out = spine.snapshot()
    f4d3 = next(row for row in out["source_contributions"] if row["source"] == "f4d3-lens")
    chronofold = next(row for row in out["source_contributions"] if row["source"] == "chronofold")

    assert f4d3["structural_novelty_ratio"] == 1.0
    assert f4d3["structural_redundancy_ratio"] == 0.0
    assert chronofold["structural_novelty_ratio"] == 0.0
    assert chronofold["structural_redundancy_ratio"] == 1.0
    assert f4d3["predictive_status"] == "UNMEASURED_UNTIL_OUTCOME_VALIDATION"


def test_unavailable_claim_cannot_carry_confidence():
    try:
        _claim("broken", 0.0, evidence_class="unavailable", confidence=0.5).normalized()
    except ValueError as ex:
        assert "zero confidence" in str(ex)
    else:
        raise AssertionError("unavailable evidence with confidence must fail closed")


def test_unified_intelligence_spine_is_registered_in_adaptive_brain():
    rows = {row["id"]: row for row in SUBSYSTEMS}
    assert "unified-intelligence" in rows
    assert rows["unified-intelligence"]["owner"] == "omega"
    assert "redundancy" in rows["unified-intelligence"]["job"].lower()
    assert "disagreement" in rows["unified-intelligence"]["job"].lower()


def test_partial_and_transitive_ancestry_form_one_inspectable_component():
    spine = UnifiedIntelligenceSpine()
    claims = [
        _claim("alpha", 0.6, lineage=("A", "B"), confidence=0.7),
        _claim("bridge", -0.7, lineage=("B", "C"), confidence=0.9),
        _claim("gamma", 0.2, lineage=("C", "D"), confidence=0.5),
    ]
    receipts = spine.ingest_many(claims)
    fused = spine.snapshot()["fused_state"][0]

    assert fused["structural_dependency_group_count"] == 1
    assert fused["effective_independent_families"] == 1
    assert fused["shared_ancestry_discounted"] == 2
    assert fused["consensus_stance"] == pytest.approx(-0.7)
    assert fused["statistical_independence"] == "NOT_ESTABLISHED"
    assert fused["structural_dependency_groups"] == [{
        "claim_ids": sorted(r["claim_id"] for r in receipts),
        "roots": ["A", "B", "C", "D"],
        "shared_roots": ["B", "C"],
        "sources": ["alpha", "bridge", "gamma"],
        "representative_claim_id": receipts[1]["claim_id"],
        "directional_conflict": True,
    }]
    assert fused["directional_conflict"] is True
    assert fused["representative_directional_conflict"] is False
    assert fused["weighted_disagreement"] == 0.0
    assert fused["all_claim_weighted_disagreement"] > 0.0


def test_unknown_ancestry_stays_visible_without_qualified_consensus_weight():
    spine = UnifiedIntelligenceSpine()
    spine.ingest(_claim("known", 0.4, lineage=("A",), confidence=0.6))
    unknown = spine.ingest(_claim("unknown", -0.9, lineage=(), confidence=1.0))
    fused = spine.snapshot()["fused_state"][0]

    assert fused["raw_claim_count"] == 2
    assert fused["structural_dependency_group_count"] == 1
    assert fused["unknown_ancestry_claim_count"] == 1
    assert fused["unknown_ancestry_claims"] == [unknown["claim_id"]]
    assert fused["shared_ancestry_discounted"] == 0
    assert fused["consensus_stance"] == 0.4
    assert fused["directional_conflict"] is True
    assert fused["representative_directional_conflict"] is False
    assert fused["all_claim_weighted_disagreement"] > 0.0
    assert fused["sources"] == ["known", "unknown"]

    unknown_only = UnifiedIntelligenceSpine()
    unknown_only.ingest_many([
        _claim("first", 0.8, lineage=()),
        _claim("second", -0.8, lineage=()),
    ])
    fused = unknown_only.snapshot()["fused_state"][0]
    assert fused["effective_independent_families"] == 0
    assert fused["structural_dependency_groups"] == []
    assert fused["unknown_ancestry_claim_count"] == 2
    assert fused["shared_ancestry_discounted"] == 0
    assert fused["consensus_stance"] is None
    assert fused["weighted_disagreement"] is None
    assert fused["directional_conflict"] is True
    assert fused["all_claim_weighted_disagreement"] == pytest.approx(0.8)


def test_component_representatives_and_snapshot_are_order_invariant():
    claims = [
        _claim("positive", 0.9, lineage=("A", "B")),
        _claim("negative", -0.7, lineage=("B", "C")),
        _claim("disjoint", 0.2, lineage=("D",), confidence=0.3),
        _claim("unknown", -0.4, lineage=()),
    ]
    baseline = UnifiedIntelligenceSpine()
    receipts = baseline.ingest_many(claims)
    expected = baseline.snapshot()
    overlapping = next(g for g in expected["fused_state"][0]["structural_dependency_groups"]
                       if len(g["claim_ids"]) == 2)
    assert overlapping["representative_claim_id"] == min(r["claim_id"] for r in receipts[:2])
    for order in permutations(claims):
        spine = UnifiedIntelligenceSpine()
        spine.ingest_many(order)
        assert spine.snapshot() == expected


def test_later_received_bridge_does_not_change_earlier_components():
    spine = UnifiedIntelligenceSpine()
    spine.ingest_many([
        _claim("alpha", 0.8, lineage=("A",)),
        _claim("beta", -0.8, lineage=("B",)),
    ])
    before = spine.snapshot(as_of="2026-10-01T14:00:01Z")
    spine.ingest(_claim("bridge", 0.6, lineage=("A", "B"), confidence=0.9,
                        received_at="2026-10-01T14:01:00Z"))
    assert spine.snapshot(as_of="2026-10-01T14:00:01Z") == before
    assert before["fused_state"][0]["structural_dependency_group_count"] == 2
    after = spine.snapshot(as_of="2026-10-01T14:01:00Z")["fused_state"][0]
    assert after["structural_dependency_group_count"] == 1
    assert after["shared_ancestry_discounted"] == 2
    assert after["consensus_stance"] == pytest.approx(0.6)
    assert after["directional_conflict"] is True


def test_ancestry_components_do_not_cross_semantic_regime_or_horizon_scope():
    spine = UnifiedIntelligenceSpine()
    spine.ingest_many([
        _claim("base", 0.5, lineage=("A",)),
        _claim("semantic", -0.5, lineage=("A",), semantic_key="NQ:other"),
        _claim("regime", -0.5, lineage=("A",), regime="ETH"),
        _claim("horizon", -0.5, lineage=("A",), horizon_seconds=600),
    ])
    view = spine.snapshot()
    assert view["semantic_group_count"] == 4
    assert all(g["structural_dependency_group_count"] == 1 for g in view["fused_state"])
    assert all(g["shared_ancestry_discounted"] == 0 for g in view["fused_state"])
    assert not any(g["directional_conflict"] for g in view["fused_state"])


@pytest.mark.parametrize("lineage", ["AB", "", b"AB", b"", {"A": True}, {"A"}, 0, False])
def test_malformed_lineage_containers_cannot_become_evidence(lineage):
    with pytest.raises(ValueError, match="lineage must"):
        _claim("malformed", 0.1, lineage=lineage).normalized()
    body = _claim("malformed", 0.1).normalized()
    body["lineage"] = lineage
    with pytest.raises(ValueError, match="lineage must"):
        UnifiedIntelligenceSpine().ingest(body)


def test_absent_null_and_empty_lineage_share_the_unknown_contract():
    body = _claim("unknown", 0.1, lineage=()).normalized()
    spine = UnifiedIntelligenceSpine()
    first = spine.ingest(body)
    body["lineage"] = None
    assert spine.ingest(body)["claim_id"] == first["claim_id"]
    del body["lineage"]
    assert spine.ingest(body)["idempotent"] is True
    assert spine.snapshot()["fused_state"][0]["unknown_ancestry_claim_count"] == 1


def test_valid_normalized_claim_hashes_remain_compatible():
    spine = UnifiedIntelligenceSpine()
    assert spine.ingest(_claim("chronofold", 0.4))["claim_id"] == (
        "03fdf351d7c239fb8e4c20e3188fbf28819a33b3e8baaa0c24627f6b066e803d"
    )
    receipt = spine.ingest(_claim("psi", -0.2, lineage=("B", "A", "A")))
    assert receipt["claim_id"] == "ad5a02621a94340843acfa2bef15f8aab5aca7bf6ef2b6a2d43dd7fe1da9d16b"
    assert spine.ingest(_claim("psi", -0.2, lineage=["A", "B"]))["idempotent"] is True
    assert receipt["execution_authorized"] is False
    assert receipt["production_decision_authorized"] is False


@pytest.mark.parametrize("as_mapping", [False, True])
def test_claim_receipt_and_component_identity_survive_caller_detail_mutation(as_mapping):
    details = {"trace": {"values": [1, 2]}}
    claim = _claim("detached", 0.5, details=details)
    payload = claim.normalized() if as_mapping else claim
    spine = UnifiedIntelligenceSpine()
    receipt = spine.ingest(payload)
    before = spine.snapshot()
    details["trace"]["values"].append(3)
    if as_mapping:
        payload["details"]["trace"]["values"].append(4)
    after = spine.snapshot()
    assert after == before
    component = after["fused_state"][0]["structural_dependency_groups"][0]
    assert component["representative_claim_id"] == receipt["claim_id"]


def test_zero_confidence_ancestry_has_no_vote_or_directional_conflict():
    spine = UnifiedIntelligenceSpine()
    spine.ingest_many([
        _claim("positive", 1.0, lineage=("A",), confidence=0.0, evidence_class="unavailable"),
        _claim("negative", -1.0, lineage=("A", "B"), confidence=0.0),
    ])
    fused = spine.snapshot()["fused_state"][0]
    assert fused["structural_dependency_group_count"] == 1
    assert fused["consensus_stance"] is None
    assert fused["weighted_disagreement"] is None
    assert fused["all_claim_weighted_disagreement"] is None
    assert fused["directional_conflict"] is False


def _graph_oracle(roots_by_source):
    """Independent pairwise graph traversal, without production grouping helpers."""
    unseen = {source for source, roots in roots_by_source.items() if roots}
    groups = []
    while unseen:
        pending = [min(unseen)]
        component = set()
        while pending:
            source = pending.pop()
            if source in component:
                continue
            component.add(source)
            unseen.discard(source)
            pending.extend(other for other in unseen
                           if roots_by_source[source] & roots_by_source[other])
        groups.append(sorted(component))
    return sorted(groups)


def test_bounded_exhaustive_components_match_independent_graph_oracle():
    # All 512 assignments of three declared roots to three claims, including
    # empty ancestry, partial overlaps and a bridge between disjoint endpoints.
    for masks in product(range(8), repeat=3):
        roots = {str(i): {root for bit, root in enumerate("ABC") if mask & (1 << bit)}
                 for i, mask in enumerate(masks)}
        spine = UnifiedIntelligenceSpine()
        spine.ingest_many(_claim(source, 0.2, lineage=tuple(sorted(values)))
                          for source, values in roots.items())
        fused = spine.snapshot()["fused_state"][0]
        actual = sorted(group["sources"] for group in fused["structural_dependency_groups"])
        expected = _graph_oracle(roots)
        assert actual == expected, masks
        unknown = sum(not values for values in roots.values())
        assert fused["unknown_ancestry_claim_count"] == unknown
        assert fused["shared_ancestry_discounted"] == 3 - unknown - len(expected)
        assert fused["statistical_independence"] == "NOT_ESTABLISHED"
