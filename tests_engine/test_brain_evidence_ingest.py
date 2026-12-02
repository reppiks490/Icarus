from __future__ import annotations

from datetime import datetime, timezone

import pytest

from icarus_engine.brain_evidence_ingest import ingest_decision_evidence

UTC = timezone.utc


def _payload(**overrides):
    payload = {
        "asset": "NQ",
        "feature_revision": "feature-r17",
        "evidence_sha256": "c" * 64,
        "decision_time": "2026-10-16T12:01:00Z",
        "decision_authorized": True,
        "sources": [
            {
                "source_id": "databento:NQ:ohlcv-1m",
                "provider": "databento",
                "event_time": "2026-10-16T12:00:00Z",
                "retrieved_at": "2026-10-16T12:00:00Z",
                "source_sha256": "a" * 64,
                "transformation_revision": "feature-r17",
                "required": True,
                "status": "verified",
                "max_age_seconds": 120,
            }
        ],
        "regime": {
            "label": "trend_high_vol",
            "confidence": 0.82,
            "observed_at": "2026-10-16T12:00:00Z",
            "model_revision": "regime-r9",
            "inputs_sha256": "b" * 64,
            "drift_state": "normal",
            "ood_state": "in_distribution",
        },
        "unresolved_validation_gates": [],
    }
    payload.update(overrides)
    return payload


def _now() -> datetime:
    return datetime(2026, 10, 16, 12, 2, tzinfo=UTC)


def test_valid_evidence_records_an_idempotent_advisory_event(tmp_path):
    first = ingest_decision_evidence(tmp_path, _payload(), now=_now())
    assert first["ok"] is True and first["blockers"] == []
    assert first["event_status"] == "verified" and first["idempotent"] is False
    assert first["advisory_only"] is True
    assert first["execution_authorized"] is False
    assert first["production_decision_authorized"] is False

    second = ingest_decision_evidence(tmp_path, _payload(), now=_now())
    assert second["ok"] is True and second["idempotent"] is True
    assert second["event_id"] == first["event_id"]

    journal = tmp_path / "audit" / "brain_events.jsonl"
    lines = [line for line in journal.read_text().splitlines() if line.strip()]
    assert len(lines) == 1

    import hashlib
    import json

    event = json.loads(lines[0])
    assert event["kind"] == "evidence"       # not a decision: nothing was decided
    details = event["details"]
    document = details["evidence"]
    assert document["sources"][0]["source_sha256"] == "a" * 64
    assert document["sources"][0]["transformation_revision"] == "feature-r17"
    assert document["regime"]["inputs_sha256"] == "b" * 64
    recomputed = hashlib.sha256(
        json.dumps(document, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    ).hexdigest()
    assert details["computed_evidence_sha256"] == recomputed
    assert len(recomputed) == 64


def test_event_kind_is_evidence_not_decision(tmp_path):
    import json

    result = ingest_decision_evidence(tmp_path, _payload(), now=_now())
    assert result["ok"] is True
    line = (tmp_path / "audit" / "brain_events.jsonl").read_text().splitlines()[0]
    assert json.loads(line)["kind"] == "evidence"


def test_lookahead_evidence_is_blocked_but_still_audited(tmp_path):
    payload = _payload()
    payload["sources"][0]["event_time"] = "2026-10-16T12:05:00Z"
    payload["sources"][0]["retrieved_at"] = "2026-10-16T12:05:00Z"
    result = ingest_decision_evidence(tmp_path, payload, now=_now())
    assert result["ok"] is False
    assert result["event_status"] == "blocked"
    assert any("after decision_time" in blocker for blocker in result["blockers"])
    assert result["event_id"]


def test_future_dated_decision_is_blocked_not_verified(tmp_path):
    payload = _payload(decision_time="2027-01-01T00:00:00Z")
    result = ingest_decision_evidence(tmp_path, payload, now=_now())
    assert result["ok"] is False
    assert result["event_status"] == "blocked"
    assert result["blockers"][0] == "decision_time is in the future at ingestion"


def test_naive_now_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        ingest_decision_evidence(tmp_path, _payload(), now=datetime(2026, 10, 16, 12, 2))


def test_missing_decision_authorization_blocks_instead_of_guessing(tmp_path):
    payload = _payload()
    payload.pop("decision_authorized")
    result = ingest_decision_evidence(tmp_path, payload, now=_now())
    assert result["ok"] is False
    assert any("decision authorization" in blocker for blocker in result["blockers"])


def test_stale_required_source_blocks(tmp_path):
    payload = _payload()
    payload["sources"][0]["event_time"] = "2026-10-16T11:50:00Z"
    payload["sources"][0]["retrieved_at"] = "2026-10-16T11:50:00Z"
    result = ingest_decision_evidence(tmp_path, payload, now=_now())
    assert result["ok"] is False
    assert any("stale" in blocker for blocker in result["blockers"])


def test_cli_exit_codes_are_fail_closed(tmp_path, capsys):
    import json

    from icarus_engine.cli import main

    path = tmp_path / "payload.json"
    path.write_text(json.dumps(_payload()))
    assert main(["evidence-record", str(path), "--base-dir", str(tmp_path)]) == 0

    blocked = _payload()
    blocked.pop("decision_authorized")
    path.write_text(json.dumps(blocked))
    assert main(["evidence-record", str(path), "--base-dir", str(tmp_path)]) == 1

    future = _payload(decision_time="2027-01-01T00:00:00Z")
    path.write_text(json.dumps(future))
    assert main(["evidence-record", str(path), "--base-dir", str(tmp_path)]) == 1

    path.write_text("not json")
    assert main(["evidence-record", str(path), "--base-dir", str(tmp_path)]) == 2


@pytest.mark.parametrize(
    "mutation",
    [
        lambda p: p.pop("asset"),
        lambda p: p.update(sources=[]),
        lambda p: p.update(decision_time="2026-10-16T12:01:00"),      # naive
        lambda p: p.update(decision_authorized="yes"),
        lambda p: p["sources"][0].update(required="yes"),
        lambda p: p["sources"][0].update(max_age_seconds="120"),
        lambda p: p["regime"].update(confidence="high"),
        lambda p: p.update(regime=[]),
    ],
)
def test_malformed_payloads_raise_before_writing(tmp_path, mutation):
    payload = _payload()
    mutation(payload)
    with pytest.raises(ValueError):
        ingest_decision_evidence(tmp_path, payload, now=_now())
    assert not (tmp_path / "audit" / "brain_events.jsonl").exists()
