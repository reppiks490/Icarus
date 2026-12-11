from datetime import datetime, timezone
from typing import Any


from icarus_engine.mffu_qualification_evidence import (
    MAX_MANIFEST_WALK_NODES,
    SCHEMA_VERSION,
    validate_mffu_qualification_evidence,
)


NOW = "2026-12-11T12:00:00Z"
PROFILE = {
    "program": "Rapid",
    "stage": "Evaluation",
    "size_usd": 50000,
    "variant": "NEW_PURCHASE_ON_OR_AFTER_2026-12-08: default no DLL",
    "purchase_cohort": "NEW_PURCHASE_ON_OR_AFTER_2026-12-08",
}


def manifest() -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "captured_at": "2026-12-10T12:00:00Z",
        "nt_account_alias": "MFFU-EVAL-50K-SIM",
        "selected_profile": dict(PROFILE),
        "agreement": {
            "profile": dict(PROFILE),
            "effective_at": "2026-12-08T00:00:00Z",
            "expires_at": "2027-01-08T00:00:00Z",
            "observed_at": "2026-12-10T12:00:00Z",
            "document_sha256": "a" * 64,
            "terms_sha256": "b" * 64,
            "conflicts": [],
        },
        "sources": [
            {
                "source_id": "checkout-agreement-2026-12-08",
                "kind": "agreement",
                "uri": "https://myfundedfutures.com/mffu/agreement",
                "sha256": "a" * 64,
            },
            {
                "source_id": "mffu-rules-2026-12-11",
                "kind": "rules",
                "uri": "https://help.myfundedfutures.com/mffu/rules",
                "sha256": "b" * 64,
            },
        ],
        "owner_attestation": {
            "attested": True,
            "attested_at": "2026-12-10T12:00:00Z",
            "scope": "MFFU_EVALUATION_RULES_EVIDENCE",
        },
    }


def validate(
    value: dict[str, Any] | None = None,
    profile: dict[str, Any] | None = None,
    *,
    now: str | datetime = NOW,
) -> dict[str, Any]:
    return validate_mffu_qualification_evidence(
        manifest() if value is None else value,
        PROFILE if profile is None else profile,
        now=now,
    )


def test_complete_manifest_is_reviewable_but_never_authorized():
    result = validate()

    assert result["status"] == "RULES_EVIDENCE_REVIEWABLE"
    assert result["blockers"] == []
    assert result["nt_account_alias"] == "MFFU-EVAL-50K-SIM"
    assert result["firm_identity_verified"] is False
    assert result["execution_authorized"] is False
    assert result["new_intents_blocked"] is True


def test_result_is_deterministic_for_datetime_and_string_now():
    first = validate(now=NOW)
    second = validate(now=datetime(2026, 12, 11, 12, tzinfo=timezone.utc))

    assert first == second


def test_profile_mismatch_is_explicit_and_fail_closed():
    selected = dict(PROFILE)
    selected["size_usd"] = 25000

    result = validate(profile=selected)

    assert result["status"] == "UNVERIFIED"
    assert "SELECTED_PROFILE_MISMATCH" in result["blockers"]
    assert result["execution_authorized"] is False


def test_agreement_profile_mismatch_and_conflicting_terms_block():
    value = manifest()
    value["agreement"]["profile"]["variant"] = "Daily Loss Limit add-on: exact agreement required"
    value["agreement"]["conflicts"] = ["daily loss behavior differs across source documents"]

    result = validate(value)

    assert result["status"] == "UNVERIFIED"
    assert "AGREEMENT_PROFILE_MISMATCH" in result["blockers"]
    assert "CONFLICTING_TERMS" in result["blockers"]


def test_invalid_hashes_and_source_document_mismatch_block():
    value = manifest()
    value["agreement"]["terms_sha256"] = "not-a-digest"
    value["sources"][0]["sha256"] = "d" * 64

    result = validate(value)

    assert result["status"] == "UNVERIFIED"
    assert "EVIDENCE_DOCUMENT_HASH_INVALID" in result["blockers"]
    assert "SOURCE_DOCUMENT_HASH_MISMATCH" in result["blockers"]


def test_rules_source_digest_is_bound_to_terms_hash():
    value = manifest()
    value["sources"][1]["sha256"] = "d" * 64

    result = validate(value)

    assert result["status"] == "UNVERIFIED"
    assert "SOURCE_TERMS_HASH_MISMATCH" in result["blockers"]


def test_exactly_one_agreement_and_rules_source_is_required():
    value = manifest()
    value["sources"].append(dict(value["sources"][1]))

    result = validate(value)

    assert result["status"] == "UNVERIFIED"
    assert "SOURCE_SET_AMBIGUOUS" in result["blockers"]


def test_stale_and_expired_evidence_are_distinct_blockers():
    value = manifest()
    value["captured_at"] = "2026-11-01T12:00:00Z"
    value["agreement"]["observed_at"] = "2026-11-01T12:00:00Z"
    value["agreement"]["expires_at"] = "2026-12-01T00:00:00Z"
    value["owner_attestation"]["attested_at"] = "2026-11-01T12:00:00Z"

    result = validate(value)

    assert result["status"] == "UNVERIFIED"
    assert "EVIDENCE_EXPIRED" in result["blockers"]
    assert "EVIDENCE_STALE" in result["blockers"]
    assert "OWNER_ATTESTATION_STALE" in result["blockers"]


def test_owner_attestation_must_be_inside_effective_observation_window():
    value = manifest()
    value["owner_attestation"]["attested_at"] = "2026-12-07T23:59:59Z"

    result = validate(value)

    assert result["status"] == "UNVERIFIED"
    assert "OWNER_ATTESTATION_DATE_OUT_OF_RANGE" in result["blockers"]


def test_missing_owner_attestation_and_rules_source_block():
    value = manifest()
    value["owner_attestation"]["attested"] = False
    value["sources"] = [value["sources"][0]]

    result = validate(value)

    assert "OWNER_ATTESTATION_MISSING" in result["blockers"]
    assert "RULES_SOURCE_MISSING" in result["blockers"]


def test_unsupported_schema_version_and_fields_block():
    value = manifest()
    value["schema_version"] = "icarus.mffu-qualification-evidence/99"
    value["unexpected"] = "no extension fields"

    result = validate(value)

    assert result["status"] == "UNVERIFIED"
    assert "UNSUPPORTED_SCHEMA_FIELDS" in result["blockers"]
    assert "UNSUPPORTED_SCHEMA_VERSION" not in result["blockers"]
    assert "FORBIDDEN_SENSITIVE_OR_AUTHORITY_FIELD" not in result["blockers"]


def test_credentials_account_numbers_and_authority_booleans_are_rejected():
    value = manifest()
    value["owner_attestation"]["credential_token"] = "redacted"
    value["account_number"] = "12345678"

    result = validate(value)

    assert result["status"] == "UNVERIFIED"
    assert "FORBIDDEN_SENSITIVE_OR_AUTHORITY_FIELD" in result["blockers"]


def test_nt_alias_must_be_an_exact_non_secret_alias():
    value = manifest()
    value["nt_account_alias"] = " 12345678 "

    result = validate(value)

    assert result["status"] == "UNVERIFIED"
    assert result["nt_account_alias"] is None
    assert "NT_ACCOUNT_ALIAS_INVALID" in result["blockers"]


def test_arbitrary_verified_flag_cannot_make_manifest_reviewable():
    value = manifest()
    value["agreement"]["account_verified"] = True

    result = validate(value)

    assert result["status"] == "UNVERIFIED"
    assert "FORBIDDEN_SENSITIVE_OR_AUTHORITY_FIELD" in result["blockers"]
    assert result["firm_identity_verified"] is False
    assert result["execution_authorized"] is False


def test_date_and_owner_timestamp_mismatches_block():
    value = manifest()
    value["captured_at"] = "2026-12-10T12:00:01Z"
    value["owner_attestation"]["attested_at"] = "2026-12-12T12:00:00Z"

    result = validate(value)

    assert result["status"] == "UNVERIFIED"
    assert "EVIDENCE_TIMESTAMP_MISMATCH" in result["blockers"]
    assert "OWNER_ATTESTATION_FROM_FUTURE" in result["blockers"]


def test_duplicate_source_ids_are_conflicting_even_with_valid_hashes():
    value = manifest()
    value["sources"].append(dict(value["sources"][1]))

    result = validate(value)

    assert result["status"] == "UNVERIFIED"
    assert "CONFLICTING_SOURCE_DIGESTS" in result["blockers"]


def test_unhashable_stage_and_source_kind_fail_closed_without_raising():
    value = manifest()
    value["selected_profile"]["stage"] = ["Evaluation"]
    value["sources"][0]["kind"] = ["agreement"]

    result = validate(value)

    assert result["status"] == "UNVERIFIED"
    assert "PROFILE_TERMS_INVALID" in result["blockers"]
    assert "SOURCE_DESCRIPTOR_INVALID" in result["blockers"]


def test_deep_and_cyclic_shapes_fail_closed_without_recursion_error():
    deep = manifest()
    nested: list[Any] = []
    cursor = nested
    for _ in range(100):
        child: list[Any] = []
        cursor.append(child)
        cursor = child
    deep["unexpected"] = nested
    deep_result = validate(deep)

    cyclic = manifest()
    cycle: list[Any] = []
    cycle.append(cycle)
    cyclic["unexpected"] = cycle
    cyclic_result = validate(cyclic)

    assert deep_result["status"] == "UNVERIFIED"
    assert "EVIDENCE_SHAPE_DEPTH_EXCEEDED" in deep_result["blockers"]
    assert cyclic_result["status"] == "UNVERIFIED"
    assert "EVIDENCE_SHAPE_CYCLE" in cyclic_result["blockers"]


def test_source_uri_requires_official_https_authority_without_userinfo_or_port():
    for uri in (
        "https:///not-a-host",
        "https://help.myfundedfutures.com/mffu/rules?token=redacted",
        "https://help.myfundedfutures.com/mffu/rules?access_key=redacted",
        "https://help.myfundedfutures.com/mffu/rules#credential",
        "https://help.myfundedfutures.com.evil.test/rules",
        "https://help.myfundedfutures.com:/rules",
        "https://example.test/mffu/rules",
        "https://help.myfundedfutures.com:443/mffu/rules",
        "https://user:pass@help.myfundedfutures.com/mffu/rules",
    ):
        value = manifest()
        value["sources"][1]["uri"] = uri
        result = validate(value)
        assert result["status"] == "UNVERIFIED", uri
        assert "SOURCE_DESCRIPTOR_INVALID" in result["blockers"], uri


def test_no_io_contract_is_visible_in_fixed_output_fields():
    value = manifest()
    value["agreement"]["document_sha256"] = "e" * 64
    value["sources"][0]["sha256"] = "e" * 64

    result = validate(value)

    assert result["status"] == "RULES_EVIDENCE_REVIEWABLE"
    assert set(result) == {
        "schema_version",
        "status",
        "blockers",
        "nt_account_alias",
        "firm_identity_verified",
        "execution_authorized",
        "new_intents_blocked",
    }


def test_duplicate_source_kind_with_distinct_id_is_ambiguous():
    for kind_index in (0, 1):
        value = manifest()
        duplicate = dict(value["sources"][kind_index])
        duplicate["source_id"] = "distinct-id"
        value["sources"].append(duplicate)
        result = validate(value)
        assert result["status"] == "UNVERIFIED"
        assert "SOURCE_SET_AMBIGUOUS" in result["blockers"]


def test_attestation_window_boundaries_are_inclusive():
    for attested_at in ("2026-12-08T00:00:00Z", "2026-12-10T12:00:00Z"):
        value = manifest()
        value["owner_attestation"]["attested_at"] = attested_at
        assert validate(value)["status"] == "RULES_EVIDENCE_REVIEWABLE"


def test_attestation_after_observation_blocks_even_before_now():
    value = manifest()
    value["owner_attestation"]["attested_at"] = "2026-12-10T12:00:01Z"
    assert "OWNER_ATTESTATION_DATE_OUT_OF_RANGE" in validate(value)["blockers"]


def test_scalar_breadth_is_bounded_before_iteration():
    class UnwalkableList(list):
        def __iter__(self):
            raise AssertionError("oversized input must not be iterated")

    value = manifest()
    value["agreement"]["conflicts"] = UnwalkableList([None] * (MAX_MANIFEST_WALK_NODES + 1))
    result = validate(value)
    assert result["blockers"] == ["EVIDENCE_SHAPE_NODE_LIMIT_EXCEEDED"]
    assert result["execution_authorized"] is False


def test_cycles_inside_profile_stop_before_recursive_equality():
    value = manifest()
    selected = dict(PROFILE)
    left: list[Any] = []
    right: list[Any] = []
    left.append(left)
    right.append(right)
    value["selected_profile"]["variant"] = left
    selected["variant"] = right
    result = validate(value, selected)
    assert result["blockers"] == ["EVIDENCE_SHAPE_CYCLE"]


def test_caller_profile_is_bounded_before_schema_validation():
    selected = dict(PROFILE)
    selected["unexpected"] = [None] * (MAX_MANIFEST_WALK_NODES + 1)
    result = validate(profile=selected)
    assert result["blockers"] == ["EVIDENCE_SHAPE_NODE_LIMIT_EXCEEDED"]
