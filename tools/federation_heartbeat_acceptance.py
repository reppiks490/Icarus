"""Verify the live packet against the durable, reviewed federation baseline."""
from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from icarus_engine.federation_acceptance import validate_receipt, verify_published_acceptance
from tools.federation_acceptance_review import ACCEPTANCE, NATIVE_RECEIPT, SOURCE, require, sha256

PACKET = "automation_intelligence/interrepo/latest.json"
HEARTBEAT_FIELDS = {"observed_at", "packet_id", "source_commit", "canonical_acceptance"}
STATUS_SCHEMA = "icarus-federation-live-review-status-v1"
COMPARISON_POLICY = "federation-heartbeat-compare-v1"


class PendingReviewError(ValueError):
    """The live packet is valid, but its substantive evidence is outside the allowlist."""

    def __init__(self, message, changed_sections, refreshed_evidence=()):
        super().__init__(message)
        self.changed_sections = list(changed_sections)
        self.refreshed_evidence = list(refreshed_evidence)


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


def packet_identity(receipt):
    return {
        "packet_id": receipt.get("peer_packet_id"),
        "blob_sha": receipt.get("peer_packet_blob_sha"),
        "source_commit": receipt.get("peer_source_commit"),
    }


def build_review_state(reviewed, live, refreshed=(), changed_sections=()):
    reviewed_identity = packet_identity(reviewed)
    live_identity = packet_identity(live)
    exact_match = reviewed_identity == live_identity
    if changed_sections:
        status = "PENDING_REVIEW"
    elif exact_match:
        status = "MATCHED_PIN"
    elif refreshed:
        status = "VERIFIED_EVIDENCE_REFRESH"
    else:
        status = "EQUIVALENT_HEARTBEAT"
    return {
        "status": status,
        "policy": COMPARISON_POLICY,
        "review_required": status == "PENDING_REVIEW",
        "reviewed_identity": reviewed_identity,
        "live_identity": live_identity,
        "changed_sections": sorted(changed_sections),
        "refreshed_evidence": list(refreshed),
    }


def invocation_details(metadata):
    metadata = metadata or {}
    event = metadata.get("event") or "unknown"
    origin = metadata.get("origin") or "not-applicable"
    actor = metadata.get("actor") or "unspecified"
    parent_run_id = metadata.get("clock_parent_run_id") or None
    parent_attempt = metadata.get("clock_parent_run_attempt") or None
    linked_clock_parent = (
        isinstance(parent_run_id, str) and parent_run_id.isdecimal()
        and isinstance(parent_attempt, str) and parent_attempt.isdecimal()
    )
    if event == "schedule":
        classification = "NATIVE_SCHEDULE"
    elif (event == "workflow_dispatch" and origin == "gate-clock"
          and actor == "github-actions[bot]" and linked_clock_parent):
        classification = "CLOCK_FALLBACK"
    elif event == "workflow_dispatch" and origin == "manual":
        classification = "MANUAL_DISPATCH"
    elif event == "workflow_dispatch" and origin == "gate-clock":
        classification = "UNKNOWN"
    elif event == "push":
        classification = "PUSH"
    elif event == "pull_request":
        classification = "PULL_REQUEST"
    else:
        classification = "UNKNOWN"

    if event != "workflow_dispatch" or origin != "gate-clock":
        parent_status = "NOT_APPLICABLE"
    elif actor != "github-actions[bot]":
        parent_status = "ACTOR_MISMATCH"
    elif linked_clock_parent:
        # These dispatch inputs are provenance supplied by the clock, not proof
        # that the parent completed successfully or established cadence.
        parent_status = "INPUT_REPORTED_NOT_VERIFIED"
    elif parent_run_id or parent_attempt:
        parent_status = "INCOMPLETE"
    else:
        parent_status = "MISSING"

    return {
        "classification": classification,
        "event": event,
        "actor": metadata.get("actor") or "unspecified",
        "origin": origin,
        "run_id": metadata.get("run_id") or "unspecified",
        "run_attempt": metadata.get("run_attempt") or "unspecified",
        "repository": metadata.get("repository") or "unspecified",
        "ref": metadata.get("ref") or "unspecified",
        "head_sha": metadata.get("head_sha") or "unspecified",
        "workflow_path": metadata.get("workflow_path") or "unspecified",
        "clock_parent": {
            "run_id": parent_run_id,
            "run_attempt": parent_attempt,
            "linkage_status": parent_status,
        },
        "terminal_status": "NOT_AVAILABLE_DURING_RUN",
        "conclusion": None,
        "completed_at": None,
    }


def _finite_float(value):
    number = float(value)
    require(math.isfinite(number), "non-finite receipt number")
    return number


def _freshness_status(receipt):
    age = receipt.get("peer_packet_age_seconds")
    max_age = receipt.get("peer_packet_max_age_seconds")
    future_skew = receipt.get("peer_packet_max_future_skew_seconds")
    if (type(age) not in (int, float) or type(max_age) is not int or max_age != 1800
            or type(future_skew) is not int or future_skew != 300):
        return "UNKNOWN"
    if age > max_age:
        return "STALE"
    if age < -future_skew:
        return "FUTURE"
    if receipt.get("peer_packet_fresh") is True:
        return "FRESH"
    if receipt.get("peer_packet_fresh") is False:
        return "STALE"
    return "UNKNOWN"


def _freshness_at_validation(receipt, packet, validated_at):
    observed_at = packet.get("observed_at")
    max_age = receipt.get("peer_packet_max_age_seconds")
    future_skew = receipt.get("peer_packet_max_future_skew_seconds")
    if (not isinstance(observed_at, str) or type(max_age) not in (int, float)
            or type(future_skew) not in (int, float)):
        return "UNKNOWN", None
    try:
        observed = datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
        if observed.tzinfo is None or observed.utcoffset() is None:
            return "UNKNOWN", None
        age = (validated_at - observed.astimezone(timezone.utc)).total_seconds()
    except (ValueError, OverflowError):
        return "UNKNOWN", None
    if age > max_age:
        return "STALE", age
    if age < -future_skew:
        return "FUTURE", age
    if receipt.get("peer_packet_fresh") is True:
        return "FRESH", age
    return "STALE", age


def _new_status(metadata):
    workflow = invocation_details(metadata)
    return {
        "schema_version": STATUS_SCHEMA,
        "acceptance_validation_contract_version": None,
        "comparison_policy": COMPARISON_POLICY,
        "reviewed_acceptance": {
            "status": "UNKNOWN",
            "packet_integrity_status": "UNKNOWN",
            "acceptance_schema_version": None,
            "validation_contract_version": None,
            "accepted_by_icarus_commit": None,
            "accepted_peer_packet_id": None,
            "accepted_peer_packet_blob_sha": None,
            "accepted_peer_source_commit": None,
            "peer_packet_fresh_at_acceptance": None,
            "peer_packet_age_seconds_at_acceptance": None,
            "digests": {"acceptance_sha256": None, "source_sha256": None, "receipt_sha256": None},
        },
        "live_packet": {
            "integrity_status": "UNKNOWN",
            "receipt_status": "UNKNOWN",
            "freshness_status": "UNKNOWN",
            "receipt_freshness_status": "UNKNOWN",
            "ancestry_status": "UNKNOWN",
            "packet_id": None,
            "packet_blob_sha": None,
            "source_commit": None,
            "engine_commit": None,
            "validator_commit": None,
            "packet_observed_at": None,
            "validated_at": None,
            "age_seconds_at_receipt": None,
            "age_seconds_at_validation": None,
            "max_age_seconds": None,
            "max_future_skew_seconds": None,
            "ancestry": {
                "live_validator_matches_workflow_head": "UNKNOWN",
                "accepted_validator_is_ancestor_of_live_validator": "UNKNOWN",
                "reviewed_engine_is_ancestor_of_live_engine": "UNKNOWN",
                "reviewed_source_is_ancestor_of_live_source": "UNKNOWN",
                "reviewed_source_is_ancestor_of_reviewed_engine": "UNKNOWN",
                "live_source_is_ancestor_of_live_engine": "UNKNOWN",
            },
            "workflow_run_id": None,
            "workflow_run_attempt": None,
        },
        "review_state": "INVALID",
        "review_details": {
            "policy": COMPARISON_POLICY,
            "review_required": False,
            "changed_sections": [],
            "refreshed_evidence": [],
            "reviewed_identity": None,
            "live_identity": None,
            "reason": None,
            "failed_stage": None,
        },
        "workflow_run": workflow,
        "scheduled_delivery": {
            "status": "NOT_ASSESSED_DURING_RUN",
            "classification": workflow["classification"],
            "event": workflow["event"],
            "actor": workflow["actor"],
            "origin": workflow["origin"],
            "run_id": workflow["run_id"],
            "run_attempt": workflow["run_attempt"],
            "repository": workflow["repository"],
            "ref": workflow["ref"],
            "head_sha": workflow["head_sha"],
            "workflow_path": workflow["workflow_path"],
            "clock_parent": workflow["clock_parent"],
            "terminal_status": workflow["terminal_status"],
            "conclusion": workflow["conclusion"],
            "completed_at": workflow["completed_at"],
            "cadence_completeness": "ASSESSED_SEPARATELY_BY_ENGINE_MONITOR",
        },
        "execution_authorized": False,
        "production_decision_authorized": False,
    }


def compare_packets(reviewed, live, acceptance, *, projections_verified=False):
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
    previous = without(reviewed, HEARTBEAT_FIELDS)
    current = without(live, HEARTBEAT_FIELDS)
    refreshed = []
    for field, projection in (("lanes", durable_lane), ("historical_artifacts", collection_snapshot)):
        reviewed_rows, live_rows = previous.get(field), current.get(field)
        if json.dumps(reviewed_rows, sort_keys=True) == json.dumps(live_rows, sort_keys=True):
            continue
        if field == "historical_artifacts":
            require(projections_verified, "live historical collection projections are not fully verified")
        if not isinstance(reviewed_rows, list) or not isinstance(live_rows, list):
            raise PendingReviewError(f"peer evidence changed and requires review: {field}", [field], refreshed)
        if len(reviewed_rows) != len(live_rows):
            raise PendingReviewError(f"peer evidence changed and requires review: {field}", [field], refreshed)
        projected_reviewed, projected_live = [], []
        for old, new in zip(reviewed_rows, live_rows):
            if not isinstance(old, dict) or not isinstance(new, dict) or old.keys() != new.keys():
                raise PendingReviewError(f"peer evidence changed and requires review: {field}", [field], refreshed)
            projected_reviewed.append(projection(old))
            projected_live.append(projection(new))
        previous[field] = projected_reviewed
        current[field] = projected_live
        if json.dumps(projected_reviewed, sort_keys=True) == json.dumps(projected_live, sort_keys=True):
            refreshed.append(field)
    # Canonical JSON preserves distinctions such as a boolean changing to an integer.
    changed = sorted(key for key in previous.keys() | current.keys()
                     if key not in previous or key not in current or
                     json.dumps(previous[key], sort_keys=True) != json.dumps(current[key], sort_keys=True))
    if changed:
        raise PendingReviewError("peer evidence changed and requires review: " + ", ".join(changed),
                                 changed, refreshed)
    return refreshed


def verify(live_path, baseline, peer, metadata=None):
    report = _new_status(metadata)
    stage = "live_receipt"
    live = reviewed = None
    try:
        live = json.loads(live_path.read_bytes(), parse_float=_finite_float, parse_constant=_finite_float)
        require(isinstance(live, dict), "live receipt must be a JSON object")
        live_view = report["live_packet"]
        live_view.update({
            "packet_id": live.get("peer_packet_id"),
            "packet_blob_sha": live.get("peer_packet_blob_sha"),
            "source_commit": live.get("peer_source_commit"),
            "engine_commit": live.get("icarus_engine_commit"),
            "validator_commit": live.get("icarus_commit"),
            "age_seconds_at_receipt": live.get("peer_packet_age_seconds"),
            "max_age_seconds": live.get("peer_packet_max_age_seconds"),
            "max_future_skew_seconds": live.get("peer_packet_max_future_skew_seconds"),
            "workflow_run_id": report["workflow_run"]["run_id"],
            "workflow_run_attempt": report["workflow_run"]["run_attempt"],
        })
        live_view["receipt_freshness_status"] = _freshness_status(live)
        validate_receipt(live)
        require(live_view["receipt_freshness_status"] == "FRESH",
                "receipt age or freshness policy is invalid")
        live_view["receipt_status"] = "PASS"

        stage = "reviewed_acceptance"
        reviewed_raw = (baseline / NATIVE_RECEIPT).read_bytes()
        canonical = baseline / ACCEPTANCE
        canonical_raw = canonical.read_bytes()
        source_raw = (baseline / SOURCE).read_bytes()
        source = json.loads(source_raw)
        reviewed = json.loads(reviewed_raw)
        require(source["receipt_sha256"] == sha256(reviewed_raw) and
                source["acceptance_sha256"] == sha256(canonical_raw), "reviewed files do not match their digests")
        acceptance = verify_published_acceptance(reviewed, canonical)
        require(source["validator_commit"] == reviewed["icarus_commit"] == acceptance["accepted_by_icarus_commit"],
                "reviewed validator revision differs from source")
        report["acceptance_validation_contract_version"] = acceptance.get("validation_contract_version")
        report["reviewed_acceptance"] = {
            "status": "VERIFIED_PUBLISHED",
            "packet_integrity_status": "UNKNOWN",
            "acceptance_schema_version": acceptance.get("schema_version"),
            "validation_contract_version": acceptance.get("validation_contract_version"),
            "accepted_by_icarus_commit": acceptance.get("accepted_by_icarus_commit"),
            "accepted_peer_packet_id": acceptance.get("peer_packet_id"),
            "accepted_peer_packet_blob_sha": acceptance.get("peer_packet_blob_sha"),
            "accepted_peer_source_commit": acceptance.get("peer_source_commit"),
            "peer_packet_fresh_at_acceptance": acceptance.get("peer_packet_fresh"),
            "peer_packet_age_seconds_at_acceptance": acceptance.get("peer_packet_age_seconds_at_acceptance"),
            "digests": {
                "acceptance_sha256": sha256(canonical_raw),
                "source_sha256": sha256(source_raw),
                "receipt_sha256": sha256(reviewed_raw),
            },
        }

        stage = "current_head_lookup"
        current = subprocess.check_output(["git", "rev-parse", "HEAD"], encoding="utf-8").strip()
        stage = "live_validator_identity"
        if live["icarus_commit"] != current:
            raise ValueError("live receipt belongs to a different validator revision")
        live_view["ancestry"]["live_validator_matches_workflow_head"] = "PASS"

        stage = "accepted_validator_ancestry"
        ancestor(".", acceptance["accepted_by_icarus_commit"], current)
        live_view["ancestry"]["accepted_validator_is_ancestor_of_live_validator"] = "PASS"

        stage = "reviewed_engine_ancestry"
        ancestor(peer, reviewed["icarus_engine_commit"], live["icarus_engine_commit"])
        live_view["ancestry"]["reviewed_engine_is_ancestor_of_live_engine"] = "PASS"
        stage = "reviewed_source_ancestry"
        ancestor(peer, reviewed["peer_source_commit"], live["peer_source_commit"])
        live_view["ancestry"]["reviewed_source_is_ancestor_of_live_source"] = "PASS"
        stage = "reviewed_source_engine_ancestry"
        ancestor(peer, reviewed["peer_source_commit"], reviewed["icarus_engine_commit"])
        live_view["ancestry"]["reviewed_source_is_ancestor_of_reviewed_engine"] = "PASS"
        stage = "live_source_engine_ancestry"
        ancestor(peer, live["peer_source_commit"], live["icarus_engine_commit"])
        live_view["ancestry"]["live_source_is_ancestor_of_live_engine"] = "PASS"
        live_view["ancestry_status"] = "PASS"

        stage = "live_packet_integrity"
        packet = packet_at(peer, live)
        live_view["packet_observed_at"] = packet.get("observed_at")
        live_view["integrity_status"] = "PASS"
        validated_at = datetime.now(timezone.utc)
        live_view["validated_at"] = validated_at.isoformat().replace("+00:00", "Z")
        live_view["freshness_status"], live_view["age_seconds_at_validation"] = (
            _freshness_at_validation(live, packet, validated_at)
        )
        stage = "live_packet_freshness"
        require(live_view["freshness_status"] == "FRESH",
                "live packet freshness is stale, future-dated, or unverified at comparison time")

        stage = "reviewed_packet_integrity"
        reviewed_packet = packet_at(peer, reviewed)
        report["reviewed_acceptance"]["packet_integrity_status"] = "PASS"

        stage = "packet_comparison"
        count = live.get("historical_packet_projection_verified_count")
        refreshed = compare_packets(reviewed_packet, packet, acceptance,
                                    projections_verified=(type(count) is int
                                                          and count == len(packet["historical_artifacts"])))
        details = build_review_state(reviewed, live, refreshed)
        report["review_state"] = details["status"]
        report["review_details"] = details
    except PendingReviewError as exc:
        report["live_packet"]["integrity_status"] = "PASS"
        report["live_packet"]["ancestry_status"] = "PASS"
        details = build_review_state(reviewed or {}, live or {}, exc.refreshed_evidence,
                                     exc.changed_sections)
        details["reason"] = str(exc)
        report["review_state"] = "PENDING_REVIEW"
        report["review_details"] = details
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError,
            subprocess.CalledProcessError) as exc:
        report["review_state"] = "INVALID"
        report["review_details"].update({"reason": str(exc), "failed_stage": stage})
        if stage == "live_receipt":
            report["live_packet"]["receipt_status"] = "FAIL"
        elif stage == "reviewed_packet_integrity":
            report["reviewed_acceptance"]["packet_integrity_status"] = "FAIL"
        elif stage == "reviewed_acceptance":
            report["reviewed_acceptance"]["status"] = (
                "MISSING" if isinstance(exc, FileNotFoundError) else "INVALID"
            )
        elif stage in {
            "live_validator_identity", "accepted_validator_ancestry", "reviewed_engine_ancestry",
            "reviewed_source_ancestry", "reviewed_source_engine_ancestry", "live_source_engine_ancestry",
        }:
            report["live_packet"]["integrity_status"] = "FAIL"
            report["live_packet"]["ancestry_status"] = "FAIL"
            failed_edge = {
                "live_validator_identity": "live_validator_matches_workflow_head",
                "accepted_validator_ancestry": "accepted_validator_is_ancestor_of_live_validator",
                "reviewed_engine_ancestry": "reviewed_engine_is_ancestor_of_live_engine",
                "reviewed_source_ancestry": "reviewed_source_is_ancestor_of_live_source",
                "reviewed_source_engine_ancestry": "reviewed_source_is_ancestor_of_reviewed_engine",
                "live_source_engine_ancestry": "live_source_is_ancestor_of_live_engine",
            }[stage]
            report["live_packet"]["ancestry"][failed_edge] = "FAIL"
        elif stage == "current_head_lookup":
            report["live_packet"]["integrity_status"] = "FAIL"
        elif stage == "live_packet_integrity":
            report["live_packet"]["integrity_status"] = "FAIL"
        elif stage == "live_packet_freshness":
            report["live_packet"]["integrity_status"] = "PASS"
        elif stage == "packet_comparison":
            report["live_packet"]["integrity_status"] = "PASS"
            report["review_details"]["comparison_status"] = "FAIL"
        if reviewed is not None and report["reviewed_acceptance"]["status"] == "UNKNOWN":
            report["reviewed_acceptance"]["status"] = "VERIFIED_PUBLISHED"
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--peer", type=Path, required=True)
    parser.add_argument("--workflow-event", default="unknown")
    parser.add_argument("--workflow-actor", default="unspecified")
    parser.add_argument("--workflow-run-id", default="unspecified")
    parser.add_argument("--workflow-run-attempt", default="unspecified")
    parser.add_argument("--workflow-repository", default="unspecified")
    parser.add_argument("--workflow-ref", default="unspecified")
    parser.add_argument("--workflow-head-sha", default="unspecified")
    parser.add_argument("--workflow-path", default="unspecified")
    parser.add_argument("--dispatch-origin", default="not-applicable")
    parser.add_argument("--clock-parent-run-id")
    parser.add_argument("--clock-parent-run-attempt")
    args = parser.parse_args()
    report = verify(args.live, args.baseline, args.peer, {
        "event": args.workflow_event,
        "actor": args.workflow_actor,
        "run_id": args.workflow_run_id,
        "run_attempt": args.workflow_run_attempt,
        "repository": args.workflow_repository,
        "ref": args.workflow_ref,
        "head_sha": args.workflow_head_sha,
        "workflow_path": args.workflow_path,
        "origin": args.dispatch_origin,
        "clock_parent_run_id": args.clock_parent_run_id,
        "clock_parent_run_attempt": args.clock_parent_run_attempt,
    })
    print(json.dumps(report, sort_keys=True))
    if report["review_state"] in {"PENDING_REVIEW", "INVALID"}:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
