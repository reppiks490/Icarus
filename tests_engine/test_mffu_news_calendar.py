from copy import deepcopy
from typing import Any

import pytest

from icarus_engine.mffu_news_calendar import (
    MAX_EVENTS,
    SNAPSHOT_SCHEMA,
    assess_mffu_news_calendar,
)
from icarus_engine.mffu_policy import resolve_mffu_program


NOW = "2026-12-12T12:00:00Z"
REQUIRED_START = "2026-12-12T10:00:00Z"
REQUIRED_END = "2026-12-12T14:00:00Z"
PADDED_START = "2026-12-12T09:58:00Z"
PADDED_END = "2026-12-12T14:02:00Z"
SOURCE = "synthetic-calendar"


def _event(
    event_id: str = "release-1",
    *,
    revision: Any = 1,
    scheduled_at_utc: str = "2026-12-12T12:00:00Z",
    category: str = "OTHER",
    applicability: str = "ALL_TRADERS",
    status: str = "SCHEDULED",
) -> dict[str, Any]:
    return {
        "event_id": event_id,
        "revision": revision,
        "scheduled_at_utc": scheduled_at_utc,
        "category": category,
        "applicability": applicability,
        "status": status,
    }


def _snapshot(
    events: Any = (),
    *,
    sequence: Any = 1,
    fetched_at_utc: Any = "2026-12-12T11:59:00Z",
    source_as_of_utc: Any | None = None,
    coverage_start_utc: Any = PADDED_START,
    coverage_end_utc: Any = PADDED_END,
    complete: Any = True,
) -> dict[str, Any]:
    return {
        "schema_version": SNAPSHOT_SCHEMA,
        "source_id": SOURCE,
        "sequence": sequence,
        "fetched_at_utc": fetched_at_utc,
        "source_as_of_utc": (
            fetched_at_utc if source_as_of_utc is None else source_as_of_utc
        ),
        "coverage_start_utc": coverage_start_utc,
        "coverage_end_utc": coverage_end_utc,
        "complete": complete,
        "events": list(events),
    }


def _profile(
    program: str = "Builder",
    stage: str = "Evaluation",
    size: int = 50000,
    variant: str = "Default MLL",
    *,
    purchase_cohort: str | None = None,
) -> dict[str, Any]:
    profile: dict[str, Any] = {
        "program": program,
        "stage": stage,
        "size_usd": size,
        "variant": variant,
    }
    if purchase_cohort is not None:
        profile["purchase_cohort"] = purchase_cohort
    result = resolve_mffu_program(profile)
    assert result["limits"] is not None, result["blockers"]
    return result


def _assess(
    current: Any,
    previous: Any,
    *,
    profile: Any = None,
    now_utc: Any = NOW,
    required_start: Any = REQUIRED_START,
    required_end: Any = REQUIRED_END,
    trusted: Any = (SOURCE,),
    complete_sources: Any = (SOURCE,),
    max_age: Any = 3600,
    reconciled: Any = None,
) -> dict[str, Any]:
    return assess_mffu_news_calendar(
        current,
        previous_snapshot=previous,
        resolved_profile=profile or _profile(),
        now_utc=now_utc,
        required_coverage_start_utc=required_start,
        required_coverage_end_utc=required_end,
        trusted_source_ids=trusted,
        complete_coverage_source_ids=complete_sources,
        max_age_seconds=max_age,
        reconciled_event_revisions=reconciled,
    )


def _unchanged_pair(events: Any = (), *, now: Any = NOW) -> dict[str, Any]:
    previous = _snapshot(events, sequence=1, fetched_at_utc="2026-12-12T11:58:00Z")
    current = _snapshot(events, sequence=2, fetched_at_utc="2026-12-12T11:59:00Z")
    return _assess(current, previous, now_utc=now)


def test_empty_complete_calendar_requires_explicit_trust_completeness_and_freshness():
    previous = _snapshot(sequence=1)
    current = _snapshot(sequence=2)

    unconfigured = assess_mffu_news_calendar(
        current,
        previous_snapshot=previous,
        resolved_profile=_profile(),
        now_utc=NOW,
        required_coverage_start_utc=REQUIRED_START,
        required_coverage_end_utc=REQUIRED_END,
    )
    assert "CALENDAR_SOURCE_TRUST_UNCONFIGURED" in unconfigured["blockers"]
    assert "CALENDAR_ALL_RELEASE_COMPLETENESS_NOT_QUALIFIED" in unconfigured["blockers"]
    assert "CALENDAR_FRESHNESS_POLICY_UNCONFIGURED" in unconfigured["blockers"]
    assert unconfigured["snapshot_contract_valid"] is False
    assert unconfigured["windows"] is None
    assert unconfigured["new_intents_blocked"] is True
    assert unconfigured["execution_authorized"] is False

    trusted_empty = _assess(current, previous)
    assert trusted_empty["snapshot_contract_valid"] is True
    assert trusted_empty["assessment_valid"] is True
    assert trusted_empty["windows"] == []
    assert trusted_empty["active_window_event_ids"] == []
    assert trusted_empty["new_intents_blocked"] is True
    assert trusted_empty["execution_authorized"] is False
    assert trusted_empty["provider_qualified"] is False
    assert trusted_empty["account_qualified"] is False
    assert trusted_empty["positions_and_working_orders_verified"] is False


def test_previous_snapshot_is_required_and_never_authorizes():
    result = _assess(_snapshot(sequence=2), None)

    assert "CALENDAR_PREVIOUS_SNAPSHOT_REQUIRED" in result["blockers"]
    assert result["assessment_valid"] is False
    assert result["windows"] is None
    assert result["new_intents_blocked"] is True
    assert result["execution_authorized"] is False


@pytest.mark.parametrize(
    ("current", "options"),
    [
        (_snapshot(sequence=2), {"trusted": ()}),
        (_snapshot(sequence=2), {"complete_sources": ()}),
        (_snapshot(sequence=2), {"max_age": None}),
        (_snapshot(sequence=1), {}),
    ],
)
def test_invalid_trust_completeness_freshness_or_continuity_makes_windows_unavailable(
    current, options
):
    result = _assess(current, _snapshot(sequence=1), **options)

    assert result["windows"] is None
    assert result["new_intents_blocked"] is True
    assert result["execution_authorized"] is False


def test_invalid_now_utc_is_reported_and_windows_are_unavailable():
    result = _assess(
        _snapshot(sequence=2),
        _snapshot(sequence=1),
        now_utc="2026-12-12T12:00:00",
    )

    assert "INVALID_NOW_UTC" in result["blockers"]
    assert result["windows"] is None
    assert result["execution_authorized"] is False


@pytest.mark.parametrize(
    ("required_start", "required_end"),
    [
        pytest.param(
            "0001-01-01T00:00:00Z",
            "0001-01-01T00:10:00Z",
            id="padding-underflows-minimum-date",
        ),
        pytest.param(
            "9999-12-31T23:50:00Z",
            "9999-12-31T23:59:00Z",
            id="padding-overflows-maximum-date",
        ),
    ],
)
def test_required_coverage_padding_overflow_fails_closed(
    required_start: str,
    required_end: str,
) -> None:
    previous = _snapshot(sequence=1)
    current = _snapshot(sequence=2)

    result = _assess(
        current,
        previous,
        required_start=required_start,
        required_end=required_end,
    )

    assert "INVALID_REQUIRED_COVERAGE_WINDOW" in result["blockers"]
    assert result["windows"] is None
    assert result["active_window_event_refs"] is None
    assert result["execution_authorized"] is False


@pytest.mark.parametrize(
    ("required_start", "required_end"),
    [
        pytest.param("0001-01-01T00:00:00Z", "invalid", id="minimum-start-with-invalid-end"),
        pytest.param("invalid", "9999-12-31T23:59:00Z", id="maximum-end-with-invalid-start"),
    ],
)
def test_malformed_required_endpoint_never_pads_the_other_extreme(
    required_start: str, required_end: str,
) -> None:
    result = _assess(
        _snapshot(sequence=2),
        _snapshot(sequence=1),
        required_start=required_start,
        required_end=required_end,
    )

    assert "INVALID_REQUIRED_COVERAGE_WINDOW" in result["blockers"]
    assert result["windows"] is None
    assert result["active_window_event_refs"] is None
    assert result["execution_authorized"] is False


@pytest.mark.parametrize(
    ("old_timestamp", "coverage_start", "coverage_end"),
    [
        pytest.param(
            "0001-01-01T00:00:00Z",
            "0001-01-01T00:00:00Z",
            PADDED_END,
            id="old-revision-underflows-t-minus-2",
        ),
        pytest.param(
            "9999-12-31T23:59:00Z",
            PADDED_START,
            "9999-12-31T23:59:59Z",
            id="old-revision-overflows-t-plus-2",
        ),
    ],
)
def test_unrepresentable_old_revision_window_fails_closed(
    old_timestamp: str, coverage_start: str, coverage_end: str,
) -> None:
    previous = _snapshot(
        [_event(revision=1, scheduled_at_utc=old_timestamp)],
        sequence=1,
        coverage_start_utc=coverage_start,
        coverage_end_utc=coverage_end,
    )
    current = _snapshot(
        [_event(revision=2, scheduled_at_utc="2026-12-12T12:30:00Z")],
        sequence=2,
    )

    result = _assess(current, previous)

    assert "CALENDAR_EVENT_WINDOW_PADDING_INVALID" in result["blockers"]
    assert result["windows"] is None
    assert result["active_window_event_refs"] is None
    assert result["execution_authorized"] is False


@pytest.mark.parametrize("timestamp", [
    "2026-12-12T11:59:00",
    "2026-12-12T11:59:00+00:00",
    "2026-12-12T12:59:00+01:00",
    "not-a-timestamp",
])
def test_snapshot_timestamps_must_be_normalized_utc_z_strings(timestamp):
    current = _snapshot(sequence=2, fetched_at_utc=timestamp)
    previous = _snapshot(sequence=1)

    result = _assess(current, previous)

    assert "CALENDAR_TIMESTAMP_INVALID" in result["blockers"]
    assert result["execution_authorized"] is False


@pytest.mark.parametrize(
    ("field", "expected_blocker"),
    [
        ("source_as_of_utc", "CALENDAR_TIMESTAMP_INVALID"),
        ("coverage_start_utc", "CALENDAR_COVERAGE_TIMESTAMP_INVALID"),
        ("coverage_end_utc", "CALENDAR_COVERAGE_TIMESTAMP_INVALID"),
    ],
)
def test_every_snapshot_time_field_rejects_naive_or_offset_timestamps(field, expected_blocker):
    current = _snapshot(sequence=2, **{field: "2026-12-12T12:00:00+00:00"})
    previous = _snapshot(sequence=1)

    result = _assess(current, previous)

    assert expected_blocker in result["blockers"]
    assert result["snapshot_contract_valid"] is False
    assert result["execution_authorized"] is False


def test_event_timestamp_must_be_normalized_utc_z_string():
    event = _event(scheduled_at_utc="2026-12-12T12:00:00+00:00")
    result = _unchanged_pair((event,))

    assert "CALENDAR_EVENT_TIMESTAMP_INVALID" in result["blockers"]
    assert result["execution_authorized"] is False


def test_schema_rejects_unknown_fields_duplicate_event_ids_and_boolean_revisions():
    previous = _snapshot(sequence=1)
    current = _snapshot(
        [
            _event("duplicate"),
            _event("duplicate", revision=2),
            _event("boolean-revision", revision=True),
        ],
        sequence=2,
    )
    current["unrecognized"] = "must not be silently ignored"

    result = _assess(current, previous)

    assert "CALENDAR_SNAPSHOT_SCHEMA_INVALID" in result["blockers"]
    assert result["snapshot_contract_valid"] is False
    assert result["execution_authorized"] is False


def test_duplicate_ids_and_non_integer_event_revisions_fail_closed():
    previous = _snapshot(sequence=1)
    current = _snapshot(
        [
            _event("same"),
            _event("same", revision=2),
            _event("bool-revision", revision=True),
            _event("float-revision", revision=1.0),
        ],
        sequence=2,
    )

    result = _assess(current, previous)

    assert "CALENDAR_EVENT_ID_DUPLICATE" in result["blockers"]
    assert "CALENDAR_EVENT_REVISION_INVALID" in result["blockers"]
    assert result["snapshot_contract_valid"] is False


def test_source_sequence_must_be_a_strictly_increasing_integer():
    previous = _snapshot(sequence=2)
    replay = _snapshot(sequence=2)
    boolean_sequence = _snapshot(sequence=True)

    replay_result = _assess(replay, previous)
    boolean_result = _assess(boolean_sequence, previous)

    assert "CALENDAR_SOURCE_SEQUENCE_REPLAY_OR_REGRESSION" in replay_result["blockers"]
    assert "CALENDAR_SOURCE_SEQUENCE_INVALID" in boolean_result["blockers"]
    assert replay_result["execution_authorized"] is False
    assert boolean_result["execution_authorized"] is False


def test_source_as_of_regression_is_blocked_even_when_sequence_increases():
    previous = _snapshot(
        sequence=1,
        fetched_at_utc="2026-12-12T11:58:00Z",
        source_as_of_utc="2026-12-12T11:58:00Z",
    )
    current = _snapshot(
        sequence=2,
        fetched_at_utc="2026-12-12T11:59:00Z",
        source_as_of_utc="2026-12-12T11:57:00Z",
    )

    result = _assess(current, previous)

    assert "CALENDAR_SOURCE_AS_OF_REGRESSION" in result["blockers"]
    assert result["execution_authorized"] is False


def test_fetch_time_regression_blocks_even_when_sequence_and_source_as_of_increase():
    previous = _snapshot(
        sequence=1,
        fetched_at_utc="2026-12-12T11:59:00Z",
        source_as_of_utc="2026-12-12T11:56:00Z",
    )
    current = _snapshot(
        sequence=2,
        fetched_at_utc="2026-12-12T11:58:00Z",
        source_as_of_utc="2026-12-12T11:57:00Z",
    )

    result = _assess(current, previous)

    assert set(result["blockers"]) == {
        "CALENDAR_FETCH_TIME_REGRESSION",
        "MFFU_CALENDAR_CONTRACT_DOES_NOT_AUTHORIZE_ORDERS",
    }
    assert result["assessment_valid"] is False
    assert result["windows"] is None
    assert result["active_window_event_ids"] is None
    assert result["active_window_event_refs"] is None
    assert result["execution_authorized"] is False


@pytest.mark.parametrize(
    ("fetched_at_utc", "source_as_of_utc", "expected_blockers"),
    [
        (
            "2026-12-12T11:59:00Z",
            "2026-12-12T11:59:30Z",
            ("CALENDAR_SOURCE_REVISION_FROM_FUTURE",),
        ),
        (
            "2026-12-12T12:00:01Z",
            "2026-12-12T12:00:01Z",
            ("CALENDAR_TIMESTAMP_IN_FUTURE",),
        ),
        (
            "2026-12-12T11:59:00Z",
            "2026-12-12T12:00:01Z",
            (
                "CALENDAR_SOURCE_REVISION_FROM_FUTURE",
                "CALENDAR_TIMESTAMP_IN_FUTURE",
            ),
        ),
    ],
    ids=("as-of-after-fetch", "fetch-after-now", "as-of-after-now"),
)
def test_future_source_timestamps_fail_closed(
    fetched_at_utc: str,
    source_as_of_utc: str,
    expected_blockers: tuple[str, ...],
):
    previous = _snapshot(
        sequence=1,
        fetched_at_utc="2026-12-12T11:58:00Z",
        source_as_of_utc="2026-12-12T11:58:00Z",
    )
    current = _snapshot(
        [_event()],
        sequence=2,
        fetched_at_utc=fetched_at_utc,
        source_as_of_utc=source_as_of_utc,
    )

    result = _assess(current, previous, now_utc=NOW)

    for blocker in expected_blockers:
        assert blocker in result["blockers"]
    assert result["snapshot_contract_valid"] is False
    assert result["windows"] is None
    assert result["active_window_event_ids"] is None
    assert result["active_window_event_refs"] is None
    assert result["new_intents_blocked"] is True
    assert result["execution_authorized"] is False


def test_coverage_must_include_required_session_horizon_and_both_120_second_pads():
    accepted = _snapshot(
        sequence=2,
        coverage_start_utc=PADDED_START,
        coverage_end_utc=PADDED_END,
    )
    previous = _snapshot(
        sequence=1,
        coverage_start_utc=PADDED_START,
        coverage_end_utc=PADDED_END,
    )
    assert _assess(accepted, previous)["snapshot_contract_valid"] is True

    short_by_one_second = _snapshot(
        sequence=2,
        coverage_start_utc=PADDED_START,
        coverage_end_utc="2026-12-12T14:01:59Z",
    )
    result = _assess(short_by_one_second, previous)

    assert "CALENDAR_COVERAGE_INCOMPLETE_WITH_NEWS_PADDING" in result["blockers"]
    assert result["snapshot_contract_valid"] is False


@pytest.mark.parametrize(
    ("required_start", "required_end"),
    [
        ("2026-12-12T12:00:01Z", REQUIRED_END),
        (REQUIRED_START, "2026-12-12T11:59:59Z"),
        (REQUIRED_START, "2026-12-12T11:00:00Z"),
    ],
    ids=("before-start", "after-end", "release-beyond-padded-horizon"),
)
def test_now_outside_requested_interval_makes_windows_unavailable(required_start, required_end):
    event = _event(scheduled_at_utc=NOW)
    result = _assess(
        _snapshot([event], sequence=2),
        _snapshot([event], sequence=1),
        required_start=required_start,
        required_end=required_end,
    )

    assert "CALENDAR_NOW_OUTSIDE_REQUIRED_COVERAGE" in result["blockers"]
    assert result["assessment_valid"] is False
    assert result["windows"] is None
    assert result["active_window_event_ids"] is None
    assert result["active_window_event_refs"] is None
    assert result["new_intents_blocked"] is True
    assert result["execution_authorized"] is False


@pytest.mark.parametrize(
    ("required_start", "required_end"),
    [(NOW, REQUIRED_END), (REQUIRED_START, NOW)],
)
def test_requested_interval_includes_both_endpoints(required_start, required_end):
    event = _event(scheduled_at_utc=NOW)
    result = _assess(
        _snapshot([event], sequence=2),
        _snapshot([event], sequence=1),
        required_start=required_start,
        required_end=required_end,
    )

    assert "CALENDAR_NOW_OUTSIDE_REQUIRED_COVERAGE" not in result["blockers"]
    assert result["active_window_event_ids"] == ["release-1"]
    assert result["active_window_event_refs"] == ["release-1@1:current"]
    assert result["execution_authorized"] is False


def test_incomplete_or_stale_snapshot_blocks_even_when_events_are_empty():
    previous = _snapshot(sequence=1)
    incomplete = _snapshot(sequence=2, complete=False)
    stale = _snapshot(
        sequence=2,
        fetched_at_utc="2026-12-12T10:00:00Z",
        source_as_of_utc="2026-12-12T10:00:00Z",
    )

    incomplete_result = _assess(incomplete, previous)
    stale_result = _assess(stale, previous, max_age=60)

    assert "CALENDAR_COVERAGE_NOT_EXPLICITLY_COMPLETE" in incomplete_result["blockers"]
    assert "CALENDAR_SNAPSHOT_STALE" in stale_result["blockers"]
    assert incomplete_result["execution_authorized"] is False
    assert stale_result["execution_authorized"] is False


@pytest.mark.parametrize("max_age", [None, 0, -1, float("nan"), float("inf"), True])
def test_unconfigured_or_invalid_freshness_policy_fails_closed(max_age):
    result = _assess(_snapshot(sequence=2), _snapshot(sequence=1), max_age=max_age)

    assert "CALENDAR_FRESHNESS_POLICY_UNCONFIGURED" in result["blockers"]
    assert result["execution_authorized"] is False
    assert result["new_intents_blocked"] is True


@pytest.mark.parametrize(
    ("now", "active"),
    [
        ("2026-12-12T11:57:59Z", False),
        ("2026-12-12T11:58:00Z", True),
        ("2026-12-12T12:02:00Z", True),
        ("2026-12-12T12:02:01Z", False),
    ],
)
def test_universal_account_wide_news_window_has_inclusive_t2_and_tplus2_edges(now, active):
    event = _event(category="OTHER", applicability="ALL_TRADERS")
    previous = _snapshot(
        [event], sequence=1, fetched_at_utc="2026-12-12T11:56:00Z"
    )
    current = _snapshot(
        [event], sequence=2, fetched_at_utc="2026-12-12T11:57:00Z"
    )
    result = _assess(current, previous, now_utc=now)

    assert bool(result["active_window_event_ids"]) is active
    assert (
        "MFFU_ALL_RELEASE_T2_TPLUS2_NO_POSITION_OR_ORDER_WINDOW" in result["blockers"]
    ) is active
    assert result["new_intents_blocked"] is True
    assert result["execution_authorized"] is False


def test_universal_window_is_not_filtered_by_instrument_root():
    event = _event(
        category="T1_ALL_TRADERS",
        applicability="ALL_TRADERS",
    )
    result = _unchanged_pair((event,))

    assert result["active_window_event_ids"] == ["release-1"]
    assert "MFFU_ALL_RELEASE_T2_TPLUS2_NO_POSITION_OR_ORDER_WINDOW" in result["blockers"]
    assert result["execution_authorized"] is False


@pytest.mark.parametrize(
    ("program", "stage", "size", "variant", "prohibited"),
    [
        ("Builder", "Evaluation", 50000, "Default MLL", False),
        ("Rapid", "Evaluation", 25000, "Default: no Daily Loss Limit", False),
        ("Rapid", "Sim Funded", 25000, "Default: no Daily Loss Limit", True),
        ("Pro", "Sim Funded", 50000, "Default / no add-on", True),
    ],
)
def test_t1_stage_restriction_uses_resolved_program_stage_metadata(
    program: str, stage: str, size: int, variant: str, prohibited: bool
) -> None:
    event = _event(
        scheduled_at_utc="2026-12-12T12:10:00Z",
        category="T1_ALL_TRADERS",
        applicability="ALL_TRADERS",
    )
    result = _assess(
        _snapshot([event], sequence=2),
        _snapshot([event], sequence=1, fetched_at_utc="2026-12-12T11:58:00Z"),
        profile=_profile(program, stage, size, variant),
    )

    assert result["active_window_event_ids"] == []
    assert ("release-1" in result["restricted_t1_event_ids"]) is prohibited
    assert result["t1_scope_unqualified_event_ids"] == []
    assert "MFFU_T1_RESTRICTION_SCOPE_UNQUALIFIED" not in result["blockers"]
    assert "MFFU_T1_PRODUCT_SCOPE_UNQUALIFIED" not in result["blockers"]
    assert "MFFU_ALL_RELEASE_T2_TPLUS2_NO_POSITION_OR_ORDER_WINDOW" not in result["blockers"]
    assert result["new_intents_blocked"] is True
    assert result["execution_authorized"] is False


def test_unresolved_t1_category_change_preserves_previous_restriction_metadata() -> None:
    old_event = _event(
        revision=1,
        category="T1_ALL_TRADERS",
        applicability="ALL_TRADERS",
    )
    current_event = _event(
        revision=2,
        scheduled_at_utc="2026-12-12T12:30:00Z",
        category="OTHER",
        applicability="ALL_TRADERS",
    )
    previous = _snapshot(
        [old_event],
        sequence=1,
        fetched_at_utc="2026-12-12T11:58:00Z",
    )
    current = _snapshot([current_event], sequence=2)

    result = _assess(
        current,
        previous,
        profile=_profile("Pro", "Sim Funded", 50000, "Default / no add-on"),
    )

    assert result["unresolved_event_ids"] == ["release-1"]
    assert result["active_window_event_ids"] == ["release-1"]
    assert result["restricted_t1_event_ids"] == ["release-1"]
    assert "MFFU_T1_NEWS_PROHIBITED_FOR_RESOLVED_STAGE" in result["blockers"]
    assert result["execution_authorized"] is False


@pytest.mark.parametrize(
    ("selection", "overrides"),
    [
        pytest.param(
            ("Rapid", "Evaluation", 25000, "Default: no Daily Loss Limit", None),
            {"tier1_news_allowed": False},
            id="forged-tier1-flag",
        ),
        pytest.param(
            ("Rapid", "Evaluation", 25000, "Default: no Daily Loss Limit", None),
            {"program": "Builder", "variant": "Default MLL", "tier1_news_allowed": False},
            id="forged-program-identity",
        ),
        pytest.param(
            ("Rapid", "Evaluation", 25000, "Default: no Daily Loss Limit", None),
            {"stage": "Sim Funded", "tier1_news_allowed": False},
            id="forged-stage-identity",
        ),
        pytest.param(
            ("Rapid", "Evaluation", 25000, "Default: no Daily Loss Limit", None),
            {
                "size_usd": 50000,
                "purchase_cohort": "NEW_PURCHASE_ON_OR_AFTER_2026-12-08",
                "tier1_news_allowed": False,
            },
            id="forged-size-and-cohort",
        ),
        pytest.param(
            (
                "Rapid", "Evaluation", 50000, "Default: no Daily Loss Limit",
                "NEW_PURCHASE_ON_OR_AFTER_2026-12-08",
            ),
            {
                "purchase_cohort": "LEGACY_ACCOUNT_PRE_2026-12-08",
                "tier1_news_allowed": False,
            },
            id="forged-purchase-cohort",
        ),
        pytest.param(
            ("Rapid", "Evaluation", 25000, "Default: no Daily Loss Limit", None),
            {
                "variant": "Daily Loss Limit add-on: exact agreement required",
                "tier1_news_allowed": False,
            },
            id="forged-variant-identity",
        ),
    ],
)
def test_forged_resolver_limits_cannot_drive_t1_stage_decisions(
    selection: tuple[str, str, int, str, str | None],
    overrides: dict[str, Any],
) -> None:
    program, stage, size, variant, purchase_cohort = selection
    forged_resolution = deepcopy(
        _profile(program, stage, size, variant, purchase_cohort=purchase_cohort)
    )
    forged_resolution["limits"].update(overrides)
    event = _event(
        scheduled_at_utc="2026-12-12T12:10:00Z",
        category="T1_ALL_TRADERS",
        applicability="ALL_TRADERS",
    )

    result = _assess(
        _snapshot([event], sequence=2),
        _snapshot([event], sequence=1, fetched_at_utc="2026-12-12T11:58:00Z"),
        profile=forged_resolution,
    )

    assert "EXACT_MFFU_PROFILE_RESOLUTION_MISMATCH" in result["blockers"]
    assert result["assessment_valid"] is False
    assert result["restricted_t1_event_ids"] == []
    assert result["t1_scope_unqualified_event_ids"] == []
    assert "MFFU_T1_NEWS_PROHIBITED_FOR_RESOLVED_STAGE" not in result["blockers"]
    assert "MFFU_T1_RESTRICTION_SCOPE_UNQUALIFIED" not in result["blockers"]
    assert result["new_intents_blocked"] is True
    assert result["execution_authorized"] is False


@pytest.mark.parametrize(
    ("category", "applicability", "expected_blocker"),
    [
        ("UNKNOWN_RELEASE", "ALL_TRADERS", "CALENDAR_EVENT_CATEGORY_UNKNOWN"),
        ("T1_ENERGY", "ENERGY_SCOPE_UNQUALIFIED", "MFFU_T1_PRODUCT_SCOPE_UNQUALIFIED"),
        (
            "T1_AGRICULTURE",
            "AGRICULTURE_SCOPE_UNQUALIFIED",
            "MFFU_T1_PRODUCT_SCOPE_UNQUALIFIED",
        ),
    ],
)
def test_unknown_or_unmapped_product_categories_remain_blocked(
    category, applicability, expected_blocker
):
    event = _event(category=category, applicability=applicability)
    result = _unchanged_pair((event,))

    assert expected_blocker in result["blockers"]
    assert result["execution_authorized"] is False
    assert result["new_intents_blocked"] is True


@pytest.mark.parametrize("applicability", ["ENERGY", "AGRICULTURE", "UNKNOWN_SCOPE"])
def test_unapproved_product_scope_labels_fail_closed(applicability):
    event = _event(category="T1_ALL_TRADERS", applicability=applicability)
    result = _unchanged_pair((event,))

    assert "CALENDAR_EVENT_APPLICABILITY_UNKNOWN" in result["blockers"]
    assert result["execution_authorized"] is False


@pytest.mark.parametrize(
    ("category", "applicability"),
    [
        ("T1_ENERGY", "ENERGY_SCOPE_UNQUALIFIED"),
        ("T1_AGRICULTURE", "AGRICULTURE_SCOPE_UNQUALIFIED"),
    ],
)
def test_energy_and_agriculture_scope_output_stays_explicitly_unqualified(
    category: str, applicability: str
) -> None:
    event = _event(
        event_id="product-release",
        scheduled_at_utc="2026-12-12T12:10:00Z",
        category=category,
        applicability=applicability,
    )
    result = _unchanged_pair((event,))

    assert result["t1_scope_unqualified_event_ids"] == ["product-release"]
    assert "MFFU_T1_PRODUCT_SCOPE_UNQUALIFIED" in result["blockers"]
    assert result["active_window_event_ids"] == []
    assert result["new_intents_blocked"] is True
    assert result["execution_authorized"] is False


def test_omitted_prior_event_keeps_old_window_until_revision_is_reconciled():
    old_event = _event()
    previous = _snapshot([old_event], sequence=1, fetched_at_utc="2026-12-12T11:58:00Z")
    omitted = _snapshot([], sequence=2)

    unresolved = _assess(omitted, previous)
    reconciled = _assess(omitted, previous, reconciled={"release-1": 1})

    assert "CALENDAR_EVENT_OMITTED_WITHOUT_RECONCILIATION" in unresolved["blockers"]
    assert unresolved["unresolved_event_ids"] == ["release-1"]
    assert unresolved["active_window_event_ids"] == ["release-1"]
    assert unresolved["change_windows"] == [
        {
            "event_id": "release-1",
            "revision": 1,
            "snapshot": "previous",
            "start_utc": "2026-12-12T11:58:00Z",
            "end_utc": "2026-12-12T12:02:00Z",
        }
    ]
    assert reconciled["unresolved_event_ids"] == []
    assert reconciled["change_windows"] == unresolved["change_windows"]
    assert reconciled["active_window_event_ids"] == []
    assert unresolved["execution_authorized"] is False
    assert reconciled["execution_authorized"] is False


@pytest.mark.parametrize("status", ["RESCHEDULED", "CANCELLED"])
def test_reschedule_or_cancel_preserves_old_and_new_windows_until_reconciled(status):
    old_event = _event(revision=1, scheduled_at_utc="2026-12-12T12:00:00Z")
    changed_event = _event(
        revision=2,
        scheduled_at_utc="2026-12-12T12:30:00Z" if status == "RESCHEDULED" else "2026-12-12T12:00:00Z",
        status=status,
    )
    previous = _snapshot([old_event], sequence=1, fetched_at_utc="2026-12-12T11:58:00Z")
    current = _snapshot([changed_event], sequence=2)

    unresolved = _assess(current, previous)
    reconciled = _assess(current, previous, reconciled={"release-1": 2})

    assert "CALENDAR_EVENT_CANCEL_OR_RESCHEDULE_UNRECONCILED" in unresolved["blockers"]
    assert unresolved["unresolved_event_ids"] == ["release-1"]
    assert {row["snapshot"] for row in unresolved["change_windows"]} == {"previous", "current"}
    assert unresolved["active_window_event_ids"] == ["release-1"]
    assert reconciled["unresolved_event_ids"] == []
    assert {row["snapshot"] for row in reconciled["change_windows"]} == {"previous", "current"}
    assert reconciled["active_window_event_ids"] == []
    assert reconciled["active_window_event_refs"] == []
    assert "CALENDAR_EVENT_CANCEL_OR_RESCHEDULE_UNRECONCILED" not in reconciled["blockers"]
    assert unresolved["execution_authorized"] is False
    assert reconciled["execution_authorized"] is False


def test_acknowledged_reschedule_still_blocks_at_the_new_release_time():
    old_event = _event(revision=1, scheduled_at_utc="2026-12-12T12:00:00Z")
    rescheduled = _event(
        revision=2,
        scheduled_at_utc="2026-12-12T12:30:00Z",
        status="RESCHEDULED",
    )
    previous = _snapshot([old_event], sequence=1, fetched_at_utc="2026-12-12T11:58:00Z")
    current = _snapshot([rescheduled], sequence=2)

    result = _assess(
        current,
        previous,
        now_utc="2026-12-12T12:30:00Z",
        reconciled={"release-1": 2},
    )

    assert result["unresolved_event_ids"] == []
    assert result["active_window_event_ids"] == ["release-1"]
    assert result["active_window_event_refs"] == ["release-1@2:current"]
    assert "MFFU_ALL_RELEASE_T2_TPLUS2_NO_POSITION_OR_ORDER_WINDOW" in result["blockers"]
    assert {
        (row["snapshot"], row["start_utc"], row["end_utc"])
        for row in result["windows"]
    } == {
        ("current", "2026-12-12T12:28:00Z", "2026-12-12T12:32:00Z"),
    }
    assert result["execution_authorized"] is False
    assert result["new_intents_blocked"] is True


def test_changed_scheduled_time_keeps_both_windows_until_reconciliation():
    old_event = _event(revision=1, scheduled_at_utc="2026-12-12T12:00:00Z")
    moved_event = _event(revision=2, scheduled_at_utc="2026-12-12T12:30:00Z")
    previous = _snapshot([old_event], sequence=1, fetched_at_utc="2026-12-12T11:58:00Z")
    current = _snapshot([moved_event], sequence=2)

    unresolved = _assess(current, previous)
    reconciled = _assess(current, previous, reconciled={"release-1": 2})

    assert "CALENDAR_EVENT_CHANGE_REQUIRES_RECONCILIATION" in unresolved["blockers"]
    assert {row["start_utc"] for row in unresolved["change_windows"]} == {
        "2026-12-12T11:58:00Z",
        "2026-12-12T12:28:00Z",
    }
    assert unresolved["active_window_event_ids"] == ["release-1"]
    assert reconciled["unresolved_event_ids"] == []
    assert reconciled["execution_authorized"] is False


def test_invalid_reconciliation_map_discards_partial_acknowledgments():
    old_event = _event(revision=1, scheduled_at_utc="2026-12-12T12:00:00Z")
    moved_event = _event(revision=2, scheduled_at_utc="2026-12-12T12:30:00Z")
    previous = _snapshot([old_event], sequence=1, fetched_at_utc="2026-12-12T11:58:00Z")
    current = _snapshot([moved_event], sequence=2)

    result = _assess(
        current,
        previous,
        reconciled={"release-1": 2, "invalid event id": 99},
    )

    assert "CALENDAR_EVENT_RECONCILIATION_POLICY_INVALID" in result["blockers"]
    assert "CALENDAR_EVENT_CHANGE_REQUIRES_RECONCILIATION" in result["blockers"]
    assert result["unresolved_event_ids"] == ["release-1"]
    assert {row["snapshot"] for row in result["change_windows"]} == {"previous", "current"}
    # Invalid acknowledgments make the whole window observation unavailable;
    # do not expose a partial active-window list.
    assert result["active_window_event_ids"] is None
    assert result["active_window_event_refs"] is None
    assert result["windows"] is None
    assert result["execution_authorized"] is False


def test_event_moved_into_coverage_from_older_time_retains_both_windows():
    old_event = _event(revision=1, scheduled_at_utc="2026-12-12T08:00:00Z")
    moved_event = _event(revision=2, scheduled_at_utc="2026-12-12T12:00:00Z")
    required_start = "2026-12-12T10:00:00Z"
    required_end = REQUIRED_END
    previous = _snapshot(
        [old_event],
        sequence=1,
        fetched_at_utc="2026-12-12T11:58:00Z",
        coverage_start_utc="2026-12-12T07:58:00Z",
    )
    current = _snapshot(
        [moved_event],
        sequence=2,
        coverage_start_utc="2026-12-12T07:58:00Z",
    )

    result = _assess(
        current,
        previous,
        required_start=required_start,
        required_end=required_end,
    )

    assert "CALENDAR_EVENT_CHANGE_REQUIRES_RECONCILIATION" in result["blockers"]
    assert {row["start_utc"] for row in result["change_windows"]} == {
        "2026-12-12T07:58:00Z",
        "2026-12-12T11:58:00Z",
    }
    assert {row["start_utc"] for row in result["windows"] or []} == {
        "2026-12-12T11:58:00Z",
    }
    assert result["execution_authorized"] is False


def test_event_revision_regression_and_same_revision_mutation_are_blocked():
    old_event = _event(revision=2)
    regressed = _event(revision=1, scheduled_at_utc="2026-12-12T12:30:00Z")
    same_revision_changed = _event(revision=2, scheduled_at_utc="2026-12-12T12:30:00Z")
    previous = _snapshot([old_event], sequence=1, fetched_at_utc="2026-12-12T11:58:00Z")

    regression_result = _assess(_snapshot([regressed], sequence=2), previous)
    conflict_result = _assess(_snapshot([same_revision_changed], sequence=2), previous)

    assert "CALENDAR_EVENT_REVISION_REGRESSION" in regression_result["blockers"]
    assert "CALENDAR_EVENT_REVISION_CONFLICT" in conflict_result["blockers"]
    assert regression_result["execution_authorized"] is False
    assert conflict_result["execution_authorized"] is False


def test_event_count_is_bounded():
    too_many = [
        _event(f"release-{index}", scheduled_at_utc="2026-12-12T12:00:00Z")
        for index in range(MAX_EVENTS + 1)
    ]
    result = _assess(_snapshot(too_many, sequence=2), _snapshot(sequence=1))

    assert "CALENDAR_EVENTS_INVALID" in result["blockers"]
    assert result["snapshot_contract_valid"] is False
    assert result["execution_authorized"] is False
