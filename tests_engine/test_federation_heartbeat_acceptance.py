import copy
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import tools.federation_heartbeat_acceptance as acceptance_status
from tools.federation_heartbeat_acceptance import (
    COMPARISON_POLICY,
    PendingReviewError,
    build_review_state,
    compare_packets,
    invocation_details,
    verify,
)


@pytest.fixture
def baseline():
    accepted = {
        "accepted_by_icarus_commit": "1" * 40,
        "peer_packet_id": "a" * 64,
        "peer_packet_blob_sha": "2" * 40,
        "peer_source_commit": "3" * 40,
    }
    packet: dict[str, object] = {
        "observed_at": "2026-12-08T18:00:00Z",
        "packet_id": accepted["peer_packet_id"],
        "source_commit": accepted["peer_source_commit"],
        "canonical_acceptance": {"status": "UNAVAILABLE"},
        "lanes": [{"name": "test", "execution_authorized": False}],
        "source_contract_blobs": {"mcp": "4" * 40},
    }
    return packet, accepted


def _verification_inputs(tmp_path, monkeypatch, *, pending=False, live_observation_offset_seconds=None):
    validator = "1" * 40
    engine = "2" * 40
    reviewed: dict[str, object] = {
        "icarus_commit": validator,
        "icarus_engine_commit": engine,
        "peer_packet_id": "a" * 64,
        "peer_packet_blob_sha": "3" * 40,
        "peer_source_commit": "4" * 40,
    }
    live: dict[str, object] = dict(reviewed)
    if pending or live_observation_offset_seconds is not None:
        live.update(peer_packet_id="b" * 64, peer_packet_blob_sha="5" * 40,
                    peer_source_commit="6" * 40)
    for receipt in (reviewed, live):
        receipt.update({
            "schema_version": "icarus-live-bilateral-federation-receipt-v1",
            "peer_packet_status": "green",
            "peer_source_commit_verified": True,
            "peer_source_commit_relation": "IDENTICAL",
            "peer_packet_fresh": True,
            "peer_packet_age_seconds": 10,
            "peer_packet_max_age_seconds": 1800,
            "peer_packet_max_future_skew_seconds": 300,
            "historical_packet_projection_verified_count": 0,
            "peer_source_contract_witness_status": "green",
            "peer_source_contract_witness_count": 3,
            "peer_source_contract_blob_witnesses_required": True,
            "peer_lane_count": 1,
            "peer_lane_contract_binding_verified_count": 1,
            "peer_lane_witness_verified_count": 1,
            "peer_lane_source_witnesses_required": True,
            "strict_event_contract": True,
            "event_records": "RESEARCH_OBSERVABILITY_ONLY",
            "execution_authorized": False,
            "production_decision_authorized": False,
        })
    acceptance = {
        "schema_version": "icarus-engine-federation-acceptance-v1",
        "validation_contract_version": 1,
        "accepted_by_icarus_commit": validator,
        "peer_packet_id": reviewed["peer_packet_id"],
        "peer_packet_blob_sha": reviewed["peer_packet_blob_sha"],
        "peer_source_commit": reviewed["peer_source_commit"],
        "peer_packet_fresh": True,
        "peer_packet_age_seconds_at_acceptance": 20,
    }
    baseline_dir = tmp_path / "baseline"
    paths = {
        "receipt": baseline_dir / acceptance_status.NATIVE_RECEIPT,
        "acceptance": baseline_dir / acceptance_status.ACCEPTANCE,
        "source": baseline_dir / acceptance_status.SOURCE,
    }
    for path in paths.values():
        path.parent.mkdir(parents=True, exist_ok=True)
    receipt_raw = json.dumps(reviewed, sort_keys=True).encode()
    acceptance_raw = json.dumps(acceptance, sort_keys=True).encode()
    paths["receipt"].write_bytes(receipt_raw)
    paths["acceptance"].write_bytes(acceptance_raw)
    paths["source"].write_text(json.dumps({
        "receipt_sha256": hashlib.sha256(receipt_raw).hexdigest(),
        "acceptance_sha256": hashlib.sha256(acceptance_raw).hexdigest(),
        "validator_commit": validator,
    }), encoding="utf-8")
    live_path = tmp_path / "live.json"
    live_path.write_text(json.dumps(live), encoding="utf-8")
    now = datetime.now(timezone.utc)
    reviewed_packet = {
        "observed_at": (now - timedelta(seconds=20)).isoformat().replace("+00:00", "Z"),
        "packet_id": reviewed["peer_packet_id"],
        "source_commit": reviewed["peer_source_commit"],
        "canonical_acceptance": {"status": "UNAVAILABLE"},
        "historical_artifacts": [],
        "lanes": [{"name": "stable", "execution_authorized": False}],
        "source_contract_blobs": {"mcp": "7" * 40},
    }
    live_packet = dict(reviewed_packet)
    live_packet.update(packet_id=live["peer_packet_id"], source_commit=live["peer_source_commit"],
                       observed_at=(now + timedelta(seconds=live_observation_offset_seconds or 0))
                       .isoformat().replace("+00:00", "Z"))
    if pending:
        live_packet["source_contract_blobs"] = {"mcp": "8" * 40}
    monkeypatch.setattr(acceptance_status, "verify_published_acceptance",
                        lambda _receipt, _path: acceptance)
    monkeypatch.setattr(acceptance_status, "ancestor", lambda *_args: None)
    monkeypatch.setattr(acceptance_status, "packet_at",
                        lambda _peer, receipt: reviewed_packet if receipt["peer_packet_id"] == reviewed["peer_packet_id"]
                        else live_packet)
    monkeypatch.setattr(acceptance_status.subprocess, "check_output",
                        lambda *_args, **_kwargs: validator)
    return live_path, baseline_dir, tmp_path / "peer"


def test_equivalent_heartbeat_and_matching_acknowledgment(baseline):
    packet, accepted = baseline
    compare_packets(packet, packet, accepted)
    next_packet: dict[str, object] = dict(
        packet, observed_at="2026-12-08T18:20:00Z", packet_id="b" * 64, source_commit="5" * 40,
    )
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
    with pytest.raises(PendingReviewError, match=field) as error:
        compare_packets(packet, changed, accepted)
    assert field in error.value.changed_sections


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
    with pytest.raises(PendingReviewError, match="lanes") as error:
        compare_packets(packet, refreshed, accepted)
    assert error.value.refreshed_evidence == []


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


def test_review_state_separates_the_published_pin_from_allowed_live_refreshes():
    reviewed = {"peer_packet_id": "a" * 64, "peer_packet_blob_sha": "b" * 40,
                "peer_source_commit": "c" * 40}
    assert build_review_state(reviewed, reviewed)["status"] == "MATCHED_PIN"

    heartbeat = dict(reviewed, peer_packet_id="d" * 64, peer_source_commit="e" * 40)
    heartbeat_state = build_review_state(reviewed, heartbeat)
    assert heartbeat_state["status"] == "EQUIVALENT_HEARTBEAT"
    assert heartbeat_state["reviewed_identity"] == {
        "packet_id": "a" * 64, "blob_sha": "b" * 40, "source_commit": "c" * 40,
    }
    assert heartbeat_state["live_identity"] == {
        "packet_id": "d" * 64, "blob_sha": "b" * 40, "source_commit": "e" * 40,
    }
    assert heartbeat_state["policy"] == COMPARISON_POLICY
    assert heartbeat_state["review_required"] is False

    refreshed_state = build_review_state(reviewed, heartbeat, ["lanes"])
    assert refreshed_state["status"] == "VERIFIED_EVIDENCE_REFRESH"
    assert refreshed_state["refreshed_evidence"] == ["lanes"]

    pending = build_review_state(reviewed, heartbeat, ["lanes"], ["source_contract_blobs"])
    assert pending["status"] == "PENDING_REVIEW"
    assert pending["review_required"] is True
    assert pending["changed_sections"] == ["source_contract_blobs"]


def test_verify_emits_the_published_pin_and_exact_live_validation_separately(tmp_path, monkeypatch):
    live_path, baseline_dir, peer = _verification_inputs(tmp_path, monkeypatch)
    report = verify(live_path, baseline_dir, peer, {
        "event": "schedule", "actor": "github-actions[bot]", "run_id": "101",
        "run_attempt": "2", "origin": "not-applicable", "head_sha": "1" * 40,
    })

    assert report["schema_version"] == acceptance_status.STATUS_SCHEMA
    assert report["comparison_policy"] == COMPARISON_POLICY
    assert report["acceptance_validation_contract_version"] == 1
    assert report["reviewed_acceptance"]["status"] == "VERIFIED_PUBLISHED"
    assert report["reviewed_acceptance"]["accepted_peer_packet_id"] == "a" * 64
    assert report["reviewed_acceptance"]["digests"]["receipt_sha256"]
    assert report["live_packet"]["integrity_status"] == "PASS"
    assert report["live_packet"]["freshness_status"] == "FRESH"
    assert report["live_packet"]["packet_id"] == "a" * 64
    observed_at = datetime.fromisoformat(report["live_packet"]["packet_observed_at"].replace("Z", "+00:00"))
    validated_at = datetime.fromisoformat(report["live_packet"]["validated_at"].replace("Z", "+00:00"))
    expected_age = (validated_at - observed_at).total_seconds()
    assert report["reviewed_acceptance"]["packet_integrity_status"] == "PASS"
    assert report["live_packet"]["age_seconds_at_receipt"] == 10
    assert report["live_packet"]["age_seconds_at_validation"] == expected_age
    assert report["live_packet"]["workflow_run_id"] == "101"
    assert report["live_packet"]["ancestry_status"] == "PASS"
    assert set(report["live_packet"]["ancestry"].values()) == {"PASS"}
    assert report["review_state"] == "MATCHED_PIN"
    assert report["workflow_run"]["classification"] == "NATIVE_SCHEDULE"
    assert report["scheduled_delivery"]["status"] == "NOT_ASSESSED_DURING_RUN"
    assert report["scheduled_delivery"]["run_id"] == "101"
    assert report["scheduled_delivery"]["event"] == "schedule"
    assert report["scheduled_delivery"]["conclusion"] is None
    assert report["scheduled_delivery"]["cadence_completeness"] == "ASSESSED_SEPARATELY_BY_ENGINE_MONITOR"
    assert report["execution_authorized"] is False


def test_verify_keeps_substantive_drift_pending_with_live_integrity_green(tmp_path, monkeypatch):
    live_path, baseline_dir, peer = _verification_inputs(tmp_path, monkeypatch, pending=True)
    report = verify(live_path, baseline_dir, peer)

    assert report["review_state"] == "PENDING_REVIEW"
    assert report["live_packet"]["integrity_status"] == "PASS"
    assert report["review_details"]["review_required"] is True
    assert report["review_details"]["changed_sections"] == ["source_contract_blobs"]


def test_missing_published_pin_is_invalid_and_remains_distinct_from_live_freshness(tmp_path, monkeypatch):
    live_path, baseline_dir, peer = _verification_inputs(tmp_path, monkeypatch)
    (baseline_dir / acceptance_status.NATIVE_RECEIPT).unlink()
    report = verify(live_path, baseline_dir, peer)

    assert report["review_state"] == "INVALID"
    assert report["reviewed_acceptance"]["status"] == "MISSING"
    assert report["live_packet"]["receipt_status"] == "PASS"
    assert report["live_packet"]["receipt_freshness_status"] == "FRESH"
    assert report["live_packet"]["freshness_status"] == "UNKNOWN"
    assert report["live_packet"]["validated_at"] is None
    assert report["live_packet"]["age_seconds_at_validation"] is None


@pytest.mark.parametrize(
    "observation_offset,expected_freshness",
    [(-1901, "STALE"), (3600, "FUTURE")],
)
def test_verify_rechecks_exact_packet_freshness_at_validation_time(
    tmp_path, monkeypatch, observation_offset, expected_freshness,
):
    live_path, baseline_dir, peer = _verification_inputs(
        tmp_path, monkeypatch, live_observation_offset_seconds=observation_offset,
    )
    report = verify(live_path, baseline_dir, peer)

    assert report["review_state"] == "INVALID"
    assert report["live_packet"]["integrity_status"] == "PASS"
    assert report["live_packet"]["receipt_freshness_status"] == "FRESH"
    assert report["live_packet"]["freshness_status"] == expected_freshness
    assert report["live_packet"]["receipt_status"] == "PASS"
    assert report["execution_authorized"] is False


@pytest.mark.parametrize(
    "metadata,expected,parent_status",
    [
        ({"event": "schedule"}, "NATIVE_SCHEDULE", "NOT_APPLICABLE"),
        ({"event": "workflow_dispatch", "origin": "manual"}, "MANUAL_DISPATCH", "NOT_APPLICABLE"),
        ({"event": "workflow_dispatch", "origin": "gate-clock", "actor": "github-actions[bot]",
          "clock_parent_run_id": "123", "clock_parent_run_attempt": "2"},
         "CLOCK_FALLBACK", "INPUT_REPORTED_NOT_VERIFIED"),
        ({"event": "workflow_dispatch", "origin": "gate-clock", "actor": "github-actions[bot]"},
         "UNKNOWN", "MISSING"),
        ({"event": "workflow_dispatch", "origin": "gate-clock", "actor": "owner",
          "clock_parent_run_id": "123", "clock_parent_run_attempt": "2"},
         "UNKNOWN", "ACTOR_MISMATCH"),
        ({"event": "push"}, "PUSH", "NOT_APPLICABLE"),
        ({"event": "pull_request"}, "PULL_REQUEST", "NOT_APPLICABLE"),
    ],
)
def test_workflow_invocation_classification_keeps_schedule_and_clock_provenance_separate(
        metadata, expected, parent_status):
    details = invocation_details(metadata)
    assert details["classification"] == expected
    assert details["clock_parent"]["linkage_status"] == parent_status
    assert details["terminal_status"] == "NOT_AVAILABLE_DURING_RUN"
    assert details["conclusion"] is None


@pytest.mark.parametrize("state", ["PENDING_REVIEW", "INVALID"])
def test_non_current_review_states_exit_nonzero_and_emit_structured_json(monkeypatch, capsys, state):
    monkeypatch.setattr(sys, "argv", ["federation_heartbeat_acceptance", "--live", "live.json",
                                      "--baseline", "baseline", "--peer", "peer"])
    monkeypatch.setattr(acceptance_status, "verify", lambda *args, **kwargs: {
        "review_state": state, "schema_version": acceptance_status.STATUS_SCHEMA,
    })
    with pytest.raises(SystemExit) as exc:
        acceptance_status.main()
    assert exc.value.code == 1
    assert json.loads(capsys.readouterr().out)["review_state"] == state


def test_workflow_preserves_check_name_and_reports_pinned_and_live_status():
    workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/live-engine-federation-gate.yml").read_text()
    assert "name: Prepare review artifact and verify canonical acceptance" in workflow
    assert "clock_parent_run_id:" in workflow
    assert "clock_parent_run_attempt:" in workflow
    assert "GITHUB_STEP_SUMMARY" in workflow
    assert "cadence completeness are assessed separately" in workflow
    assert "exit \"$validation_status\"" in workflow



@pytest.mark.parametrize("raw", ["[1]", "null", "{", '{"age": NaN}', '{"age": 1e999}'])
def test_malformed_receipt_emits_invalid_cli_report(tmp_path, monkeypatch, capsys, raw):
    path = tmp_path / "live.json"
    path.write_text(raw, encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["heartbeat", "--live", str(path),
                                      "--baseline", str(tmp_path), "--peer", str(tmp_path)])
    with pytest.raises(SystemExit) as exc:
        acceptance_status.main()
    assert exc.value.code == 1
    report = json.loads(capsys.readouterr().out)
    assert report["review_state"] == "INVALID"
    assert report["live_packet"]["receipt_status"] == "FAIL"
    assert report["live_packet"]["receipt_freshness_status"] == "UNKNOWN"


@pytest.mark.parametrize("field,value", [
    ("age_seconds", None), ("age_seconds", True), ("age_seconds", 1801),
    ("age_seconds", -301), ("max_age_seconds", 1801), ("max_age_seconds", 1800.0),
    ("max_future_skew_seconds", 301), ("max_future_skew_seconds", False),
    ("fresh", False), ("status", "red"),
])
def test_tampered_live_receipt_fails_before_comparison(tmp_path, monkeypatch, field, value):
    path, baseline_dir, peer = _verification_inputs(tmp_path, monkeypatch)
    receipt = json.loads(path.read_bytes())
    receipt["peer_packet_" + field] = value
    path.write_text(json.dumps(receipt), encoding="utf-8")
    report = verify(path, baseline_dir, peer)
    assert report["review_state"] == "INVALID"
    assert report["live_packet"]["receipt_status"] == "FAIL"
    assert report["review_details"]["failed_stage"] == "live_receipt"


def test_tampered_published_receipt_fails_digest_check(tmp_path, monkeypatch):
    path, baseline_dir, peer = _verification_inputs(tmp_path, monkeypatch)
    receipt = baseline_dir / acceptance_status.NATIVE_RECEIPT
    receipt.write_bytes(receipt.read_bytes() + b" ")
    report = verify(path, baseline_dir, peer)
    assert report["review_state"] == "INVALID"
    assert report["reviewed_acceptance"]["status"] == "INVALID"
    assert report["live_packet"]["receipt_status"] == "PASS"


def test_nonancestor_validator_fails_before_packet_comparison(tmp_path, monkeypatch):
    args = _verification_inputs(tmp_path, monkeypatch)

    def reject(repo, left, right):
        assert repo == "."
        raise ValueError("outside the validated lineage")

    monkeypatch.setattr(acceptance_status, "ancestor", reject)
    report = verify(*args)
    assert report["review_state"] == "INVALID"
    assert report["live_packet"]["ancestry"]["accepted_validator_is_ancestor_of_live_validator"] == "FAIL"


def test_reviewed_lookup_failure_preserves_live_integrity(tmp_path, monkeypatch):
    args = _verification_inputs(tmp_path, monkeypatch, pending=True)
    lookup = acceptance_status.packet_at

    def missing_history(peer, receipt):
        if receipt["peer_packet_id"] == "a" * 64:
            raise ValueError("missing historical packet")
        return lookup(peer, receipt)

    monkeypatch.setattr(acceptance_status, "packet_at", missing_history)
    report = verify(*args)
    assert report["review_state"] == "INVALID"
    assert report["live_packet"]["integrity_status"] == "PASS"
    assert report["reviewed_acceptance"]["packet_integrity_status"] == "FAIL"
    assert report["review_details"]["failed_stage"] == "reviewed_packet_integrity"


def test_invalid_ack_precedes_pending_evidence(baseline):
    packet, accepted = baseline
    changed = dict(packet, lanes=[], canonical_acceptance={"status": "VERIFIED_PRIOR_PACKET"})
    with pytest.raises(ValueError, match="acknowledgment") as exc:
        compare_packets(packet, changed, accepted)
    assert not isinstance(exc.value, PendingReviewError)


def test_overflowing_packet_timezone_is_unavailable(tmp_path, monkeypatch):
    args = _verification_inputs(tmp_path, monkeypatch)
    lookup = acceptance_status.packet_at
    monkeypatch.setattr(acceptance_status, "packet_at", lambda *a: dict(
        lookup(*a), observed_at="0001-01-01T00:00:00+01:00"))
    report = verify(*args)
    assert report["review_state"] == "INVALID"
    assert report["live_packet"]["freshness_status"] == "UNKNOWN"
    assert report["live_packet"]["age_seconds_at_validation"] is None
