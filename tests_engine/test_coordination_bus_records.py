"""Mirrored coordination records must stay schema-valid, indexed and secret-free.

The canonical bus (reppiks490/icarus-owner-actions) is not writable from this
workspace, so the DATA session records live in this repository as an explicit
local mirror. This test keeps that mirror self-checking: it applies a bounded
structural subset of the canonical coordination rules (identity, session
binding, enums, time ordering, target safety), verifies the index covers every
record, and refuses credential material. It is not a replacement for
`coordination_fabric validate`, which remains the authority.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re

import pytest

BUS = Path(__file__).parents[1] / "coordination" / "bus"
SESSION_SCHEMA = "icarus-coordination-session-v2"
EVENT_SCHEMA = "icarus-coordination-event-v2"
SUMMARY_SCHEMA = "icarus-coordination-summary-v2"
EVENT_TYPES = {"CLAIM", "HANDOFF", "UPDATE", "COMPLETE", "NOTE"}
MODES = {"independent", "coordinated"}
RESULTS = {"complete", "partial", "blocked"}
REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\Z")
EVENT_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9.:_-]{0,159}\Z")
PHASE = re.compile(r"[a-z0-9][a-z0-9._-]{0,95}\Z")
SECRETS = (
    re.compile(r"sk-[A-Za-z0-9]{12,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"(?i)(api[_-]?key|secret|password|access[_-]?token)\s*[:=]\s*[\"'][^\"']{8,}"),
)


def records(kind):
    return sorted((BUS / kind).rglob("*.json"))


def load(path):
    return json.loads(path.read_text())


def stamp(value):
    assert isinstance(value, str) and value.endswith("Z")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    assert parsed.tzinfo is not None
    return parsed


def safe_path(value):
    assert isinstance(value, str) and value and not value.startswith("/")
    parts = Path(value).parts
    assert ".." not in parts and "~" not in parts


def text(record, key):
    value = record.get(key)
    assert isinstance(value, str) and value.strip(), key
    return value


def sessions():
    return {path.stem: load(path) for path in records("sessions")}


def events():
    return [load(path) for path in records("events")]


def test_session_records_are_valid():
    found = sessions()
    assert found
    for stem, record in found.items():
        assert record["schema_version"] == SESSION_SCHEMA
        assert record["session_id"] == stem
        for key in ("actor", "model_family", "goal", "branch", "publication_channel",
                    "canonical_bus"):
            text(record, key)
        assert REPO.fullmatch(text(record, "home_repo"))
        assert record["pr"] is None or isinstance(record["pr"], int)
        assert stamp(record["started_at_utc"])
        assert type(record["stale_after_minutes"]) is int and record["stale_after_minutes"] > 0
        for key in ("capabilities", "initial_dependencies"):
            assert isinstance(record[key], list) and all(isinstance(v, str) for v in record[key])


def test_event_records_are_valid_and_bound_to_a_session():
    found = sessions()
    seen = set()
    for record in events():
        assert record["schema_version"] == EVENT_SCHEMA
        event_id = text(record, "event_id")
        assert EVENT_ID.fullmatch(event_id)
        assert event_id not in seen
        seen.add(event_id)
        assert record["session_id"] in found
        assert PHASE.fullmatch(text(record, "phase"))
        assert 0 < len(text(record, "summary")) <= 4000
        assert record["type"] in EVENT_TYPES
        assert stamp(record["at_utc"]) <= datetime.now(timezone.utc) + timedelta(minutes=5)
        assert record["coordination_mode"] in MODES
        assert isinstance(record["repos"], list) and record["repos"]
        for repo in record["repos"]:
            assert REPO.fullmatch(repo)
        assert isinstance(record["paths"], list)
        for path in record["paths"]:
            safe_path(path)
        assert isinstance(record["targets"], list)
        for target in record["targets"]:
            assert set(target) == {"repo", "path"}
            assert target["repo"] in record["repos"]
            safe_path(target["path"])
        for key in ("dependencies", "cooperates_with"):
            assert isinstance(record[key], list)
            assert all(isinstance(value, str) and value for value in record[key])
        assert isinstance(record["evidence"], list) and record["evidence"]
        assert all(isinstance(item, str) and item.strip() for item in record["evidence"])
        text(record, "next_action")


def test_summary_records_are_valid():
    found = sessions()
    for path in records("summaries"):
        record = load(path)
        assert record["schema_version"] == SUMMARY_SCHEMA
        assert record["session_id"] == path.stem and record["session_id"] in found
        assert record["result"] in RESULTS
        stamp(record["completed_at_utc"])
        text(record, "goal_result")
        assert isinstance(record["evidence"], list) and record["evidence"]
        assert all(isinstance(item, str) and item.strip() for item in record["evidence"])
        assert stamp(record["completed_at_utc"]) <= datetime.now(timezone.utc) + timedelta(minutes=5)
        assert isinstance(record["residual_blockers"], list)
        assert record["execution_authorized"] is False


def test_index_lists_every_mirrored_record():
    index = load(BUS / "INDEX.json")
    assert index["schema_version"] == "icarus-coordination-index-v1"
    assert index["publication_channel"] == "LOCAL_MIRROR_ONLY"
    assert index["session_id"] in sessions()
    listed = {index["session_record"], index["summary_record"], *index["events"]}
    actual = {path.relative_to(BUS.parents[1]).as_posix() for path in records("sessions")}
    actual |= {path.relative_to(BUS.parents[1]).as_posix() for path in records("events")}
    actual |= {path.relative_to(BUS.parents[1]).as_posix() for path in records("summaries")}
    assert listed == actual
    assert [path.name for path in records("events")] == [Path(p).name for p in index["events"]]


def test_mirrored_records_carry_no_credential_material():
    for path in records("."):
        payload = path.read_text()
        for pattern in SECRETS:
            assert not pattern.search(payload), path


def test_handoff_digest_is_indexed_and_addresses_every_role():
    digest = (BUS / "HANDOFF.md").read_text()
    assert "LOCAL_MIRROR_ONLY" in digest
    assert "relay" in digest.lower()
    for role in ("SCIENCE", "RELIABILITY", "INTEGRATION"):
        assert role in digest
    assert "execution_authorized=false" in digest
    index = load(BUS / "INDEX.json")
    assert index["handoff_digest"] == "coordination/bus/HANDOFF.md"
    assert (BUS.parents[1] / index["handoff_digest"]).is_file()
