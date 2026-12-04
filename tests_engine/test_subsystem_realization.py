from __future__ import annotations

from pathlib import Path

from icarus_engine import brain
from icarus_engine import subsystem_realization as realization

ROOT = Path(__file__).resolve().parents[1]


def _registered_ids() -> set[str]:
    return {str(item["id"]) for item in brain.SUBSYSTEMS}


def test_every_registered_subsystem_is_classified():
    evidence_ids = set(realization.EVIDENCE)
    reason_ids = set(realization.REGISTRY_ONLY_REASONS)
    assert evidence_ids | reason_ids == _registered_ids()
    assert evidence_ids & reason_ids == set()

    audit = realization.audit_realization(ROOT)
    assert audit["subsystem_count"] == len(brain.SUBSYSTEMS)
    assert {row["id"] for row in audit["rows"]} == _registered_ids()
    assert audit["counts"]["unexplained"] == 0
    assert audit["execution_authorized"] is False
    assert audit["production_decision_authorized"] is False


def test_committed_manifest_is_conformant():
    result = realization.check_realization(ROOT)
    assert result["conformant"] is True, result["drift"]
    assert result["subsystem_count"] == len(brain.SUBSYSTEMS)
    assert result["counts"]["unexplained"] == 0


def test_audit_is_deterministic():
    first = realization.audit_realization(ROOT)
    second = realization.audit_realization(ROOT)
    assert first["audit_sha256"] == second["audit_sha256"]
    assert first["rows"] == second["rows"]


def test_referenced_rows_name_existing_modules_and_tests():
    audit = realization.audit_realization(ROOT)
    referenced = [row for row in audit["rows"] if row["status"] == realization.REFERENCED]
    assert referenced
    for row in referenced:
        assert row["implementation_paths"], row["id"]
        assert row["reason"] == ""
        for relative in [*row["implementation_paths"], *row["test_paths"]]:
            assert (ROOT / relative).exists(), f"{row['id']} evidence missing: {relative}"
        assert row["test_evidence"] is bool(row["test_paths"])


def test_registry_only_rows_have_reasons_and_no_evidence():
    audit = realization.audit_realization(ROOT)
    registry_only = [
        row for row in audit["rows"] if row["status"] == realization.REGISTRY_ONLY
    ]
    assert registry_only
    for row in registry_only:
        assert row["reason"].strip(), row["id"]
        assert row["implementation_paths"] == []
        assert row["test_paths"] == []
        assert row["test_evidence"] is False


def test_common_words_are_not_used_as_evidence():
    assert realization.EVIDENCE["data"]["modules"] == (
        "icarus_engine/corpus.py",
        "icarus_engine/market_sources.py",
    )
    assert realization.EVIDENCE["ml"]["modules"] == ("icarus_engine/trainers",)
    for entry in realization.EVIDENCE.values():
        for relative in entry["modules"]:
            assert not relative.endswith("brain.py")
            assert not relative.endswith("brain_sync.py")


def test_check_reports_missing_evidence_path():
    evidence = dict(realization.EVIDENCE)
    evidence["aether"] = {
        "modules": ("icarus_engine/does-not-exist.py",),
        "tests": (),
    }
    result = realization.check_realization(ROOT, evidence=evidence)
    assert result["conformant"] is False
    assert any("evidence path missing" in item for item in result["drift"])


def test_check_reports_unclassified_subsystem():
    evidence = dict(realization.EVIDENCE)
    evidence.pop("aether")
    result = realization.check_realization(ROOT, evidence=evidence)
    assert result["conformant"] is False
    assert any("aether: no local evidence" in item for item in result["drift"])


def test_check_rejects_both_evidence_and_reason():
    evidence = dict(realization.EVIDENCE)
    evidence["athena"] = {
        "modules": ("icarus_engine/brain.py",),
        "tests": (),
    }
    result = realization.check_realization(ROOT, evidence=evidence)
    assert result["conformant"] is False
    assert any(
        "athena: has both local evidence and a registry-only reason" in item
        for item in result["drift"]
    )


def test_check_requires_registry_only_reason():
    evidence = dict(realization.EVIDENCE)
    evidence.pop("aether")
    reasons = dict(realization.REGISTRY_ONLY_REASONS)
    reasons["aether"] = "   "
    result = realization.check_realization(ROOT, evidence=evidence, reasons=reasons)
    assert result["conformant"] is False
    assert any("aether: registry-only status requires a reason" in item for item in result["drift"])


def test_contract_and_summary_match_the_audit():
    audit = realization.audit_realization(ROOT)
    contract = realization.realization_contract()
    summary = realization.realization_summary()
    assert set(contract) == _registered_ids()
    assert summary["available"] is True
    assert summary["referenced"] == audit["counts"]["referenced"]
    assert summary["registry_only"] == audit["counts"]["registry_only"]
    assert summary["referenced_without_test"] == audit["counts"]["referenced_without_test"]
    for subsystem_id, row in contract.items():
        assert row["status"] in {realization.REFERENCED, realization.REGISTRY_ONLY}
        assert isinstance(row["test_evidence"], bool)
        assert subsystem_id in _registered_ids()
