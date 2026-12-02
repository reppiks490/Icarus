"""Edge-case tests for the read-only integration audit.

These complement ``test_integration_audit.py`` without importing its fixtures:
mutual cooperation, path boundaries, stale vs lifetime reservations, outbox
index paths, CLI exit codes, duplicate sessions, offset timestamps and
reproduction verdicts. They exercise only the public API so the module can be
split internally without touching this file.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from icarus_control.integration_audit import (
    audit,
    build_index,
    compile_reservations,
    find_conflicts,
    load_mirror,
    main,
    mirror_warnings,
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


def _session_doc(session_id: str, *, goal: str, started: str, stale_after: int) -> dict:
    return {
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
    }


def _session(
    root: Path,
    session_id: str,
    *,
    goal: str = "INTEGRATION worker 4 of 4: audit handoffs",
    started: str = "2026-12-01T18:00:00Z",
    stale_after: int = 240,
) -> Path:
    return _write(
        root,
        f"sessions/{session_id}.json",
        _session_doc(session_id, goal=goal, started=started, stale_after=stale_after),
    )


def _event_doc(
    session_id: str,
    event_id: str,
    event_type: str,
    at: str,
    *,
    targets: list[dict] | None = None,
    paths: list[str] | None = None,
    coordination_mode: str = "independent",
    cooperates_with: list[str] | None = None,
) -> dict:
    doc = {
        "schema_version": "icarus-coordination-event-v2",
        "event_id": event_id,
        "session_id": session_id,
        "at_utc": at,
        "type": event_type,
        "phase": "test-phase",
        "summary": "recorded",
        "repos": [REPO],
        "paths": paths if paths is not None else [t["path"] for t in targets or []],
        "dependencies": [],
        "evidence": ["focused checks passed"],
        "next_action": "continue",
        "coordination_mode": coordination_mode,
        "cooperates_with": cooperates_with or [],
    }
    if targets is not None:
        doc["targets"] = targets
    return doc


def _event(
    root: Path,
    session_id: str,
    event_id: str,
    event_type: str,
    at: str,
    *,
    targets: list[dict] | None = None,
    paths: list[str] | None = None,
    coordination_mode: str = "independent",
    cooperates_with: list[str] | None = None,
) -> Path:
    return _write(
        root,
        f"events/2026/12/01/{session_id}/{event_id}.json",
        _event_doc(
            session_id,
            event_id,
            event_type,
            at,
            targets=targets,
            paths=paths,
            coordination_mode=coordination_mode,
            cooperates_with=cooperates_with,
        ),
    )


def _summary(
    root: Path,
    session_id: str,
    *,
    result: str = "complete",
    completed: str = "2026-12-01T18:30:00Z",
) -> Path:
    return _write(
        root,
        f"summaries/{session_id}.json",
        {
            "schema_version": "icarus-coordination-summary-v2",
            "session_id": session_id,
            "completed_at_utc": completed,
            "result": result,
            "branch": f"freebuff/{session_id}",
            "goal_result": "audited",
            "evidence": ["focused checks passed"],
            "execution_authorized": False,
        },
    )


def _target(path: str, repo: str = REPO) -> dict:
    return {"repo": repo, "path": path}


def _two_lane_claims(
    root: Path,
    *,
    left_path: str,
    right_path: str,
    left_mode: str = "independent",
    right_mode: str = "independent",
    left_cooperates: list[str] | None = None,
    right_cooperates: list[str] | None = None,
    left_at: str = "2026-12-01T18:05:00Z",
    right_at: str = "2026-12-01T18:06:00Z",
) -> tuple[str, str]:
    left = "freebuff-20261201-integration-worker-4"
    right = "freebuff-20261201-data-worker-1"
    _session(root, left)
    _session(root, right, goal="DATA worker 1 of 4")
    _event(
        root, left, "20261201T180500Z-claim", "CLAIM", left_at,
        targets=[_target(left_path)],
        coordination_mode=left_mode,
        cooperates_with=left_cooperates,
    )
    _event(
        root, right, "20261201T180600Z-claim", "CLAIM", right_at,
        targets=[_target(right_path)],
        coordination_mode=right_mode,
        cooperates_with=right_cooperates,
    )
    return left, right


def test_mutual_cooperation_exempts_live_and_lifetime(tmp_path: Path) -> None:
    left, right = _two_lane_claims(
        tmp_path,
        left_path="docs/shared",
        right_path="docs/shared",
        left_mode="cooperate",
        right_mode="cooperate",
        left_cooperates=["freebuff-20261201-data-worker-1"],
        right_cooperates=["freebuff-20261201-integration-worker-4"],
    )
    rows = compile_reservations(load_mirror(tmp_path), NOW)
    assert find_conflicts(rows) == []
    assert find_conflicts(rows, lifetime=True) == []


def test_one_sided_cooperation_still_conflicts(tmp_path: Path) -> None:
    _two_lane_claims(
        tmp_path,
        left_path="docs/shared",
        right_path="docs/shared",
        left_mode="cooperate",
        right_mode="independent",
        left_cooperates=["freebuff-20261201-data-worker-1"],
    )

    rows = compile_reservations(load_mirror(tmp_path), NOW)
    live = find_conflicts(rows)
    assert len(live) == 1
    assert live[0]["path_pairs"] == [["docs/shared", "docs/shared"]]
    assert len(find_conflicts(rows, lifetime=True)) == 1


def test_path_boundaries_are_not_naive_prefixes(tmp_path: Path) -> None:
    _two_lane_claims(tmp_path, left_path="docs/a", right_path="docs/ab")

    rows = compile_reservations(load_mirror(tmp_path), NOW)
    assert find_conflicts(rows) == []

    nested = tmp_path / "nested"
    _two_lane_claims(nested, left_path="docs/a", right_path="docs/a/b")
    rows = compile_reservations(load_mirror(nested), NOW)
    assert len(find_conflicts(rows)) == 1


def test_trailing_slash_reservation_normalizes(tmp_path: Path) -> None:
    _two_lane_claims(tmp_path, left_path="docs/a/", right_path="docs/a/b")

    rows = compile_reservations(load_mirror(tmp_path), NOW)
    conflicts = find_conflicts(rows)
    assert len(conflicts) == 1
    # Pair order follows the sorted pair list, not the session order.
    assert {frozenset(pair) for pair in conflicts[0]["path_pairs"]} == {
        frozenset(("docs/a/", "docs/a/b"))
    }


def test_stale_lane_reserves_nothing_live_but_counts_lifetime(tmp_path: Path) -> None:
    stale = "freebuff-20261201-integration-worker-4"
    fresh = "freebuff-20261201-data-worker-1"
    _session(tmp_path, stale, started="2026-12-01T17:00:00Z", stale_after=1)
    _session(tmp_path, fresh, goal="DATA worker 1 of 4", started="2026-12-01T18:50:00Z")
    _event(tmp_path, stale, "20261201T170500Z-claim", "CLAIM", "2026-12-01T17:05:00Z",
           targets=[_target("docs/shared")])
    _event(tmp_path, fresh, "20261201T185500Z-claim", "CLAIM", "2026-12-01T18:55:00Z",
           targets=[_target("docs/shared")])

    rows = compile_reservations(load_mirror(tmp_path), NOW)
    stale_row = next(row for row in rows if row["session_id"] == stale)
    assert stale_row["stale"] is True
    assert stale_row["reserved_targets"] == []
    assert find_conflicts(rows) == []
    lifetime = find_conflicts(rows, lifetime=True)
    assert len(lifetime) == 1
    assert lifetime[0]["path_pairs"] == [["docs/shared", "docs/shared"]]


def test_index_over_outbox_lane_uses_existing_record_paths(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path / "outbox"
    lane = root / "lane-a"
    session_id = "freebuff-20261201-integration-worker-4"
    lane.mkdir(parents=True)
    (lane / "session.json").write_text(
        json.dumps(_session_doc(session_id, goal="INTEGRATION worker 4 of 4",
                                started="2026-12-01T18:00:00Z", stale_after=240)),
        encoding="utf-8",
    )
    (lane / "events").mkdir()
    (lane / "events" / "20261201T180500Z-claim.json").write_text(
        json.dumps(_event_doc(session_id, "20261201T180500Z-claim", "CLAIM",
                              "2026-12-01T18:05:00Z", targets=[_target("docs/integration/")])),
        encoding="utf-8",
    )
    (lane / "summary.json").write_text(
        json.dumps({
            "schema_version": "icarus-coordination-summary-v2",
            "session_id": session_id,
            "completed_at_utc": "2026-12-01T18:30:00Z",
            "result": "complete",
            "branch": f"freebuff/{session_id}",
            "goal_result": "audited",
            "evidence": ["focused checks passed"],
            "execution_authorized": False,
        }),
        encoding="utf-8",
    )

    index = build_index(root)
    assert len(index["sessions"]) == 1
    record = index["sessions"][0]
    assert record["session_record"] == "lane-a/session.json"
    monkeypatch.chdir(tmp_path)
    assert build_index(root)["sessions"][0]["session_record"] == "lane-a/session.json"
    assert (root / record["session_record"]).is_file()
    assert Path(record["session_record"]).name == "session.json"
    assert (root / record["summary_record"]).is_file()
    assert Path(record["summary_record"]).name == "summary.json"
    assert len(index["events"]) == 1
    assert (root / index["events"][0]).is_file()


def test_report_cli_fails_on_invalid_schema(tmp_path: Path) -> None:
    session_id = "freebuff-20261201-integration-worker-4"
    path = _session(tmp_path, session_id)
    _event(tmp_path, session_id, "20261201T180500Z-claim", "CLAIM", "2026-12-01T18:05:00Z",
           targets=[_target("docs/integration/")])
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["schema_version"] = "icarus-coordination-session-v1"
    path.write_text(json.dumps(doc), encoding="utf-8")

    assert main(["report", "--mirror", str(tmp_path), "--now", "2026-12-01T18:30:00Z",
                 "--format", "json"]) == 1


def test_report_cli_fails_on_lifetime_only_overlap(tmp_path: Path) -> None:
    left, right = _two_lane_claims(tmp_path, left_path="docs/shared", right_path="docs/shared")
    _event(tmp_path, left, "20261201T180900Z-complete", "COMPLETE", "2026-12-01T18:09:00Z")
    _event(tmp_path, right, "20261201T180910Z-complete", "COMPLETE", "2026-12-01T18:09:10Z")

    packet = audit(tmp_path, now=NOW)
    assert packet["conflicts"]["status"] == "CLEAR"
    assert packet["conflicts"]["lifetime_status"] == "OVERLAP"
    assert main(["report", "--mirror", str(tmp_path), "--now", "2026-12-01T19:00:00Z",
                 "--format", "json"]) == 1


def test_report_cli_passes_clean_mirror_despite_absent_roles(tmp_path: Path) -> None:
    session_id = "freebuff-20261201-integration-worker-4"
    _session(tmp_path, session_id)
    _event(tmp_path, session_id, "20261201T180500Z-claim", "CLAIM", "2026-12-01T18:05:00Z",
           targets=[_target("docs/integration/")])

    packet = audit(tmp_path, now=NOW)
    assert packet["compatibility"]["status"] == "VALID"
    assert "SCIENCE" in packet["role_gaps"]
    assert main(["report", "--mirror", str(tmp_path), "--now", "2026-12-01T18:30:00Z",
                 "--format", "json"]) == 0


def test_duplicate_session_across_mirrors_fails_validation(tmp_path: Path) -> None:
    session_id = "freebuff-20261201-integration-worker-4"
    left = tmp_path / "left"
    right = tmp_path / "right"
    for root in (left, right):
        _session(root, session_id)
        _event(root, session_id, "20261201T180500Z-claim", "CLAIM", "2026-12-01T18:05:00Z",
               targets=[_target("docs/integration/")])

    merged = load_mirror([left, right])
    assert any("duplicate session" in item["error"] for item in merged["parse_errors"])
    assert validate_mirror(merged) != []


def test_offset_timestamps_order_roles_and_events(tmp_path: Path) -> None:
    older = "freebuff-20261201-integration-worker-1"
    newer = "freebuff-20261201-integration-worker-4"
    # 20:00+01:00 is 19:00Z, earlier than 19:30Z despite sorting last as text.
    _session(tmp_path, older, started="2026-12-01T20:00:00+01:00")
    _session(tmp_path, newer, started="2026-12-01T19:30:00Z")
    _event(tmp_path, newer, "20261201T193500Z-claim", "CLAIM", "2026-12-01T19:35:00Z",
           targets=[_target("docs/new/")])
    _event(tmp_path, newer, "20261201T195000Z-complete", "COMPLETE", "2026-12-01T19:50:00Z")
    _summary(tmp_path, newer, completed="2026-12-01T19:50:00Z")

    roles = role_receipts(load_mirror(tmp_path))
    assert roles["INTEGRATION"]["session_id"] == newer
    assert roles["INTEGRATION"]["superseded_sessions"] == [older]

    ordered = tmp_path / "ordered"
    _session(ordered, newer)
    _event(ordered, newer, "20261201T180500Z-claim", "CLAIM", "2026-12-01T18:05:00Z",
           targets=[_target("docs/old/")])
    # 19:05:00.500+01:00 is 18:05:00.5Z: later in time, earlier as text.
    _event(ordered, newer, "20261201T180500Z-update", "UPDATE",
           "2026-12-01T19:05:00.500+01:00", targets=[_target("docs/new/")])

    rows = compile_reservations(load_mirror(ordered), NOW)
    assert rows[0]["latest_type"] == "UPDATE"
    assert rows[0]["reserved_targets"] == [_target("docs/new/")]


def test_reproduction_verdict_requires_both_counts(tmp_path: Path) -> None:
    _session(tmp_path, "freebuff-20261201-integration-worker-4")
    packet = audit(
        tmp_path,
        now=NOW,
        reproduction=[
            {"claim": "complete counts", "passed": 5, "expected_passed": 5},
            {"claim": "passed only", "passed": 5},
            {"claim": "wrong count", "passed": 1, "expected_passed": 2},
        ],
    )
    verdicts = [row["verdict"] for row in packet["reproduction"]]
    assert verdicts == ["verified", "unverifiable", "mismatch"]
    assert len(packet["reproduction_failures"]) == 2


def _completed_lane(root: Path, *, paths_only: bool = False) -> str:
    sid = "freebuff-20261201-integration-worker-4"
    _session(root, sid)
    if paths_only:
        _event(root, sid, "20261201T180500Z-claim", "CLAIM", "2026-12-01T18:05:00Z",
               paths=["icarus_engine/whole_directory/"])
    else:
        _event(root, sid, "20261201T180500Z-claim", "CLAIM", "2026-12-01T18:05:00Z",
               targets=[_target("docs/integration/")])
    _event(root, sid, "20261201T183000Z-complete", "COMPLETE", "2026-12-01T18:30:00Z")
    _summary(root, sid, completed="2026-12-01T18:30:00Z")
    return sid


def test_execution_authorized_true_is_invalid_and_fails_report(tmp_path: Path, capsys) -> None:
    clean = tmp_path / "clean"
    _completed_lane(clean)
    assert validate_mirror(load_mirror(clean)) == []
    assert main(["report", "--mirror", str(clean), "--now", "2026-12-01T19:00:00Z"]) == 0

    for kind in ("sessions", "events", "summaries"):
        root = tmp_path / f"bad-{kind}"
        _completed_lane(root)
        for path in (root / kind).rglob("*.json"):
            doc = json.loads(path.read_text(encoding="utf-8"))
            doc["execution_authorized"] = True
            path.write_text(json.dumps(doc), encoding="utf-8")
        errors = validate_mirror(load_mirror(root))
        assert any("execution_authorized must be false" in error for error in errors), kind

    bad = tmp_path / "bad-events"
    packet = audit(bad, now=NOW)
    assert packet["compatibility"]["status"] == "INVALID"
    assert any(item["record"].startswith("event ") for item in packet["authority_violations"])
    capsys.readouterr()
    assert main(["report", "--mirror", str(bad), "--now", "2026-12-01T19:00:00Z"]) == 1

    # A null declaration is rejected by the validator and must also be listed:
    # the two paths cannot disagree about what counts as a violation.
    null_root = tmp_path / "bad-null"
    _completed_lane(null_root)
    null_session = null_root / "sessions/freebuff-20261201-integration-worker-4.json"
    doc = json.loads(null_session.read_text(encoding="utf-8"))
    doc["execution_authorized"] = None
    null_session.write_text(json.dumps(doc), encoding="utf-8")
    assert any("execution_authorized must be false" in error
               for error in validate_mirror(load_mirror(null_root)))
    assert audit(null_root, now=NOW)["authority_violations"][0]["value"] is None


def test_terminal_paths_without_targets_is_not_a_reservation_warning(tmp_path: Path) -> None:
    sid = _completed_lane(tmp_path)
    complete = tmp_path / f"events/2026/12/01/{sid}/20261201T183000Z-complete.json"
    doc = json.loads(complete.read_text(encoding="utf-8"))
    doc["paths"] = ["src/changed.py"]
    complete.write_text(json.dumps(doc), encoding="utf-8")

    loaded = load_mirror(tmp_path)
    assert validate_mirror(loaded) == []
    # The COMPLETE's paths are a change list, not a live reservation.
    assert mirror_warnings(loaded) == []
    assert main(["report", "--mirror", str(tmp_path), "--now", "2026-12-01T19:00:00Z"]) == 0


def test_terminal_handoff_paths_without_targets_is_not_a_reservation_warning(tmp_path: Path) -> None:
    sid = _completed_lane(tmp_path)
    _event(tmp_path, sid, "20261201T183100Z-handoff", "HANDOFF", "2026-12-01T18:31:00Z",
           paths=["src/changed.py"])

    loaded = load_mirror(tmp_path)
    assert validate_mirror(loaded) == []
    # A terminal session's handoff is a change list, not a live reservation.
    assert mirror_warnings(loaded) == []
    assert main(["report", "--mirror", str(tmp_path), "--now", "2026-12-01T19:00:00Z"]) == 0


def test_report_embeds_head_snapshot(tmp_path: Path) -> None:
    _completed_lane(tmp_path)
    heads = tmp_path / "heads.json"
    heads.write_text(json.dumps({
        "observed_at_utc": "2026-12-01T18:40:00Z",
        "heads": {"main": "abc123"},
    }), encoding="utf-8")
    out = tmp_path / "packet.json"
    assert main([
        "report", "--mirror", str(tmp_path), "--now", "2026-12-01T19:00:00Z",
        "--heads", str(heads), "--out", str(out),
    ]) == 0
    packet = json.loads(out.read_text(encoding="utf-8"))
    assert packet["heads"]["heads"]["main"] == "abc123"


def test_paths_without_targets_warns_and_fails_report(tmp_path: Path) -> None:
    # An unfinished lane is the case that can still be claiming paths; a finished
    # lane's paths are a change list and are covered by the terminal tests above.
    sid = "freebuff-20261201-integration-worker-4"
    _session(tmp_path, sid)
    _event(tmp_path, sid, "20261201T180500Z-claim", "CLAIM", "2026-12-01T18:05:00Z",
           paths=["icarus_engine/whole_directory/"])
    loaded = load_mirror(tmp_path)
    assert validate_mirror(loaded) == []
    warnings = mirror_warnings(loaded)
    assert any("paths declared without targets" in warning for warning in warnings)

    packet = audit(tmp_path, now=NOW)
    assert packet["compatibility"]["status"] == "VALID"
    assert packet["compatibility"]["warnings"] == warnings
    # The lifetime scan is CLEAR precisely because paths-only reservations are
    # invisible to it; the warning gate is what stops that reading as success.
    assert packet["conflicts"]["lifetime_status"] == "CLEAR"
    assert main(["report", "--mirror", str(tmp_path), "--now", "2026-12-01T19:00:00Z"]) == 1


def test_lane_aggregate_matches_lane_rows() -> None:
    """The packet's aggregate must equal the sum of its lane rows."""
    root = Path(__file__).resolve().parents[1]
    lanes = json.loads(
        (root / "docs/integration/ULTRA_INTEGRATION_20261201/LANES.json").read_text(
            encoding="utf-8"
        )
    )
    rows = lanes["lanes"]
    total = lanes["outside_head"]
    assert total["path_instances"] == sum(row["files"] for row in rows) == 229
    assert total["insertions"] == sum(row["insertions"] for row in rows) == 14743
    assert total["deletions"] == sum(row["deletions"] for row in rows) == 493
    assert total["unique_paths"] == 225
    assert total["unique_insertions"] == 14694
    assert total["unique_deletions"] == 483

    history = json.loads(
        (root / "docs/integration/ULTRA_INTEGRATION_20261201/HISTORY.json").read_text(
            encoding="utf-8"
        )
    )
    branches = history["outside_head"]["branches"]
    assert history["outside_head"]["file_changes"] == sum(
        row["files_changed"] for row in branches
    ) == 229
    assert history["outside_head"]["insertions"] == sum(
        row["insertions"] for row in branches
    ) == 14743
    assert history["outside_head"]["deletions"] == sum(
        row["deletions"] for row in branches
    ) == 493
