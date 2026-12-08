"""Verify the live packet against the durable, reviewed federation baseline."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

from icarus_engine.federation_acceptance import validate_receipt, verify_published_acceptance
from tools.federation_acceptance_review import ACCEPTANCE, NATIVE_RECEIPT, SOURCE, require, sha256

PACKET = "automation_intelligence/interrepo/latest.json"
HEARTBEAT_FIELDS = {"observed_at", "packet_id", "source_commit", "canonical_acceptance"}


def commit(value):
    require(isinstance(value, str) and re.fullmatch("[0-9a-f]{40}", value), "invalid commit SHA")
    return value


def ancestor(repo, left, right):
    result = subprocess.run(
        ["git", "-C", str(repo), "merge-base", "--is-ancestor", commit(left), commit(right)],
        check=False,
    )
    require(result.returncode == 0, f"{left} is outside the validated lineage of {right}")


def packet_at(peer, receipt):
    revision = commit(receipt["icarus_engine_commit"])
    ref = f"{revision}:{PACKET}"
    blob = subprocess.check_output(["git", "-C", str(peer), "rev-parse", ref], encoding="utf-8").strip()
    require(blob == receipt["peer_packet_blob_sha"], "peer packet Git blob differs from receipt")
    packet = json.loads(subprocess.check_output(["git", "-C", str(peer), "cat-file", "blob", ref]))
    require(packet["packet_id"] == receipt["peer_packet_id"] and
            packet["source_commit"] == receipt["peer_source_commit"], "peer packet identity differs from receipt")
    return packet


def without(row, fields):
    return {k: v for k, v in row.items() if k not in fields}


def durable_lane(row):
    if (row.get("evidence_status") == "DURABILITY_ONLY"
            and row.get("completion_semantics") == "DURABILITY_RECEIPT_ONLY"
            and row.get("substantive_research_evidence") is False
            and row.get("execution_authorized") is False):
        return without(row, {"run_id", "finalization_commit_sha", "heartbeat_blob_sha", "finalization_blob_sha"})
    return row


def collection_snapshot(row):
    clocks, summary = row.get("clocks"), row.get("summary")
    if (row.get("evidence_status") == "HISTORICAL_COLLECTION_EVIDENCE"
            and row.get("candidate_evidence_eligible") is False
            and row.get("execution_authorized") is False
            and isinstance(clocks, dict) and isinstance(summary, dict)
            and "collected_at" in clocks and "fields_sha256" in summary and "fields_bytes" in summary):
        return dict(without(row, {"artifact_id", "source_artifact_blob_sha"}),
                    clocks=without(clocks, {"collected_at"}),
                    summary=without(summary, {"fields_sha256", "fields_bytes"}))
    return row


def compare_packets(reviewed, live, acceptance, *, projections_verified=False):
    previous = without(reviewed, HEARTBEAT_FIELDS)
    current = without(live, HEARTBEAT_FIELDS)
    refreshed = []
    for field, projection in (("lanes", durable_lane), ("historical_artifacts", collection_snapshot)):
        reviewed_rows, live_rows = previous.get(field), current.get(field)
        if json.dumps(reviewed_rows, sort_keys=True) == json.dumps(live_rows, sort_keys=True):
            continue
        if field == "historical_artifacts":
            require(projections_verified, "live historical collection projections are not fully verified")
        require(isinstance(reviewed_rows, list) and isinstance(live_rows, list)
                and len(reviewed_rows) == len(live_rows), f"peer evidence changed and requires review: {field}")
        require(all(old.keys() == new.keys() for old, new in zip(reviewed_rows, live_rows)),
                f"peer evidence changed and requires review: {field}")
        previous[field] = [projection(row) for row in reviewed_rows]
        current[field] = [projection(row) for row in live_rows]
        refreshed.append(field)
    # Canonical JSON preserves distinctions such as a boolean changing to an integer.
    changed = sorted(key for key in previous.keys() | current.keys()
                     if key not in previous or key not in current or
                     json.dumps(previous[key], sort_keys=True) != json.dumps(current[key], sort_keys=True))
    require(not changed, "peer evidence changed and requires review: " + ", ".join(changed))
    ack = live["canonical_acceptance"]
    if ack != reviewed["canonical_acceptance"]:
        expected = {
            "accepted_by_icarus_commit": acceptance["accepted_by_icarus_commit"],
            "accepted_peer_packet_id": acceptance["peer_packet_id"],
            "accepted_peer_packet_blob_sha": acceptance["peer_packet_blob_sha"],
            "accepted_peer_source_commit": acceptance["peer_source_commit"],
        }
        require(ack["status"] == "VERIFIED_PRIOR_PACKET" and all(ack.get(k) == v for k, v in expected.items()),
                "changed peer acknowledgment does not identify published acceptance")
    return refreshed


def verify(live_path, baseline, peer):
    live = json.loads(live_path.read_bytes())
    validate_receipt(live)
    current = subprocess.check_output(["git", "rev-parse", "HEAD"], encoding="utf-8").strip()
    require(live["icarus_commit"] == current, "live receipt belongs to a different validator revision")
    reviewed_raw = (baseline / NATIVE_RECEIPT).read_bytes()
    canonical = baseline / ACCEPTANCE
    source = json.loads((baseline / SOURCE).read_bytes())
    require(source["receipt_sha256"] == sha256(reviewed_raw) and
            source["acceptance_sha256"] == sha256(canonical.read_bytes()), "reviewed files do not match their digests")
    reviewed = json.loads(reviewed_raw)
    acceptance = verify_published_acceptance(reviewed, canonical)
    require(source["validator_commit"] == reviewed["icarus_commit"] == acceptance["accepted_by_icarus_commit"],
            "reviewed validator revision differs from source")
    ancestor(".", acceptance["accepted_by_icarus_commit"], current)
    ancestor(peer, reviewed["icarus_engine_commit"], live["icarus_engine_commit"])
    ancestor(peer, reviewed["peer_source_commit"], live["peer_source_commit"])
    for receipt in (reviewed, live):
        ancestor(peer, receipt["peer_source_commit"], receipt["icarus_engine_commit"])
    packet = packet_at(peer, live)
    count = live.get("historical_packet_projection_verified_count")
    refreshed = compare_packets(packet_at(peer, reviewed), packet, acceptance,
                                projections_verified=(type(count) is int
                                                      and count == len(packet["historical_artifacts"])))
    if refreshed:
        disposition = "verified_evidence_refresh"
    elif reviewed["peer_packet_id"] == live["peer_packet_id"]:
        disposition = "reviewed_packet"
    else:
        disposition = "equivalent_heartbeat"
    return {"acceptance": disposition, "refreshed_evidence": refreshed,
            "reviewed_packet": reviewed["peer_packet_id"], "live_packet": live["peer_packet_id"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--peer", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.live, args.baseline, args.peer), sort_keys=True))
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Canonical federation acceptance remains pending: {exc}\n")


if __name__ == "__main__":
    main()
