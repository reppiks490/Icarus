"""Tests for the read-only integration audit of the local coordination mirror."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from icarus_control.integration_audit import (
    audit,
    build_index,
    compile_reservations,
    find_conflicts,
    load_mirror,
    main,
    role_receipts,
    validate_mirror,
)

NOW = datetime(2026, 12, 1, 19, 0, tzinfo=timezone.utc)
REPO = "reppiks490/Icarus"


def _write(root: Path, relative: str, doc: dict) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return path


def _session(
    root: Path,
    session_id: str,
    *,
    goal: str = "INTEGRATION worker 4 of 4: audit handoffs",
    started: str = "2026-12-01T18:00:00Z",
    stale_after: int = 240,
) -> Path:
    return _write(root, f"sessions/{session_id}.json", {
        "schema_version": "icarus-coordination-session-v2",
        "session_id": session_id,
        "actor": "Buffy (Freebuff)",
        "model_family": "freebuff",
        "goal": goal,
        "home_repo": REPO,
        "branch": f"freebuff/{session_id}",
        "pr": None,
        "started_at_utc": started,
        "stale_after_minutes": stale_after,
        "capabilities": ["github"],
        "initial_dependencies": [],
    })


def _event(
    root: Path,
    session_id: str,
    event_id: str,
    event_type: str,
    at: str,
    *,
    paths: list[str] | None = None,
    targets: list[dict] | None = None,
    coordination_mode: str = "independent",
    cooperates_with: list[str] | None = None,
    summary: str = "recorded",
    evidence: list[str] | None = None,
) -> Path:
    doc = {
        "schema_version": "icarus-coordination-event-v2",
        "event_id": event_id,
        "session_id": session_id,
        "at_utc": at,
        "type": event_type,
        "phase": "test-phase",
        "summary": summary,
        "repos": [REPO],
        "paths": paths if paths is not None else [t["path"] for t in targets or []],
        "dependencies": [],
        "evidence": ["focused checks passed"] if evidence is None else evidence,
        "next_action": "continue",
        "coordination_mode": coordination_mode,
        "cooperates_with": cooperates_with or [],
    }
    if targets is not None:
        doc["targets"] = targets
    return _write(root, f"events/2026/12/01/{session_id}/{event_id}.json", doc)


def _summary(root: Path, session_id: str, *, result: str = "complete", completed="2026-12-01T18:30:00Z") -> Path:
    return _write(root, f"summaries/{session_id}.json", {
        "schema_version": "icarus-coordination-summary-v2",
        "session_id": session_id,
        "completed_at_utc": completed,
        "result": result,
        "branch": f"freebuff/{session_id}",
        "goal_result": "audited",
        "evidence": ["178 passed: tests_engine/test_discovery_registry_*.py"],
        "execution_authorized": False,
    })


def _target(path: str, repo: str = REPO) -> dict:
    return {"repo": repo, "path": path}


def test_valid_mirror_is_compatible(tmp_path: Path) -> None:
    _session(tmp_path, "freebuff-20261201-integration-worker-4")
    _event(tmp_path, "freebuff-20261201-integration-worker-4", "20261201T180500Z-claim", "CLAIM",
           "2026-12-01T18:05:00Z", targets=[_target("docs/integration/")])
    _event(tmp_path, "freebuff-20261201-integration-worker-4", "20261201T183000Z-complete", "COMPLETE",
           "2026-12-01T18:30:00Z")
    _summary(tmp_path, "freebuff-20261201-integration-worker-4")

    loaded = load_mirror(tmp_path)
    assert loaded["counts"] == {"sessions": 1, "events": 2, "summaries": 1, "parse_errors": 0}
    assert validate_mirror(loaded) == []


def test_unknown_session_schema_is_rejected(tmp_path: Path) -> None:
    _session(tmp_path, "freebuff-20261201-integration-worker-4")
    path = tmp_path / "sessions/freebuff-20261201-integration-worker-4.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["schema_version"] = "icarus-coordination-session-v1"
    path.write_text(json.dumps(doc), encoding="utf-8")

    errors = validate_mirror(load_mirror(tmp_path))
    assert any("unsupported session schema" in error for error in errors)


def test_session_filename_must_match_id(tmp_path: Path) -> None:
    _session(tmp_path, "freebuff-20261201-integration-worker-4")
    path = tmp_path / "sessions/freebuff-20261201-integration-worker-4.json"
    path.rename(tmp_path / "sessions/renamed.json")

    loaded = load_mirror(tmp_path)
    assert any("filename/id mismatch" in error for error in validate_mirror(loaded))


def test_unsafe_coordination_path_is_rejected(tmp_path: Path) -> None:
    _session(tmp_path, "freebuff-20261201-integration-worker-4")
    _event(tmp_path, "freebuff-20261201-integration-worker-4", "20261201T180500Z-claim", "CLAIM",
           "2026-12-01T18:05:00Z", paths=["../escape.py"])

    errors = validate_mirror(load_mirror(tmp_path))
    assert any("not a relative coordination path" in error for error in errors)


def test_target_repository_must_be_declared(tmp_path: Path) -> None:
    _session(tmp_path, "freebuff-20261201-integration-worker-4")
    _event(tmp_path, "freebuff-20261201-integration-worker-4", "20261201T180500Z-claim", "CLAIM",
           "2026-12-01T18:05:00Z", targets=[_target("icarus_engine/x.py", repo="other/repo")])

    errors = validate_mirror(load_mirror(tmp_path))
    assert any("not declared in repos" in error for error in errors)


def test_duplicate_event_id_is_rejected(tmp_path: Path) -> None:
    _session(tmp_path, "freebuff-20261201-integration-worker-4")
    original = _event(tmp_path, "freebuff-20261201-integration-worker-4", "20261201T180500Z-claim",
                      "CLAIM", "2026-12-01T18:05:00Z", targets=[_target("docs/")])
    duplicate = tmp_path / "events/2026/12/02/copy/20261201T180500Z-claim.json"
    duplicate.parent.mkdir(parents=True, exist_ok=True)
    duplicate.write_text(original.read_text(encoding="utf-8"), encoding="utf-8")

    errors = validate_mirror(load_mirror(tmp_path))
    assert any("duplicate event_id" in error for error in errors)


def test_duplicate_json_keys_are_rejected(tmp_path: Path) -> None:
    _session(tmp_path, "freebuff-20261201-integration-worker-4")
    path = tmp_path / "events/2026/12/01/freebuff-20261201-integration-worker-4/bad.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        '{"schema_version": "icarus-coordination-event-v2", "event_id": "a", "event_id": "b"}',
        encoding="utf-8",
    )

    loaded = load_mirror(tmp_path)
    assert loaded["counts"]["parse_errors"] == 1
    assert any("duplicate JSON object key" in error for error in validate_mirror(loaded))


def test_terminal_orphan_event_is_allowed_only_with_complete(tmp_path: Path) -> None:
    _event(tmp_path, "freebuff-20261201-pruned-worker", "20261201T180000Z-complete", "COMPLETE",
           "2026-12-01T18:00:00Z")
    assert validate_mirror(load_mirror(tmp_path)) == []

    other = tmp_path / "other"
    _event(other, "freebuff-20261201-pruned-worker", "20261201T180000Z-waiting", "WAITING",
           "2026-12-01T18:00:00Z")
    errors = validate_mirror(load_mirror(other))
    assert any("has no COMPLETE record" in error for error in errors)


def test_latest_targets_replace_and_release_clears(tmp_path: Path) -> None:
    sid = "freebuff-20261201-integration-worker-4"
    _session(tmp_path, sid)
    _event(tmp_path, sid, "20261201T180500Z-claim", "CLAIM", "2026-12-01T18:05:00Z",
           targets=[_target("docs/integration/")])
    _event(tmp_path, sid, "20261201T180600Z-update", "UPDATE", "2026-12-01T18:06:00Z",
           targets=[_target("coordination/bus/")])
    rows = compile_reservations(load_mirror(tmp_path), NOW)
    assert rows[0]["reserved_targets"] == [_target("coordination/bus/")]

    _event(tmp_path, sid, "20261201T180700Z-release", "RELEASE", "2026-12-01T18:07:00Z")
    rows = compile_reservations(load_mirror(tmp_path), NOW)
    assert rows[0]["reserved_targets"] == []


def test_complete_clears_reservations(tmp_path: Path) -> None:
    sid = "freebuff-20261201-integration-worker-4"
    _session(tmp_path, sid)
    _event(tmp_path, sid, "20261201T180500Z-claim", "CLAIM", "2026-12-01T18:05:00Z",
           targets=[_target("docs/integration/")])
    _event(tmp_path, sid, "20261201T180900Z-complete", "COMPLETE", "2026-12-01T18:09:00Z")
    rows = compile_reservations(load_mirror(tmp_path), NOW)
    assert rows[0]["status"] == "complete"
    assert rows[0]["reserved_targets"] == []


def test_ancestor_directory_reservation_conflicts(tmp_path: Path) -> None:
    _session(tmp_path, "freebuff-20261201-integration-worker-4")
    _session(tmp_path, "freebuff-20261201-science-worker-2")
    _event(tmp_path, "freebuff-20261201-integration-worker-4", "20261201T180500Z-claim", "CLAIM",
           "2026-12-01T18:05:00Z", targets=[_target("docs/")])
    _event(tmp_path, "freebuff-20261201-science-worker-2", "20261201T180500Z-claim", "CLAIM",
           "2026-12-01T18:05:00Z", targets=[_target("docs/audits/")])

    rows = compile_reservations(load_mirror(tmp_path), NOW)
    conflicts = find_conflicts(rows)
    assert len(conflicts) == 1
    assert conflicts[0]["path_pairs"] == [["docs/", "docs/audits/"]]


def test_sibling_paths_and_cross_repository_targets_do_not_conflict(tmp_path: Path) -> None:
    _session(tmp_path, "freebuff-20261201-integration-worker-4")
    _session(tmp_path, "freebuff-20261201-science-worker-2")
    _event(tmp_path, "freebuff-20261201-integration-worker-4", "20261201T180500Z-claim", "CLAIM",
           "2026-12-01T18:05:00Z", targets=[_target("docs/integration/")])
    _event(tmp_path, "freebuff-20261201-science-worker-2", "20261201T180500Z-claim", "CLAIM",
           "2026-12-01T18:05:00Z", targets=[_target("docs/audits/")])

    assert find_conflicts(compile_reservations(load_mirror(tmp_path), NOW)) == []

    other = tmp_path / "cross_repo"
    _session(other, "freebuff-20261201-integration-worker-4")
    _session(other, "freebuff-20261201-science-worker-2")
    doc = {
        "schema_version": "icarus-coordination-event-v2",
        "event_id": "20261201T180500Z-claim",
        "session_id": "freebuff-20261201-science-worker-2",
        "at_utc": "2026-12-01T18:05:00Z",
        "type": "CLAIM",
        "phase": "test-phase",
        "summary": "recorded",
        "repos": [REPO, "reppiks490/Icarus-engine"],
        "paths": ["docs/integration/"],
        "targets": [_target("docs/integration/", repo="reppiks490/Icarus-engine")],
        "dependencies": [],
        "evidence": [],
        "coordination_mode": "independent",
        "cooperates_with": [],
    }
    _event(other, "freebuff-20261201-integration-worker-4", "20261201T180500Z-claim", "CLAIM",
           "2026-12-01T18:05:00Z", targets=[_target("docs/integration/")])
    _write(other, f"events/2026/12/01/freebuff-20261201-science-worker-2/20261201T180500Z-claim.json", doc)
    assert find_conflicts(compile_reservations(load_mirror(other), NOW)) == []


def test_mutual_cooperation_suppresses_conflict(tmp_path: Path) -> None:
    left = "freebuff-20261201-integration-worker-4"
    right = "freebuff-20261201-science-worker-2"
    _session(tmp_path, left)
    _session(tmp_path, right)
    _event(tmp_path, left, "20261201T180500Z-claim", "CLAIM", "2026-12-01T18:05:00Z",
           targets=[_target("docs/integration/")],
           coordination_mode="cooperate", cooperates_with=[right])
    _event(tmp_path, right, "20261201T180500Z-claim", "CLAIM", "2026-12-01T18:05:00Z",
           targets=[_target("docs/integration/")],
           coordination_mode="cooperate", cooperates_with=[left])

    assert find_conflicts(compile_reservations(load_mirror(tmp_path), NOW)) == []

    _event(tmp_path, right, "20261201T180600Z-update", "UPDATE", "2026-12-01T18:06:00Z",
           targets=[_target("docs/integration/")], coordination_mode="independent")
    assert len(find_conflicts(compile_reservations(load_mirror(tmp_path), NOW))) == 1


def test_stale_session_reserves_nothing(tmp_path: Path) -> None:
    sid = "freebuff-20261201-integration-worker-4"
    _session(tmp_path, sid, stale_after=30)
    _event(tmp_path, sid, "20261201T180500Z-claim", "CLAIM", "2026-12-01T18:05:00Z",
           targets=[_target("docs/integration/")])

    rows = compile_reservations(load_mirror(tmp_path), NOW)
    assert rows[0]["stale"] is True
    assert rows[0]["reserved_targets"] == []
    assert find_conflicts(rows) == []


def test_role_receipts_distinguish_recorded_and_absent_roles(tmp_path: Path) -> None:
    data = "freebuff-20261201-data-worker-1"
    _session(tmp_path, data, goal="DATA worker 1 of 4: provider readiness audit")
    _event(tmp_path, data, "20261201T180500Z-claim", "CLAIM", "2026-12-01T18:05:00Z",
           targets=[_target("icarus_engine/discovery_registry/")])
    _summary(tmp_path, data)

    roles = role_receipts(load_mirror(tmp_path))
    assert roles["DATA"]["status"] == "TERMINAL"
    assert roles["DATA"]["result"] == "complete"
    assert any("178 passed" in entry for entry in roles["DATA"]["evidence"])
    assert roles["SCIENCE"]["status"] == "ABSENT"
    assert roles["SCIENCE"]["evidence"] == []


def test_audit_packet_is_deterministic_and_never_authorizes(tmp_path: Path) -> None:
    _session(tmp_path, "freebuff-20261201-integration-worker-4")
    _event(tmp_path, "freebuff-20261201-integration-worker-4", "20261201T180500Z-claim", "CLAIM",
           "2026-12-01T18:05:00Z", targets=[_target("docs/integration/")])

    first = audit(tmp_path, now=NOW, reproduction=[{
        "claim": "DATA worker verification",
        "command": "pytest tests_engine/test_discovery_registry_*.py",
        "exit_code": 0,
        "passed": 178,
        "expected_passed": 178,
        "matches": True,
    }])
    second = audit(tmp_path, now=NOW, reproduction=[{
        "claim": "DATA worker verification",
        "command": "pytest tests_engine/test_discovery_registry_*.py",
        "exit_code": 0,
        "passed": 178,
        "expected_passed": 178,
        "matches": True,
    }])

    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)
    assert first["execution_authorized"] is False
    assert first["compatibility"]["status"] == "VALID"
    assert first["conflicts"]["status"] == "CLEAR"
    assert first["role_gaps"] == ["DATA", "SCIENCE", "RELIABILITY"]
    assert first["packet_digest"].startswith("sha256:")
    assert first["reproduction_failures"] == []


def test_empty_mirror_is_not_a_compatible_pass(tmp_path: Path) -> None:
    packet = audit(tmp_path, now=NOW)
    assert packet["compatibility"]["status"] == "EMPTY"
    assert main(["validate", "--mirror", str(tmp_path)]) == 1


def test_reproduction_failure_is_surfaced(tmp_path: Path) -> None:
    _session(tmp_path, "freebuff-20261201-integration-worker-4")
    packet = audit(tmp_path, now=NOW, reproduction=[{
        "claim": "claimed verification",
        "command": "pytest tests_engine/test_discovery_registry_*.py",
        "exit_code": 1,
        "passed": 136,
        "expected_passed": 178,
        "matches": False,
    }])
    assert len(packet["reproduction_failures"]) == 1


def test_cli_report_writes_packet(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _session(tmp_path, "freebuff-20261201-integration-worker-4")
    _event(tmp_path, "freebuff-20261201-integration-worker-4", "20261201T180500Z-claim", "CLAIM",
           "2026-12-01T18:05:00Z", targets=[_target("docs/integration/")])
    out = tmp_path / "packet.json"

    code = main([
        "report", "--mirror", str(tmp_path), "--now", "2026-12-01T19:00:00Z",
        "--out", str(out), "--format", "json",
    ])

    assert code == 0
    packet = json.loads(out.read_text(encoding="utf-8"))
    assert packet["schema_version"] == "icarus-integration-audit-v1"
    assert packet["mirror"]["counts"]["sessions"] == 1
    assert "execution_authorized" in capsys.readouterr().out


def test_index_covers_every_session_and_record(tmp_path: Path) -> None:
    _session(tmp_path, "freebuff-20261201-integration-worker-4")
    _session(tmp_path, "freebuff-20261201-data-worker-1", goal="DATA worker 1 of 4")
    _event(tmp_path, "freebuff-20261201-integration-worker-4", "20261201T180500Z-claim", "CLAIM",
           "2026-12-01T18:05:00Z", targets=[_target("docs/integration/")])
    _event(tmp_path, "freebuff-20261201-data-worker-1", "20261201T180600Z-claim", "CLAIM",
           "2026-12-01T18:06:00Z", targets=[_target("icarus_engine/discovery_registry/")])
    _summary(tmp_path, "freebuff-20261201-data-worker-1")

    index = build_index(tmp_path)
    assert index["schema_version"] == "icarus-coordination-index-v2"
    assert [entry["session_id"] for entry in index["sessions"]] == [
        "freebuff-20261201-data-worker-1",
        "freebuff-20261201-integration-worker-4",
    ]
    assert index["sessions"][0]["summary_record"] is not None
    assert index["sessions"][1]["summary_record"] is None
    listed = {entry["session_record"] for entry in index["sessions"]}
    listed |= {entry["summary_record"] for entry in index["sessions"] if entry["summary_record"]}
    listed |= set(index["events"])
    actual = {path.relative_to(tmp_path).as_posix() for path in tmp_path.rglob("*.json")}
    assert listed == actual


def test_outbox_layout_lane_is_read_and_terminal_without_a_summary(tmp_path: Path) -> None:
    lane = tmp_path / "outbox" / "reliability-ultra-3"
    _write(lane, "session.json", {
        "schema_version": "icarus-coordination-session-v2",
        "session_id": "freebuff-20261201-reliability-ultra3",
        "actor": "Buffy (Codebuff)",
        "model_family": "codebuff",
        "goal": "RELIABILITY worker 3 of 4: ingress bounds and push egress",
        "home_repo": REPO,
        "branch": "freebuff/reliability",
        "started_at_utc": "2026-12-01T18:20:00Z",
        "stale_after_minutes": 120,
        "capabilities": ["github"],
        "initial_dependencies": [],
    })
    _write(lane, "events/20261201T190500Z-complete.json", {
        "schema_version": "icarus-coordination-event-v2",
        "event_id": "20261201T190500Z-complete",
        "session_id": "freebuff-20261201-reliability-ultra3",
        "at_utc": "2026-12-01T19:05:00Z",
        "type": "COMPLETE",
        "phase": "reliability-audit",
        "summary": "nine gaps repaired with fail-closed regressions",
        "repos": [REPO],
        "paths": [],
        "targets": [_target("icarus_engine/bounded_http.py")],
        "dependencies": [],
        "evidence": ["22 new tests pass"],
        "next_action": "lead relays",
        "coordination_mode": "independent",
        "cooperates_with": [],
    })

    loaded = load_mirror(tmp_path / "outbox")
    assert loaded["counts"] == {"sessions": 1, "events": 1, "summaries": 0, "parse_errors": 0}
    assert validate_mirror(loaded) == []
    roles = role_receipts(loaded)
    assert roles["RELIABILITY"]["status"] == "TERMINAL"
    assert roles["RELIABILITY"]["result"] == "complete"
    assert roles["RELIABILITY"]["handoffs"] == []
    assert audit(tmp_path / "outbox", now=NOW)["compatibility"]["status"] == "VALID"


def test_completion_followed_by_handoffs_still_ends_the_lane(tmp_path: Path) -> None:
    sid = "freebuff-20261201-reliability-ultra3"
    _session(tmp_path, sid, goal="RELIABILITY worker 3 of 4: ingress bounds")
    _event(tmp_path, sid, "20261201T190500Z-complete", "COMPLETE", "2026-12-01T19:05:00Z",
           targets=[_target("icarus_engine/bounded_http.py")])
    _event(tmp_path, sid, "20261201T190800Z-handoff", "HANDOFF", "2026-12-01T19:08:00Z",
           targets=[_target("icarus_engine/phone_access_proxy.py")])

    roles = role_receipts(load_mirror(tmp_path))
    assert roles["RELIABILITY"]["status"] == "TERMINAL"
    assert len(roles["RELIABILITY"]["handoffs"]) == 1

    _event(tmp_path, sid, "20261201T191000Z-reclaim", "CLAIM", "2026-12-01T19:10:00Z",
           targets=[_target("icarus_engine/bounded_http.py")])
    roles = role_receipts(load_mirror(tmp_path))
    assert roles["RELIABILITY"]["status"] == "OPEN"


def test_subsecond_timestamps_order_chronologically(tmp_path: Path) -> None:
    sid = "freebuff-20261201-integration-worker-4"
    _session(tmp_path, sid)
    _event(tmp_path, sid, "20261201T180500Z-claim", "CLAIM", "2026-12-01T18:05:00Z",
           targets=[_target("docs/older/")])
    _event(tmp_path, sid, "20261201T180500Z-update", "UPDATE", "2026-12-01T18:05:00.500Z",
           targets=[_target("docs/newer/")])

    rows = compile_reservations(load_mirror(tmp_path), NOW)
    assert rows[0]["latest_type"] == "UPDATE"
    assert rows[0]["reserved_targets"] == [_target("docs/newer/")]


def test_reproduction_verdict_is_derived_from_counts(tmp_path: Path) -> None:
    _session(tmp_path, "freebuff-20261201-integration-worker-4")
    packet = audit(tmp_path, now=NOW, reproduction=[{
        "claim": "self-attested claim",
        "command": "pytest",
        "exit_code": 0,
        "passed": 136,
        "expected_passed": 178,
        "matches": True,
    }])
    assert packet["reproduction"][0]["derived_matches"] is False
    assert len(packet["reproduction_failures"]) == 1


def test_events_without_a_session_are_unreadable_not_valid(tmp_path: Path) -> None:
    _event(tmp_path, "freebuff-20261201-pruned-worker", "20261201T180000Z-complete", "COMPLETE",
           "2026-12-01T18:00:00Z")

    packet = audit(tmp_path, now=NOW)
    assert packet["compatibility"]["status"] == "UNREADABLE"
    assert main(["validate", "--mirror", str(tmp_path)]) == 1


def test_lifetime_overlap_survives_terminal_completion(tmp_path: Path) -> None:
    left = "freebuff-20261201-integration-worker-4"
    right = "freebuff-20261201-data-worker-1"
    _session(tmp_path, left)
    _session(tmp_path, right, goal="DATA worker 1 of 4")
    _event(tmp_path, left, "20261201T180500Z-claim", "CLAIM", "2026-12-01T18:05:00Z",
           targets=[_target("docs/")])
    _event(tmp_path, right, "20261201T180600Z-claim", "CLAIM", "2026-12-01T18:06:00Z",
           targets=[_target("docs/audits/")])
    _event(tmp_path, left, "20261201T180900Z-complete", "COMPLETE", "2026-12-01T18:09:00Z")
    _event(tmp_path, right, "20261201T180910Z-complete", "COMPLETE", "2026-12-01T18:09:10Z")

    packet = audit(tmp_path, now=NOW)
    assert packet["conflicts"]["status"] == "CLEAR"
    assert packet["conflicts"]["lifetime_status"] == "OVERLAP"
    assert len(packet["conflicts"]["lifetime_items"]) == 1


def test_index_carries_handoff_digest_and_refuses_unreadable_records(tmp_path: Path) -> None:
    _session(tmp_path, "freebuff-20261201-integration-worker-4")
    _event(tmp_path, "freebuff-20261201-integration-worker-4", "20261201T180500Z-claim", "CLAIM",
           "2026-12-01T18:05:00Z", targets=[_target("docs/integration/")])
    (tmp_path / "HANDOFF.md").write_text("# relay\nexecution_authorized=false\n", encoding="utf-8")
    _write(tmp_path, "INDEX.json", {"documents": ["docs/existing.md"]})

    index = build_index(tmp_path)
    assert index["handoff_digest"] == "HANDOFF.md"
    assert index["documents"] == ["docs/existing.md"]

    (tmp_path / "events/2026/12/01/broken.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError, match="unreadable records"):
        build_index(tmp_path)


def test_multiple_mirrors_merge_into_one_campaign_view(tmp_path: Path) -> None:
    left = tmp_path / "left"
    right = tmp_path / "right"
    _session(left, "freebuff-20261201-integration-worker-4")
    _event(left, "freebuff-20261201-integration-worker-4", "20261201T180500Z-claim", "CLAIM",
           "2026-12-01T18:05:00Z", targets=[_target("docs/integration/")])
    _session(right, "freebuff-20261201-data-worker-1", goal="DATA worker 1 of 4")
    _event(right, "freebuff-20261201-data-worker-1", "20261201T180600Z-claim", "CLAIM",
           "2026-12-01T18:06:00Z", targets=[_target("icarus_engine/discovery_registry/")])
    _summary(right, "freebuff-20261201-data-worker-1")

    merged = load_mirror([left, right])
    assert merged["counts"]["sessions"] == 2
    assert merged["counts"]["events"] == 2
    assert merged["roots"] == [str(left), str(right)]
    assert validate_mirror(merged) == []
    assert role_receipts(merged)["DATA"]["status"] == "TERMINAL"
    assert find_conflicts(compile_reservations(merged, NOW)) == []

    duplicated = load_mirror([left, left])
    assert any("duplicate session" in item["error"] for item in duplicated["parse_errors"])
    assert validate_mirror(duplicated) != []


def test_cli_index_writes_coordination_paths(tmp_path: Path) -> None:
    _session(tmp_path, "freebuff-20261201-integration-worker-4")
    _event(tmp_path, "freebuff-20261201-integration-worker-4", "20261201T180500Z-claim", "CLAIM",
           "2026-12-01T18:05:00Z", targets=[_target("docs/integration/")])
    out = tmp_path / "INDEX.json"

    assert main(["index", "--mirror", str(tmp_path), "--out", str(out)]) == 0
    index = json.loads(out.read_text(encoding="utf-8"))
    assert index["sessions"][0]["session_record"] == (
        "sessions/freebuff-20261201-integration-worker-4.json"
    )
    assert index["events"] == [
        "events/2026/12/01/freebuff-20261201-integration-worker-4/"
        "20261201T180500Z-claim.json"
    ]


def test_summary_completion_is_reopened_by_a_later_claim(tmp_path: Path) -> None:
    sid = "freebuff-20261201-integration-worker-4"
    _session(tmp_path, sid)
    _event(tmp_path, sid, "20261201T102900Z-complete", "COMPLETE", "2026-12-01T10:29:00Z")
    _summary(tmp_path, sid, completed="2026-12-01T10:30:00Z")
    _event(tmp_path, sid, "20261201T120000Z-claim", "CLAIM", "2026-12-01T12:00:00Z",
           targets=[_target("docs/integration/")])

    roles = role_receipts(load_mirror(tmp_path))
    assert roles["INTEGRATION"]["status"] == "OPEN"
    assert roles["INTEGRATION"]["latest_type"] == "CLAIM"


def test_conflicts_cli_fails_on_lifetime_overlap(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    left = "freebuff-20261201-integration-worker-4"
    right = "freebuff-20261201-data-worker-1"
    _session(tmp_path, left)
    _session(tmp_path, right, goal="DATA worker 1 of 4")
    _event(tmp_path, left, "20261201T180500Z-claim", "CLAIM", "2026-12-01T18:05:00Z",
           targets=[_target("docs/")])
    _event(tmp_path, right, "20261201T180600Z-claim", "CLAIM", "2026-12-01T18:06:00Z",
           targets=[_target("docs/audits/")])
    _event(tmp_path, left, "20261201T180900Z-complete", "COMPLETE", "2026-12-01T18:09:00Z")
    _event(tmp_path, right, "20261201T180910Z-complete", "COMPLETE", "2026-12-01T18:09:10Z")

    assert main(["conflicts", "--mirror", str(tmp_path)]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "CLEAR"
    assert payload["lifetime_status"] == "OVERLAP"
    assert len(payload["lifetime_items"]) == 1


def test_completed_mutual_cooperation_is_not_a_lifetime_overlap(tmp_path: Path) -> None:
    left = "freebuff-20261201-integration-worker-4"
    right = "freebuff-20261201-data-worker-1"
    _session(tmp_path, left)
    _session(tmp_path, right, goal="DATA worker 1 of 4")
    _event(tmp_path, left, "20261201T180500Z-claim", "CLAIM", "2026-12-01T18:05:00Z",
           targets=[_target("docs/shared/")], coordination_mode="cooperate",
           cooperates_with=[right])
    _event(tmp_path, right, "20261201T180600Z-claim", "CLAIM", "2026-12-01T18:06:00Z",
           targets=[_target("docs/shared/")], coordination_mode="cooperate",
           cooperates_with=[left])
    _event(tmp_path, left, "20261201T180900Z-complete", "COMPLETE", "2026-12-01T18:09:00Z")
    _event(tmp_path, right, "20261201T180910Z-complete", "COMPLETE", "2026-12-01T18:09:10Z")

    packet = audit(tmp_path, now=NOW)
    assert packet["conflicts"]["status"] == "CLEAR"
    assert packet["conflicts"]["lifetime_status"] == "CLEAR"


def test_report_cli_fails_on_an_unevidenced_completion(tmp_path: Path) -> None:
    sid = "freebuff-20261201-support-worker-9"
    _session(tmp_path, sid, goal="support maintenance")
    _event(tmp_path, sid, "20261201T180500Z-claim", "CLAIM", "2026-12-01T18:05:00Z",
           targets=[_target("docs/support/")], evidence=[])
    _event(tmp_path, sid, "20261201T183000Z-complete", "COMPLETE", "2026-12-01T18:30:00Z",
           evidence=[])

    packet = audit(tmp_path, now=NOW)
    assert packet["compatibility"]["status"] == "VALID"
    assert packet["unevidenced_sessions"] == [sid]
    assert main(["report", "--mirror", str(tmp_path), "--now", "2026-12-01T19:00:00Z",
                 "--format", "json"]) == 1


def test_report_cli_fails_on_a_blocked_summary(tmp_path: Path) -> None:
    sid = "freebuff-20261201-data-worker-1"
    _session(tmp_path, sid, goal="DATA worker 1 of 4")
    _event(tmp_path, sid, "20261201T180500Z-claim", "CLAIM", "2026-12-01T18:05:00Z",
           targets=[_target("docs/audits/")])
    _summary(tmp_path, sid, result="blocked")

    packet = audit(tmp_path, now=NOW)
    assert packet["blocked_sessions"] == [sid]
    assert main(["report", "--mirror", str(tmp_path), "--now", "2026-12-01T19:00:00Z",
                 "--format", "json"]) == 1


def test_report_cli_fails_on_an_abandoned_lane(tmp_path: Path) -> None:
    sid = "freebuff-20261201-integration-worker-4"
    _session(tmp_path, sid, started="2026-12-01T10:00:00Z", stale_after=60)
    _event(tmp_path, sid, "20261201T100500Z-claim", "CLAIM", "2026-12-01T10:05:00Z",
           targets=[_target("docs/integration/")])

    assert main(["report", "--mirror", str(tmp_path), "--now", "2026-12-01T19:00:00Z",
                 "--format", "json"]) == 1


def test_report_cli_allows_a_finished_lane_with_no_campaign_role(tmp_path: Path) -> None:
    sid = "freebuff-20261201-support-worker-9"
    _session(tmp_path, sid, goal="support maintenance", started="2026-12-01T10:00:00Z",
             stale_after=60)
    _event(tmp_path, sid, "20261201T100500Z-claim", "CLAIM", "2026-12-01T10:05:00Z",
           targets=[_target("docs/support/")])
    _event(tmp_path, sid, "20261201T101000Z-complete", "COMPLETE", "2026-12-01T10:10:00Z")
    _event(tmp_path, sid, "20261201T101500Z-handoff", "HANDOFF", "2026-12-01T10:15:00Z",
           targets=[_target("docs/support/next.md")])

    assert main(["report", "--mirror", str(tmp_path), "--now", "2026-12-01T19:00:00Z",
                 "--format", "json"]) == 0


def test_report_cli_allows_a_stale_lane_whose_role_is_terminal(tmp_path: Path) -> None:
    sid = "freebuff-20261201-integration-worker-4"
    _session(tmp_path, sid, started="2026-12-01T10:00:00Z", stale_after=60)
    _event(tmp_path, sid, "20261201T100500Z-claim", "CLAIM", "2026-12-01T10:05:00Z",
           targets=[_target("docs/integration/")])
    _event(tmp_path, sid, "20261201T101000Z-complete", "COMPLETE", "2026-12-01T10:10:00Z")
    _event(tmp_path, sid, "20261201T101500Z-handoff", "HANDOFF", "2026-12-01T10:15:00Z",
           targets=[_target("docs/integration/next.md")])

    assert main(["report", "--mirror", str(tmp_path), "--now", "2026-12-01T19:00:00Z",
                 "--format", "json"]) == 0


def test_numberless_reproduction_row_is_unverifiable(tmp_path: Path) -> None:
    _session(tmp_path, "freebuff-20261201-integration-worker-4")
    packet = audit(tmp_path, now=NOW, reproduction=[{
        "claim": "tests pass",
        "command": "pytest",
        "matches": True,
    }])
    row = packet["reproduction"][0]
    assert row["verdict"] == "unverifiable"
    assert row["derived_matches"] is False
    assert len(packet["reproduction_failures"]) == 1


def test_repo_comparison_is_case_insensitive(tmp_path: Path) -> None:
    left = "freebuff-20261201-integration-worker-4"
    right = "freebuff-20261201-data-worker-1"
    _session(tmp_path, left)
    _session(tmp_path, right, goal="DATA worker 1 of 4")
    _event(tmp_path, left, "20261201T180500Z-claim", "CLAIM", "2026-12-01T18:05:00Z",
           targets=[_target("docs/shared.md")])
    _event(tmp_path, right, "20261201T180600Z-claim", "CLAIM", "2026-12-01T18:06:00Z",
           targets=[_target("docs/shared.md", repo="REPPIKS490/icarus")])

    packet = audit(tmp_path, now=NOW)
    assert packet["conflicts"]["status"] == "OPEN"
    assert len(packet["conflicts"]["items"]) == 1


def test_paths_without_targets_are_warned_not_silent(tmp_path: Path) -> None:
    sid = "freebuff-20261201-integration-worker-4"
    _session(tmp_path, sid)
    _event(tmp_path, sid, "20261201T180500Z-claim", "CLAIM", "2026-12-01T18:05:00Z",
           paths=["docs/unreserved.md"])

    packet = audit(tmp_path, now=NOW)
    assert packet["compatibility"]["status"] == "VALID"
    assert any("without targets" in warning for warning in packet["compatibility"]["warnings"])


def test_report_cli_fails_on_a_conflict_not_only_schema(tmp_path: Path) -> None:
    left = "freebuff-20261201-integration-worker-4"
    right = "freebuff-20261201-data-worker-1"
    _session(tmp_path, left)
    _session(tmp_path, right, goal="DATA worker 1 of 4")
    _event(tmp_path, left, "20261201T180500Z-claim", "CLAIM", "2026-12-01T18:05:00Z",
           targets=[_target("docs/shared.md")])
    _event(tmp_path, right, "20261201T180600Z-claim", "CLAIM", "2026-12-01T18:06:00Z",
           targets=[_target("docs/shared.md")])

    assert main(["report", "--mirror", str(tmp_path), "--now", "2026-12-01T18:30:00Z",
                 "--format", "json"]) == 1

    clean = tmp_path / "clean"
    _session(clean, left)
    _event(clean, left, "20261201T180500Z-claim", "CLAIM", "2026-12-01T18:05:00Z",
           targets=[_target("docs/integration/")])
    clean_ok = main(["report", "--mirror", str(clean), "--now", "2026-12-01T18:30:00Z",
                     "--format", "json"])
    assert clean_ok == 0


def test_report_cli_fails_on_a_bad_reproduction_row(tmp_path: Path) -> None:
    sid = "freebuff-20261201-integration-worker-4"
    _session(tmp_path, sid)
    _event(tmp_path, sid, "20261201T180500Z-claim", "CLAIM", "2026-12-01T18:05:00Z",
           targets=[_target("docs/integration/")])
    receipts = tmp_path / "reproduction.json"
    receipts.write_text(json.dumps([{"claim": "x", "passed": 1, "expected_passed": 2}]),
                        encoding="utf-8")

    code = main(["report", "--mirror", str(tmp_path), "--now", "2026-12-01T18:30:00Z",
                 "--reproduction", str(receipts), "--format", "json"])
    assert code == 1


def test_index_points_at_the_files_an_outbox_lane_actually_publishes(tmp_path: Path) -> None:
    lane = tmp_path / "outbox" / "integration-lane"
    lane.mkdir(parents=True)
    session_doc = {
        "schema_version": "icarus-coordination-session-v2",
        "session_id": "freebuff-20261201-integration-worker-4",
        "actor": "Buffy (Freebuff)",
        "model_family": "freebuff",
        "goal": "INTEGRATION worker 4 of 4",
        "home_repo": REPO,
        "branch": "freebuff/x",
        "pr": None,
        "started_at_utc": "2026-12-01T18:00:00Z",
        "stale_after_minutes": 240,
        "capabilities": ["github"],
        "initial_dependencies": [],
    }
    (lane / "session.json").write_text(json.dumps(session_doc), encoding="utf-8")
    (lane / "events").mkdir()
    _event(lane, "freebuff-20261201-integration-worker-4", "20261201T180500Z-claim", "CLAIM",
           "2026-12-01T18:05:00Z", targets=[_target("docs/integration/")])

    index = build_index(tmp_path / "outbox")
    record = index["sessions"][0]
    assert (tmp_path / "outbox" / record["session_record"]).is_file()


def test_session_without_events_is_unreadable(tmp_path: Path) -> None:
    _session(tmp_path, "freebuff-20261201-integration-worker-4")

    packet = audit(tmp_path, now=NOW)
    assert packet["compatibility"]["status"] == "UNREADABLE"
    assert main(["validate", "--mirror", str(tmp_path)]) == 1


def test_role_retry_order_uses_parsed_timestamps(tmp_path: Path) -> None:
    _session(tmp_path, "freebuff-20261201-integration-worker-1", started="2026-12-01T20:00:00+01:00")
    _session(tmp_path, "freebuff-20261201-integration-worker-4", started="2026-12-01T19:30:00Z")
    _event(tmp_path, "freebuff-20261201-integration-worker-4", "20261201T193000Z-claim", "CLAIM",
           "2026-12-01T19:30:00Z", targets=[_target("docs/new/")])
    _event(tmp_path, "freebuff-20261201-integration-worker-4", "20261201T195000Z-complete", "COMPLETE",
           "2026-12-01T19:50:00Z")

    roles = role_receipts(load_mirror(tmp_path))
    assert roles["INTEGRATION"]["session_id"] == "freebuff-20261201-integration-worker-4"
    assert roles["INTEGRATION"]["superseded_sessions"] == ["freebuff-20261201-integration-worker-1"]


def test_empty_targets_clear_the_previous_reservation(tmp_path: Path) -> None:
    sid = "freebuff-20261201-integration-worker-4"
    _session(tmp_path, sid)
    _event(tmp_path, sid, "20261201T180500Z-claim", "CLAIM", "2026-12-01T18:05:00Z",
           targets=[_target("docs/old.md")])
    _event(tmp_path, sid, "20261201T181000Z-update", "UPDATE", "2026-12-01T18:10:00Z", targets=[])

    rows = compile_reservations(load_mirror(tmp_path), NOW)
    assert rows[0]["reserved_targets"] == []
    assert rows[0]["declared_targets"] == [_target("docs/old.md")]


def test_passed_count_without_an_expectation_is_unverifiable(tmp_path: Path) -> None:
    _session(tmp_path, "freebuff-20261201-integration-worker-4")
    packet = audit(tmp_path, now=NOW, reproduction=[{"claim": "partial", "passed": 5}])
    assert packet["reproduction"][0]["verdict"] == "unverifiable"


def test_retried_lane_lists_superseded_sessions(tmp_path: Path) -> None:
    _session(tmp_path, "freebuff-20261201-integration-worker-1", started="2026-12-01T10:00:00Z")
    _event(tmp_path, "freebuff-20261201-integration-worker-1", "20261201T100500Z-claim", "CLAIM",
           "2026-12-01T10:05:00Z", targets=[_target("docs/old/")])
    _session(tmp_path, "freebuff-20261201-integration-worker-4", started="2026-12-01T18:00:00Z")
    _event(tmp_path, "freebuff-20261201-integration-worker-4", "20261201T180500Z-claim", "CLAIM",
           "2026-12-01T18:05:00Z", targets=[_target("docs/new/")])
    _event(tmp_path, "freebuff-20261201-integration-worker-4", "20261201T183000Z-complete", "COMPLETE",
           "2026-12-01T18:30:00Z")

    roles = role_receipts(load_mirror(tmp_path))
    assert roles["INTEGRATION"]["session_id"] == "freebuff-20261201-integration-worker-4"
    assert roles["INTEGRATION"]["superseded_sessions"] == ["freebuff-20261201-integration-worker-1"]
