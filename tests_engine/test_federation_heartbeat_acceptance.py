import copy

import pytest

from tools.federation_heartbeat_acceptance import compare_packets


@pytest.fixture
def baseline():
    accepted = {
        "accepted_by_icarus_commit": "1" * 40,
        "peer_packet_id": "a" * 64,
        "peer_packet_blob_sha": "2" * 40,
        "peer_source_commit": "3" * 40,
    }
    packet = {
        "observed_at": "2026-12-08T18:00:00Z",
        "packet_id": accepted["peer_packet_id"],
        "source_commit": accepted["peer_source_commit"],
        "canonical_acceptance": {"status": "UNAVAILABLE"},
        "lanes": [{"name": "test", "execution_authorized": False}],
        "source_contract_blobs": {"mcp": "4" * 40},
    }
    return packet, accepted


def test_equivalent_heartbeat_and_matching_acknowledgment(baseline):
    packet, accepted = baseline
    compare_packets(packet, packet, accepted)
    next_packet = dict(packet, observed_at="2026-12-08T18:20:00Z", packet_id="b" * 64, source_commit="5" * 40)
    compare_packets(packet, next_packet, accepted)
    next_packet["canonical_acceptance"] = {
        "status": "VERIFIED_PRIOR_PACKET",
        "accepted_by_icarus_commit": accepted["accepted_by_icarus_commit"],
        "accepted_peer_packet_id": accepted["peer_packet_id"],
        "accepted_peer_packet_blob_sha": accepted["peer_packet_blob_sha"],
        "accepted_peer_source_commit": accepted["peer_source_commit"],
    }
    compare_packets(packet, next_packet, accepted)
    next_packet["canonical_acceptance"]["accepted_peer_packet_id"] = "c" * 64
    with pytest.raises(ValueError, match="acknowledgment"):
        compare_packets(packet, next_packet, accepted)


@pytest.mark.parametrize("field", ["lanes", "source_contract_blobs", "unknown_field"])
def test_changed_evidence_requires_new_review(baseline, field):
    packet, accepted = baseline
    changed = copy.deepcopy(packet)
    changed[field] = {"data": 1}
    with pytest.raises(ValueError, match=field):
        compare_packets(packet, changed, accepted)


def test_numeric_zero_does_not_equal_a_false_execution_flag(baseline):
    packet, accepted = baseline
    changed = copy.deepcopy(packet)
    changed["lanes"][0]["execution_authorized"] = 0
    with pytest.raises(ValueError, match="lanes"):
        compare_packets(packet, changed, accepted)


def test_durability_receipt_advances_under_same_lane_contract(baseline):
    packet, accepted = baseline
    packet["lanes"][0].update(evidence_status="DURABILITY_ONLY",
                              completion_semantics="DURABILITY_RECEIPT_ONLY",
                              substantive_research_evidence=False, run_id="first")
    refreshed = copy.deepcopy(packet)
    refreshed["lanes"][0]["run_id"] = "next"
    assert compare_packets(packet, refreshed, accepted) == ["lanes"]
    refreshed["lanes"][0]["name"] = "different"
    with pytest.raises(ValueError, match="lanes"):
        compare_packets(packet, refreshed, accepted)


def test_collection_snapshot_advances_only_with_verified_projections(baseline):
    packet, accepted = baseline
    packet["historical_artifacts"] = [{
        "lane": "provider_collection", "evidence_status": "HISTORICAL_COLLECTION_EVIDENCE",
        "candidate_evidence_eligible": False, "execution_authorized": False,
        "path": "sources/provider.json", "artifact_id": "old",
        "clocks": {"collected_at": "old", "availability_clock": "event"},
        "summary": {"fields_sha256": "old", "fields_bytes": 10, "fields_present": ["test"]},
    }]
    refreshed = copy.deepcopy(packet)
    row = refreshed["historical_artifacts"][0]
    row["clocks"]["collected_at"] = "new"
    row["summary"]["fields_sha256"] = "new"
    row["artifact_id"] = "new"
    with pytest.raises(ValueError, match="not fully verified"):
        compare_packets(packet, refreshed, accepted)
    assert compare_packets(packet, refreshed, accepted, projections_verified=True) == ["historical_artifacts"]
    row["candidate_evidence_eligible"] = True
    with pytest.raises(ValueError, match="requires review"):
        compare_packets(packet, refreshed, accepted, projections_verified=True)
