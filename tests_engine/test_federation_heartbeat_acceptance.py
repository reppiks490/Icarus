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
