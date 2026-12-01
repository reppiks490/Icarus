from __future__ import annotations

import pytest

from icarus_engine.discovery_registry.contracts import (
    Candidate,
    CatalogSnapshot,
    PolicyDecision,
    PolicyState,
    QualificationEvent,
    QualificationState,
    assert_transition,
)


def test_catalog_snapshot_requires_pinned_commit_and_content_hash():
    with pytest.raises(ValueError):
        CatalogSnapshot(
            catalog_id="api-mega-list",
            upstream_repo="cporter202/API-mega-list",
            upstream_commit="main",
            upstream_path="README.md",
            content_sha256="x",
            retrieved_at="2026-10-11T00:00:00Z",
            parser_revision="v1",
        )


def test_authority_is_permanently_false():
    candidate = Candidate.minimum(
        candidate_id="a" * 64,
        canonical_name="Example",
        endpoint_or_tool_url="https://example.com",
    )
    assert candidate.execution_authorized is False
    assert candidate.production_decision_authorized is False


def test_illegal_lifecycle_jump_fails_closed():
    with pytest.raises(ValueError):
        assert_transition(QualificationState.DISCOVERED, QualificationState.PRODUCTION)


def test_numeric_quality_rejects_bool_nan_and_inf():
    for value in (True, float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError):
            Candidate.minimum(
                candidate_id="b" * 64,
                canonical_name="Bad numeric",
                endpoint_or_tool_url="https://example.com/x",
                source_quality=value,
            )


def test_production_data_policy_requires_recorded_license_and_tos_state():
    base = dict(candidate_id="c" * 64, canonical_name="Licensed vendor",
                endpoint_or_tool_url="https://api.massive.com/v3/aggs")
    for rights in ({}, {"license_state": "REVIEWED"}, {"tos_state": "REVIEWED"}):
        with pytest.raises(ValueError):
            Candidate.minimum(**base, policy_state=PolicyState.ALLOWED_PRODUCTION_DATA,
                              qualification_state=QualificationState.LICENSE_TOS_CHECKED, **rights)
    # Recorded rights without the licence/ToS qualification step are not enough.
    for state in (QualificationState.DISCOVERED, QualificationState.SCHEMA_PROFILED):
        with pytest.raises(ValueError):
            Candidate.minimum(**base, policy_state=PolicyState.ALLOWED_PRODUCTION_DATA,
                              qualification_state=state,
                              license_state="VENDOR-LICENSE-REF", tos_state="APPROVED-2026-12")
    allowed = Candidate.minimum(**base, policy_state=PolicyState.ALLOWED_PRODUCTION_DATA,
                               qualification_state=QualificationState.LICENSE_TOS_CHECKED,
                               license_state="VENDOR-LICENSE-REF", tos_state="APPROVED-2026-12")
    assert allowed.policy_state is PolicyState.ALLOWED_PRODUCTION_DATA
    assert allowed.execution_authorized is False


def test_production_data_policy_decision_requires_recorded_rights():
    with pytest.raises(ValueError):
        PolicyDecision(policy_state=PolicyState.ALLOWED_PRODUCTION_DATA,
                       reason_code="LICENSE_TOS_REVIEWED",
                       decided_at="2026-12-01T00:00:00Z")
    decision = PolicyDecision(policy_state=PolicyState.ALLOWED_PRODUCTION_DATA,
                              reason_code="LICENSE_TOS_REVIEWED",
                              decided_at="2026-12-01T00:00:00Z",
                              details={"license_state": "LIC-1", "tos_state": "TOS-1"})
    assert decision.production_decision_authorized is False


def test_license_tos_qualification_requires_cited_evidence():
    base = dict(candidate_id="e" * 64, occurred_at="2026-12-01T00:00:00Z")
    for evidence in ({}, {"evidence_ref": ""}, {"evidence_ref": "   "}):
        with pytest.raises(ValueError):
            QualificationEvent(**base, event_id="no-evidence",
                               old_state=QualificationState.SCHEMA_PROFILED,
                               new_state=QualificationState.LICENSE_TOS_CHECKED, **evidence)
    event = QualificationEvent(**base, event_id="with-evidence",
                               old_state=QualificationState.SCHEMA_PROFILED,
                               new_state=QualificationState.LICENSE_TOS_CHECKED,
                               evidence_ref="vendor-license-review-2026-12")
    assert event.new_state is QualificationState.LICENSE_TOS_CHECKED
    # Other adjacent steps do not require a citation.
    QualificationEvent(**base, event_id="access", old_state=QualificationState.DISCOVERED,
                       new_state=QualificationState.ACCESS_TESTED)


def test_blank_rights_state_is_rejected():
    for rights in ({"license_state": "   "}, {"tos_state": ""}):
        with pytest.raises(ValueError):
            Candidate.minimum(candidate_id="d" * 64, canonical_name="Blank rights",
                              endpoint_or_tool_url="https://example.com/x", **rights)
