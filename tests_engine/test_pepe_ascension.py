"""PEPE ASCENSION derives its behaviour from real fabric events, read-only."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from icarus_engine.intelligence_fabric import IntelligenceEvent, IntelligenceFabric
from icarus_engine.pepe_ascension import (
    AUTHORITY,
    BEHAVIORS,
    FRESH_SECONDS,
    MAX_CUES,
    RANKS,
    classify,
    derive,
    snapshot,
)
from tests_engine.test_workspace_api import workspace_http  # noqa: F401

EXPECTED_BEHAVIORS = (
    "idle",
    "deep_reasoning",
    "terminal_execution",
    "debugging",
    "scientific_research",
    "collaboration",
    "skill_acquisition",
    "remote_computation",
    "frustration",
    "breakthrough",
)


def _stamp(age_seconds=0):
    moment = datetime.now(timezone.utc) - timedelta(seconds=age_seconds)
    return moment.isoformat().replace("+00:00", "Z")


def _event(*, age_seconds=0, **overrides):
    stamp = _stamp(age_seconds)
    values = dict(
        event_type="research",
        source="agent:pepe-test",
        source_kind="agent",
        channel="pepe-test",
        thread_key="pepe:test",
        title="test event",
        body="body",
        observed_at=stamp,
        received_at=stamp,
    )
    values.update(overrides)
    return IntelligenceEvent(**values)


def _rows(fabric: IntelligenceFabric):
    return [fabric.get(row["event_id"]) for row in fabric.replay()]


def test_catalog_is_the_documented_ten_behaviours():
    assert tuple(BEHAVIORS) == EXPECTED_BEHAVIORS
    assert len(set(BEHAVIORS)) == len(BEHAVIORS)
    thresholds = [row[0] for row in RANKS]
    assert thresholds == sorted(thresholds) and thresholds[0] == 0
    assert RANKS[-1][1] == "ascended_omega"


@pytest.mark.parametrize(
    "overrides,expected",
    [
        ({"event_type": "research", "tags": ("work-kind:research",)}, "deep_reasoning"),
        ({"event_type": "system"}, "terminal_execution"),
        ({"event_type": "anomaly"}, "debugging"),
        ({"event_type": "alert"}, "debugging"),
        ({"event_type": "research", "tags": ("work-kind:evidence",)}, "scientific_research"),
        ({"event_type": "decision_request"}, "collaboration"),
        ({"event_type": "claim"}, "skill_acquisition"),
        ({"event_type": "research", "source_kind": "foreign_lens"}, "remote_computation"),
        (
            {"event_type": "research", "payload": {"transition": "completed"},
             "evidence_ids": ("evidence-1",)},
            "breakthrough",
        ),
    ],
)
def test_each_behaviour_comes_from_a_real_fabric_event(overrides, expected):
    with IntelligenceFabric(":memory:") as fabric:
        fabric.publish(_event(**overrides))
        rows = _rows(fabric)
    state = derive(rows)
    assert state["behavior"]["id"] == expected
    assert state["behavior"]["label"]
    assert state["cues"] and state["cues"][-1]["behavior"] == expected


def test_three_consecutive_failures_become_frustration():
    with IntelligenceFabric(":memory:") as fabric:
        for index in range(3):
            fabric.publish(_event(event_type="risk", title="risk %d" % index,
                                  body="risk body %d" % index))
        rows = _rows(fabric)
    state = derive(rows)
    assert state["behavior"]["id"] == "frustration"
    assert state["behavior"]["mood"] == "frustrated"
    assert state["counters"]["failures"] == 3


def test_verified_result_outranks_an_active_failure_streak():
    with IntelligenceFabric(":memory:") as fabric:
        for index in range(4):
            fabric.publish(_event(event_type="anomaly", title="anomaly %d" % index,
                                  body="anomaly body %d" % index))
        fabric.publish(_event(event_type="research", title="result",
                              body="verified result", payload={"transition": "completed"},
                              evidence_ids=("evidence-9",)))
        rows = _rows(fabric)
    state = derive(rows)
    assert state["behavior"]["id"] == "breakthrough"
    assert state["counters"]["verified"] == 1


def test_completed_risk_review_is_work_not_a_failure():
    with IntelligenceFabric(":memory:") as fabric:
        for index in range(3):
            fabric.publish(_event(event_type="risk", title="review %d" % index,
                                  body="review body %d" % index,
                                  tags=("work-kind:risk_review",),
                                  payload={"transition": "completed"}))
        rows = _rows(fabric)
    state = derive(rows)
    assert state["counters"]["failures"] == 0
    assert state["behavior"]["id"] == "scientific_research"
    assert state["counters"]["completed"] == 3


def test_rank_progresses_only_on_verified_or_completed_work():
    with IntelligenceFabric(":memory:") as fabric:
        for index in range(5):
            fabric.publish(_event(event_type="claim", title="claim %d" % index,
                                  body="claim body %d" % index))
        initial = derive(_rows(fabric))
        for index in range(5):
            fabric.publish(_event(event_type="research", title="result %d" % index,
                                  body="result body %d" % index,
                                  payload={"transition": "completed"},
                                  evidence_ids=("evidence-%d" % index,)))
        earned = derive(_rows(fabric))
    assert initial["rank"]["xp"] == 0 and initial["rank"]["id"] == "hatchling"
    assert earned["rank"]["xp"] == 15
    assert earned["rank"]["id"] == "analyst"
    assert earned["rank"]["progress"] == pytest.approx((15 - 9) / (16 - 9), abs=1e-3)
    assert earned["rank"]["next_label"] == "Researcher"


def test_derivation_is_deterministic_and_survives_malformed_rows():
    with IntelligenceFabric(":memory:") as fabric:
        fabric.publish(_event(event_type="system"))
        rows = _rows(fabric)
    first = derive(rows)
    second = derive(json.loads(json.dumps(rows)))
    assert first == second
    noisy = derive(rows + [{"garbage": True}, None, {"sequence": "not-an-int"}])
    assert noisy["counters"]["events"] == 1
    assert noisy["behavior"]["id"] == first["behavior"]["id"]


def test_snapshot_is_read_only_and_reports_an_unlinked_fabric(tmp_path):
    database = tmp_path / "fabric.db"
    with IntelligenceFabric(str(database)) as fabric:
        fabric.publish(_event(event_type="system"))
    before = hashlib.sha256(database.read_bytes()).hexdigest()
    state = snapshot(str(database))
    after = hashlib.sha256(database.read_bytes()).hexdigest()
    assert before == after, "reading companion state must not write to the fabric"
    assert state["available"] is True and state["behavior"]["id"] == "terminal_execution"
    for key, value in AUTHORITY.items():
        assert state[key] is value

    missing = snapshot(str(tmp_path / "absent.db"), after_sequence=7)
    assert missing["available"] is False and missing["reason"] == "fabric_unlinked"
    assert missing["behavior"]["id"] == "idle"
    assert missing["cursor"] == 7 and missing["cue_cursor"] == 7, (
        "an unreadable fabric must echo the caller's cursor, never fabricate a rewind"
    )
    assert missing["execution_authorized"] is False


def test_non_sqlite_fabric_degrades_instead_of_raising(tmp_path):
    broken = tmp_path / "not-a-fabric.db"
    broken.write_bytes(b"this is not a sqlite database" * 8)
    state = snapshot(str(broken))
    assert state["available"] is False
    assert state["reason"] == "fabric_unreadable"
    assert state["behavior"]["id"] == "idle"
    assert state["execution_authorized"] is False


def test_stale_activity_decays_to_idle_without_losing_rank(tmp_path):
    database = tmp_path / "fabric.db"
    with IntelligenceFabric(str(database)) as fabric:
        fabric.publish(_event(event_type="research",
                              payload={"transition": "completed"},
                              evidence_ids=("evidence-old",),
                              age_seconds=86_400 * 30))
    state = snapshot(str(database))
    assert state["behavior"]["id"] == "idle"
    assert state["reason"] == "inactive"
    assert state["activity_age_seconds"] > FRESH_SECONDS
    assert state["rank"]["xp"] == 3, "decay must not erase earned rank"


def test_fresh_activity_stays_current_and_future_stamps_add_no_age():
    with IntelligenceFabric(":memory:") as fabric:
        fabric.publish(_event(event_type="system", age_seconds=-5))
        stamp = _stamp()
        state = derive(_rows(fabric), now=stamp)
    assert state["behavior"]["id"] == "terminal_execution"
    assert state["activity_age_seconds"] is not None
    assert state["activity_age_seconds"] <= FRESH_SECONDS


def test_cue_window_is_bounded_reported_and_resumable(tmp_path):
    database = tmp_path / "fabric.db"
    with IntelligenceFabric(str(database)) as fabric:
        for index in range(12):
            fabric.publish(_event(event_type="system", title="t%d" % index, body="b%d" % index))
    first = snapshot(str(database), after_sequence=0)
    assert len(first["cues"]) == MAX_CUES
    assert first["pending"] is True
    assert first["cue_cursor"] == MAX_CUES
    second = snapshot(str(database), after_sequence=first["cue_cursor"])
    assert len(second["cues"]) == 12 - MAX_CUES
    assert second["pending"] is False
    assert second["cue_cursor"] == 12
    emitted = [cue["sequence"] for cue in first["cues"]] + [cue["sequence"] for cue in second["cues"]]
    assert emitted == list(range(1, 13)), "no event may be skipped by the cursor"


def test_incremental_fold_matches_a_cold_replay(tmp_path):
    database = tmp_path / "fabric.db"
    with IntelligenceFabric(str(database)) as fabric:
        fabric.publish(_event(event_type="system"))
        fabric.publish(_event(event_type="research", payload={"transition": "completed"},
                              evidence_ids=("e1",)))
        warm = snapshot(str(database))
        fabric.publish(_event(event_type="claim"))
        fabric.publish(_event(event_type="decision_response"))
        incremental = snapshot(str(database))
        cold = derive(_rows(fabric))
    assert incremental["counters"] == cold["counters"]
    assert incremental["rank"] == cold["rank"]
    assert incremental["behavior"]["id"] == cold["behavior"]["id"]
    assert warm["counters"]["events"] == 2 and incremental["counters"]["events"] == 4


def test_appends_extend_the_memo_without_a_new_generation(tmp_path, monkeypatch):
    database = tmp_path / "fabric.db"
    with IntelligenceFabric(str(database)) as fabric:
        for index in range(3):
            fabric.publish(_event(event_type="system", title="s%d" % index,
                                  body="s body %d" % index))
    warm = snapshot(str(database))
    assert warm["fabric_id"], "a non-empty fabric needs a generation id"

    import icarus_engine.pepe_ascension as companion
    starts = []
    original_rows = companion._rows

    def counting_rows(connection, after=0, batch=512):
        starts.append(after)
        return original_rows(connection, after=after, batch=batch)

    monkeypatch.setattr(companion, "_rows", counting_rows)
    with IntelligenceFabric(str(database)) as fabric:
        fabric.publish(_event(event_type="claim"))
    extended = snapshot(str(database))
    assert extended["fabric_id"] == warm["fabric_id"], (
        "an append is not a new fabric generation and must not restart the client"
    )
    assert extended["reset"] is False
    assert extended["counters"]["events"] == warm["counters"]["events"] + 1
    assert starts == [3], "only the appended row may be folded, got starts=%r" % (starts,)


def test_http_endpoint_serves_real_state_and_enforces_guards(workspace_http, tmp_path, monkeypatch):
    database = tmp_path / "fabric.db"
    with IntelligenceFabric(str(database)) as fabric:
        fabric.publish(_event(event_type="anomaly", title="gateway anomaly", body="boom"))
    monkeypatch.setenv("ICARUS_FABRIC_DB", str(database))

    code, payload, _ = workspace_http[2]("/api/pepe-ascension")
    assert code == 200
    assert payload["schema_version"] == "icarus-pepe-ascension-v1"
    assert payload["behavior"]["id"] == "debugging"
    assert payload["presentation_only"] is True
    assert payload["execution_authorized"] is False
    assert payload["production_decision_authorized"] is False
    assert "title" not in json.dumps(payload) and "boom" not in json.dumps(payload)

    with IntelligenceFabric(str(database)) as fabric:
        fabric.publish(_event(event_type="system", title="follow-up", body="follow-up"))
    code, appended, _ = workspace_http[2]("/api/pepe-ascension")
    assert code == 200
    assert appended["fabric_id"] == payload["fabric_id"], (
        "a live append must keep the generation stable across HTTP polls"
    )
    assert appended["reset"] is False
    assert appended["counters"]["events"] == 2
    assert appended["behavior"]["id"] == "terminal_execution"

    assert workspace_http[2]("/api/pepe-ascension", token=None)[0] == 401
    assert workspace_http[2]("/api/pepe-ascension?after=abc")[0] == 400
    assert workspace_http[2]("/api/pepe-ascension?after=-1")[0] == 400
    assert workspace_http[2]("/api/pepe-ascension?limit=2")[0] == 400
    assert workspace_http[2]("/api/pepe-ascension?after=0&after=1")[0] == 400


def test_http_endpoint_survives_a_corrupt_fabric(workspace_http, tmp_path, monkeypatch):
    broken = tmp_path / "broken.db"
    broken.write_bytes(b"definitely not sqlite" * 4)
    monkeypatch.setenv("ICARUS_FABRIC_DB", str(broken))
    code, payload, _ = workspace_http[2]("/api/pepe-ascension")
    assert code == 200
    assert payload["available"] is False and payload["reason"] == "fabric_unreadable"


def test_unlinked_fabric_still_serves_a_dormant_state(workspace_http, tmp_path, monkeypatch):
    monkeypatch.setenv("ICARUS_FABRIC_DB", str(tmp_path / "nothing.db"))
    code, payload, _ = workspace_http[2]("/api/pepe-ascension")
    assert code == 200
    assert payload["available"] is False and payload["reason"] == "fabric_unlinked"
    assert payload["behavior"]["id"] == "idle"


def test_classification_precedence_is_explicit():
    failure = _event(event_type="anomaly").normalized()
    result = _event(event_type="research", payload={"transition": "completed"},
                    evidence_ids=("evidence-1",)).normalized()
    completed_risk = _event(event_type="risk",
                            payload={"transition": "completed"}).normalized()
    assert classify(failure, 0) == "debugging"
    assert classify(failure, 3) == "frustration"
    assert classify(result, 5) == "breakthrough"
    assert classify(completed_risk, 0) == "idle"


def test_collaboration_research_request_is_reasoning_not_idle():
    from icarus_engine.intelligence_collaboration import WorkRequest, build_request_event

    stamp = _stamp()
    request = WorkRequest(
        requester_principal="agent:orchestrator",
        requester_kind="agent",
        target_kind="principal",
        target_id="agent:researcher",
        work_kind="research",
        idempotency_key="pepe-research-request",
        objective="Investigate the anomaly and report the evidence",
    )
    event = build_request_event(request, observed_at=stamp, received_at=stamp, actor_kind="agent")
    with IntelligenceFabric(":memory:") as fabric:
        fabric.publish(event)
        rows = _rows(fabric)
    state = derive(rows)
    assert state["behavior"]["id"] == "deep_reasoning"
    assert state["cues"][-1]["behavior"] == "deep_reasoning"


def test_shadow_evidence_producer_drives_deep_reasoning():
    from icarus_engine.shadow_evidence_events import shadow_evidence_event

    stamp = _stamp()
    summary = {
        "schema": "icarus.real_price_shadow/1",
        "enabled": True,
        "execution_authorized": False,
        "asset": "MNQ",
        "status": "READY",
        "provenance": {"source": "pepe-test", "run": "pepe-run"},
    }
    event = shadow_evidence_event(summary, run_id="pepe-run",
                                  observed_at=stamp, received_at=stamp)
    with IntelligenceFabric(":memory:") as fabric:
        fabric.publish(event)
        rows = _rows(fabric)
    state = derive(rows)
    assert state["behavior"]["id"] == "deep_reasoning"
    assert state["counters"]["events"] == 1


def test_in_place_rewrite_with_same_prefix_and_head_forces_a_cold_fold(tmp_path):
    database = tmp_path / "fabric.db"
    with IntelligenceFabric(str(database)) as fabric:
        for index in range(40):
            fabric.publish(_event(event_type="system", title="s%d" % index,
                                  body="s body %d" % index))
    warm = snapshot(str(database))
    assert warm["counters"]["failures"] == 0 and warm["counters"]["events"] == 40
    raw = sqlite3.connect(str(database))
    try:
        for sequence in range(33, 41):
            row = raw.execute(
                "SELECT envelope_json FROM fabric_events WHERE sequence = ?", (sequence,)
            ).fetchone()
            envelope = json.loads(row[0])
            envelope["event_type"] = "anomaly"
            raw.execute("UPDATE fabric_events SET envelope_json = ? WHERE sequence = ?",
                        (json.dumps(envelope), sequence))
        raw.commit()
    finally:
        raw.close()
    after = snapshot(str(database))
    assert after["reset"] is True, "an in-place rewrite behind the prefix must reset the client"
    assert after["counters"]["failures"] == 8
    assert after["behavior"]["id"] == "frustration"
    assert after["fabric_id"] == warm["fabric_id"]


def test_rewrite_plus_append_cannot_serve_stale_counters(tmp_path):
    database = tmp_path / "fabric.db"
    with IntelligenceFabric(str(database)) as fabric:
        for index in range(40):
            fabric.publish(_event(event_type="system", title="s%d" % index,
                                  body="s body %d" % index))
    warm = snapshot(str(database))
    assert warm["counters"]["failures"] == 0
    raw = sqlite3.connect(str(database))
    try:
        row = raw.execute(
            "SELECT envelope_json FROM fabric_events WHERE sequence = 20"
        ).fetchone()
        envelope = json.loads(row[0])
        envelope["event_type"] = "anomaly"
        raw.execute("UPDATE fabric_events SET envelope_json = ? WHERE sequence = 20",
                    (json.dumps(envelope),))
        raw.commit()
    finally:
        raw.close()
    # The rewrite is followed by a real append, so the cached head and count
    # both grow: only the folded content hash can prove the memo is stale.
    with IntelligenceFabric(str(database)) as fabric:
        fabric.publish(_event(event_type="system", title="append", body="append"))
    after = snapshot(str(database))
    assert after["reset"] is True
    assert after["counters"]["events"] == 41
    assert after["counters"]["failures"] == 1
    assert after["fabric_id"] == warm["fabric_id"]


def test_cache_never_survives_a_replaced_fabric(tmp_path):
    database = tmp_path / "fabric.db"
    with IntelligenceFabric(str(database)) as fabric:
        for index in range(3):
            fabric.publish(_event(event_type="research", title="r%d" % index,
                                  body="r body %d" % index,
                                  payload={"transition": "completed"},
                                  evidence_ids=("evidence-%d" % index,)))
    warm = snapshot(str(database))
    assert warm["rank"]["xp"] == 9 and warm["counters"]["verified"] == 3
    database.unlink()
    with IntelligenceFabric(str(database)) as fabric:
        for index in range(5):
            fabric.publish(_event(event_type="claim", title="c%d" % index,
                                  body="c body %d" % index))
        cold = derive(_rows(fabric))
    after = snapshot(str(database))
    assert after["counters"] == cold["counters"]
    assert after["rank"] == cold["rank"]
    assert after["rank"]["xp"] == 0 and after["counters"]["verified"] == 0
    assert after["fabric_id"] and after["fabric_id"] != warm["fabric_id"]
    assert after["reset"] is True


def test_corrupt_envelopes_advance_the_cursor_instead_of_livelocking(tmp_path):
    database = tmp_path / "fabric.db"
    with IntelligenceFabric(str(database)) as fabric:
        for index in range(9):
            fabric.publish(_event(event_type="system", title="s%d" % index,
                                  body="s body %d" % index))
    raw = sqlite3.connect(str(database))
    try:
        raw.execute("UPDATE fabric_events SET envelope_json = '{'")
        raw.commit()
    finally:
        raw.close()
    first = snapshot(str(database), after_sequence=0)
    assert first["cues"] == []
    assert first["cue_cursor"] == 8 and first["pending"] is True
    second = snapshot(str(database), after_sequence=first["cue_cursor"])
    assert second["cue_cursor"] == 9 and second["pending"] is False
    assert second["counters"]["events"] == 0


def test_failure_cues_carry_the_real_streak(tmp_path):
    database = tmp_path / "fabric.db"
    with IntelligenceFabric(str(database)) as fabric:
        for index in range(3):
            fabric.publish(_event(event_type="risk", title="risk %d" % index,
                                  body="risk body %d" % index))
    state = snapshot(str(database), after_sequence=0)
    assert [cue["behavior"] for cue in state["cues"]] == ["debugging", "debugging", "frustration"]
    assert state["behavior"]["id"] == "frustration"


def test_backfilled_history_cannot_age_out_live_activity(tmp_path):
    database = tmp_path / "fabric.db"
    with IntelligenceFabric(str(database)) as fabric:
        fabric.publish(_event(event_type="system", age_seconds=5, title="live", body="live"))
        # Higher sequence, older timestamp: a backfill appended after live work.
        fabric.publish(_event(event_type="research", age_seconds=10_000,
                              title="backfill", body="backfill"))
    state = snapshot(str(database))
    assert state["behavior"]["id"] == "deep_reasoning", "the newest row still classifies"
    assert state["activity_age_seconds"] <= 60, (
        "an older backfilled record must not age out activity that is still live"
    )
    assert state["counters"]["events"] == 2


def test_freshness_follows_the_latest_event_not_behaviour_onset(tmp_path):
    database = tmp_path / "fabric.db"
    with IntelligenceFabric(str(database)) as fabric:
        fabric.publish(_event(event_type="system", age_seconds=1000))
        fabric.publish(_event(event_type="system", age_seconds=10))
    state = snapshot(str(database))
    assert state["behavior"]["id"] == "terminal_execution", "steady activity must not decay"
    assert state["activity_age_seconds"] <= 60
    assert state["last_activity_at"]


def test_replacement_with_a_shared_first_record_is_detected(tmp_path):
    database = tmp_path / "fabric.db"
    shared = dict(event_type="claim", title="same claim", body="same body",
                  observed_at="2026-12-01T00:00:00Z",
                  received_at="2026-12-01T00:00:00Z")
    with IntelligenceFabric(str(database)) as fabric:
        fabric.publish(_event(**shared))
        for index in range(2):
            fabric.publish(_event(event_type="research", title="ok%d" % index,
                                  body="ok body %d" % index,
                                  payload={"transition": "completed"},
                                  evidence_ids=("e%d" % index,)))
    warm = snapshot(str(database))
    assert warm["rank"]["xp"] == 6 and warm["counters"]["verified"] == 2
    database.unlink()
    with IntelligenceFabric(str(database)) as fabric:
        fabric.publish(_event(**shared))
        for index in range(2):
            fabric.publish(_event(event_type="anomaly", title="bad%d" % index,
                                  body="bad body %d" % index))
        cold = derive(_rows(fabric))
    after = snapshot(str(database))
    assert after["rank"]["xp"] == 0 and after["counters"]["verified"] == 0
    assert after["counters"]["failures"] == 2
    assert after["counters"] == cold["counters"] and after["rank"] == cold["rank"]
    assert after["fabric_id"] == warm["fabric_id"], (
        "the first record still names this origin; reset is what changes"
    )
    assert after["reset"] is True, "a shared first record must still signal the abandoned history"


def test_conventional_fabric_is_discovered_next_to_the_engine(tmp_path, monkeypatch):
    monkeypatch.delenv("ICARUS_FABRIC_DB", raising=False)
    with IntelligenceFabric(str(tmp_path / "intelligence_fabric.db")) as fabric:
        fabric.publish(_event(event_type="system"))
    from icarus_engine.pepe_ascension import fabric_path
    assert fabric_path(None, str(tmp_path)).endswith("intelligence_fabric.db")
    state = snapshot(base_dir=str(tmp_path))
    assert state["available"] is True and state["counters"]["events"] == 1