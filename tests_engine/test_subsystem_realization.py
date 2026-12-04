from __future__ import annotations

from pathlib import Path

from icarus_engine import brain
from icarus_engine import subsystem_realization as realization

ROOT = Path(__file__).resolve().parents[1]


def test_every_registered_subsystem_has_a_realization_status():
    audit = realization.audit_realization(ROOT)
    assert audit["subsystem_count"] == len(brain.SUBSYSTEMS)
    assert {row["id"] for row in audit["rows"]} == {
        str(item["id"]) for item in brain.SUBSYSTEMS
    }
    assert audit["counts"]["unexplained"] == 0
    assert audit["execution_authorized"] is False
    assert audit["production_decision_authorized"] is False


def test_committed_baseline_matches_the_live_fabric():
    result = realization.check_realization(ROOT)
    assert result["conformant"] is True, result["drift"]
    assert result["subsystem_count"] == len(brain.SUBSYSTEMS)
    assert result["counts"]["unexplained"] == 0


def test_audit_is_deterministic():
    first = realization.audit_realization(ROOT)
    second = realization.audit_realization(ROOT)
    assert first["audit_sha256"] == second["audit_sha256"]
    assert first["rows"] == second["rows"]


def test_baseline_pins_every_status_and_test_evidence():
    audit = realization.audit_realization(ROOT)
    baseline = realization.load_baseline()
    assert baseline["subsystem_count"] == audit["subsystem_count"]
    assert set(baseline["statuses"]) == {row["id"] for row in audit["rows"]}
    assert set(baseline["test_evidence"]) == set(baseline["statuses"])
    for row in audit["rows"]:
        assert baseline["statuses"][row["id"]] == row["status"]
        assert baseline["test_evidence"][row["id"]] == row["test_evidence"]


def test_registry_only_declarations_are_explained_and_unimplemented():
    audit = realization.audit_realization(ROOT)
    rows = {row["id"]: row for row in audit["rows"]}
    registry_only = {
        subsystem_id
        for subsystem_id, row in rows.items()
        if row["status"] == realization.REGISTRY_ONLY
    }
    assert registry_only == set(realization.REGISTRY_ONLY_REASONS)
    for subsystem_id in registry_only:
        assert rows[subsystem_id]["reason"].strip()
        assert rows[subsystem_id]["implementation_paths"] == []


def test_local_overrides_point_at_existing_evidence():
    registered = {str(item["id"]) for item in brain.SUBSYSTEMS}
    for subsystem_id, override in realization.LOCAL_OVERRIDES.items():
        assert subsystem_id in registered
        for relative in [*override["modules"], *override["tests"]]:
            assert (ROOT / relative).exists(), f"{subsystem_id} evidence missing: {relative}"


def test_references_do_not_match_inside_larger_words():
    # "ml" must not be satisfied by "html"; "data" must not be satisfied by "metadata".
    assert realization._pattern("ml").search("html") is None
    assert realization._pattern("data").search("metadata") is None
    assert realization._pattern("apex-omega").search("apex-omega") is not None
    assert realization._pattern("apex-omega").search("apex_omega") is None


def test_unknown_subsystem_is_unexplained():
    audit = realization.audit_realization(
        ROOT,
        subsystems=[
            {"id": "phantom-fixture", "title": "PHANTOM", "owner": "test", "job": ""}
        ],
    )
    assert audit["rows"][0]["status"] == realization.UNEXPLAINED
    assert audit["counts"]["unexplained"] == 1


def test_check_reports_unexplained_and_status_drift(monkeypatch):
    fake_audit = {
        "subsystem_count": 1,
        "counts": {
            "referenced": 0,
            "registry_only": 0,
            "unexplained": 1,
            "referenced_without_test": 0,
        },
        "rows": [
            {
                "id": "phantom-fixture",
                "title": "PHANTOM",
                "owner": "test",
                "status": realization.UNEXPLAINED,
                "implementation_paths": [],
                "test_paths": [],
                "test_evidence": False,
                "reason": "",
            }
        ],
        "audit_sha256": "0" * 64,
    }
    monkeypatch.setattr(realization, "audit_realization", lambda root=".": fake_audit)
    baseline = {
        "schema_version": realization.BASELINE_SCHEMA_VERSION,
        "subsystem_count": 1,
        "statuses": {"phantom-fixture": realization.REFERENCED},
        "test_evidence": {"phantom-fixture": False},
        "registry_only_reasons": {},
    }
    result = realization.check_realization(ROOT, baseline=baseline)
    assert result["conformant"] is False
    assert any("realization changed" in item for item in result["drift"])
    assert any("no local evidence" in item for item in result["drift"])


def test_check_requires_reason_for_registry_only(monkeypatch):
    fake_audit = {
        "subsystem_count": 1,
        "counts": {
            "referenced": 0,
            "registry_only": 1,
            "unexplained": 0,
            "referenced_without_test": 0,
        },
        "rows": [
            {
                "id": "phantom-fixture",
                "title": "PHANTOM",
                "owner": "test",
                "status": realization.REGISTRY_ONLY,
                "implementation_paths": [],
                "test_paths": [],
                "test_evidence": False,
                "reason": "",
            }
        ],
        "audit_sha256": "0" * 64,
    }
    monkeypatch.setattr(realization, "audit_realization", lambda root=".": fake_audit)
    baseline = {
        "schema_version": realization.BASELINE_SCHEMA_VERSION,
        "subsystem_count": 1,
        "statuses": {"phantom-fixture": realization.REGISTRY_ONLY},
        "test_evidence": {"phantom-fixture": False},
        "registry_only_reasons": {},
    }
    result = realization.check_realization(ROOT, baseline=baseline)
    assert result["conformant"] is False
    assert any("registry-only status requires a reason" in item for item in result["drift"])
