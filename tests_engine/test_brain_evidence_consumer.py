from __future__ import annotations

from datetime import datetime, timezone

from icarus_engine.brain import brain_snapshot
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


def test_brain_snapshot_consumes_evidence_events(tmp_path):
    now = datetime(2026, 10, 16, 12, 2, tzinfo=UTC)
    assert ingest_decision_evidence(tmp_path, _payload(), now=now)["ok"] is True
    future = _payload(decision_time="2026-10-16T13:01:00Z")
    future["sources"][0]["event_time"] = "2026-10-16T13:00:00Z"
    future["sources"][0]["retrieved_at"] = "2026-10-16T13:00:00Z"
    future["regime"]["observed_at"] = "2026-10-16T13:00:00Z"
    assert ingest_decision_evidence(tmp_path, future, now=now)["ok"] is False

    snapshot = brain_snapshot(tmp_path)
    section = snapshot["evidence_ingest"]
    assert section["event_count"] == 2
    assert section["verified_count"] == 1
    assert section["blocked_count"] == 1
    assert section["authority"] == "advisory_only"
    assert section["execution_authorized"] is False
    assert section["production_decision_authorized"] is False
    row = section["assets"][0]
    assert row["asset"] == "NQ"
    assert row["blockers"] == ["decision_time is in the future at ingestion"]
    assert len(row["computed_evidence_sha256"]) == 64


def test_latest_evidence_uses_parsed_instants_not_lexical_order():
    from icarus_engine.brain import _evidence_ingest_status

    section = _evidence_ingest_status(
        [
            {
                "kind": "evidence",
                "status": "verified",
                "recorded_at": "2026-10-16T10:00:00Z",
                "details": {"asset": "NQ"},
            },
            {
                "kind": "evidence",
                "status": "blocked",
                "recorded_at": "2026-10-16T05:31:00-05:00",  # 10:31Z, later
                "details": {"asset": "NQ", "blockers": ["stale source"]},
            },
        ]
    )
    row = section["assets"][0]
    assert row["status"] == "blocked"
    assert row["recorded_at"] == "2026-10-16T05:31:00-05:00"


def test_brain_snapshot_reports_no_evidence_honestly(tmp_path):
    section = brain_snapshot(tmp_path)["evidence_ingest"]
    assert section == {
        "schema_version": "icarus-brain-evidence-ingest-status-v1",
        "event_count": 0,
        "verified_count": 0,
        "blocked_count": 0,
        "assets": [],
        "authority": "advisory_only",
        "execution_authorized": False,
        "production_decision_authorized": False,
    }
