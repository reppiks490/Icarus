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


def compare_packets(reviewed, live, acceptance):
    previous = {k: v for k, v in reviewed.items() if k not in HEARTBEAT_FIELDS}
    current = {k: v for k, v in live.items() if k not in HEARTBEAT_FIELDS}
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
    compare_packets(packet_at(peer, reviewed), packet_at(peer, live), acceptance)
    return {"acceptance": "reviewed_packet" if reviewed["peer_packet_id"] == live["peer_packet_id"]
            else "equivalent_heartbeat", "reviewed_packet": reviewed["peer_packet_id"],
            "live_packet": live["peer_packet_id"]}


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
