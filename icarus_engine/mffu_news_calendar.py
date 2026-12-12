"""Source-neutral MFFU news-calendar contract; this module never authorizes orders.

It validates versioned snapshots and reports the public MFFU T-2/T+2 window.
It does not fetch calendars, establish provider completeness, inspect broker
positions/orders, or authorize intents.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import math
import re
from typing import Any, Mapping, TypeGuard

from .mffu_policy import resolve_mffu_program


SNAPSHOT_SCHEMA = "icarus.mffu.news-calendar-snapshot/1"
RESULT_SCHEMA = "icarus.mffu.news-calendar-assessment/1"
WINDOW = timedelta(minutes=2)
MAX_EVENTS = 4096
MAX_REVISION = 2**63 - 1

_SNAPSHOT_KEYS = {
    "schema_version", "source_id", "sequence", "fetched_at_utc",
    "source_as_of_utc", "coverage_start_utc", "coverage_end_utc",
    "complete", "events",
}
_EVENT_KEYS = {
    "event_id", "revision", "scheduled_at_utc", "category",
    "applicability", "status",
}
_CATEGORIES = frozenset({
    "T1_ALL_TRADERS", "T1_ENERGY", "T1_AGRICULTURE", "OTHER",
})
_APPLICABILITY = {
    "T1_ALL_TRADERS": "ALL_TRADERS",
    "T1_ENERGY": "ENERGY_SCOPE_UNQUALIFIED",
    "T1_AGRICULTURE": "AGRICULTURE_SCOPE_UNQUALIFIED",
    "OTHER": "ALL_TRADERS",
}
_APPLICABILITY_VALUES = frozenset(_APPLICABILITY.values())
_STATUSES = frozenset({"SCHEDULED", "CANCELLED", "RESCHEDULED"})
_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_UTC_TEXT_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z$"
)


def _utc_datetime(value: Any) -> datetime | None:
    """Parse only normalized ISO-8601 UTC text ending in Z."""
    if not isinstance(value, str) or not _UTC_TEXT_RE.fullmatch(value):
        return None
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        return None
    return parsed.astimezone(timezone.utc)


def _padded_horizon(
    start: datetime | None, end: datetime | None,
) -> tuple[datetime | None, datetime | None]:
    """Return the padded coverage horizon, or empty bounds if invalid/overflowing."""
    if start is None or end is None or start >= end:
        return None, None
    try:
        return start - WINDOW, end + WINDOW
    except OverflowError:
        return None, None


def _event_window(stamp: datetime) -> tuple[datetime, datetime] | None:
    """Return an event's T-2/T+2 interval when both bounds are representable."""
    try:
        return stamp - WINDOW, stamp + WINDOW
    except OverflowError:
        return None


def _valid_token(value: Any) -> TypeGuard[str]:
    return isinstance(value, str) and _TOKEN_RE.fullmatch(value) is not None


def _positive_int(value: Any) -> TypeGuard[int]:
    return type(value) is int and 0 < value <= MAX_REVISION


def _positive_age(value: Any) -> bool:
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(float(value)) and value > 0
    except (OverflowError, ValueError):
        return False


def _resolved_limits(resolution: Any) -> tuple[dict[str, Any] | None, list[str]]:
    """Accept only an exact, recomputed display-only policy resolver result."""
    if not isinstance(resolution, Mapping):
        return None, ["EXACT_MFFU_PROFILE_RESOLUTION_REQUIRED"]
    if (
        resolution.get("schema_version") != "icarus.mffu-policy-preview/1"
        or resolution.get("status") != "UNVERIFIED_DISPLAY_ONLY"
        or resolution.get("new_intents_blocked") is not True
        or resolution.get("execution_authorized") is not False
    ):
        return None, ["EXACT_MFFU_PROFILE_RESOLUTION_INVALID"]
    limits = resolution.get("limits")
    stage = limits.get("stage") if isinstance(limits, dict) else None
    if (
        not isinstance(limits, dict)
        or not isinstance(stage, str)
        or stage not in {"Evaluation", "Sim Funded"}
        or not isinstance(limits.get("program"), str)
        or not limits.get("program", "").strip()
        or not isinstance(limits.get("variant"), str)
        or (
            limits.get("purchase_cohort") is not None
            and not isinstance(limits.get("purchase_cohort"), str)
        )
        or type(limits.get("size_usd")) is not int
        or limits.get("size_usd", 0) <= 0
        or type(limits.get("tier1_news_allowed")) is not bool
    ):
        return None, ["EXACT_MFFU_PROFILE_RESOLUTION_INVALID"]

    canonical = resolve_mffu_program({
        "program": limits["program"],
        "stage": stage,
        "size_usd": limits["size_usd"],
        "variant": limits["variant"],
        "purchase_cohort": limits.get("purchase_cohort"),
    })
    canonical_limits = canonical.get("limits")
    if not isinstance(canonical_limits, dict) or canonical_limits != limits:
        return None, ["EXACT_MFFU_PROFILE_RESOLUTION_MISMATCH"]
    return canonical_limits, []


def _source_ids(value: Any, reason: str) -> tuple[set[str], list[str]]:
    if (
        not isinstance(value, (list, tuple, set, frozenset))
        or not value
        or any(not _valid_token(item) for item in value)
    ):
        return set(), [reason]
    return set(value), []


def _validate_snapshot(
    snapshot: Any,
    *,
    now: datetime | None,
    required_start: datetime | None,
    required_end: datetime | None,
    trusted_source_ids: set[str],
    complete_coverage_source_ids: set[str],
    max_age_seconds: Any,
    check_freshness: bool,
) -> tuple[list[str], dict[str, Any] | None]:
    blockers: list[str] = []
    if not isinstance(snapshot, Mapping):
        return ["CALENDAR_SNAPSHOT_MISSING_OR_INVALID"], None
    if set(snapshot) != _SNAPSHOT_KEYS:
        return ["CALENDAR_SNAPSHOT_SCHEMA_INVALID"], None
    if now is None:
        blockers.append("INVALID_NOW_UTC")
    if snapshot.get("schema_version") != SNAPSHOT_SCHEMA:
        blockers.append("CALENDAR_SNAPSHOT_VERSION_UNSUPPORTED")

    source_id = snapshot.get("source_id")
    if not _valid_token(source_id):
        blockers.append("CALENDAR_SOURCE_ID_INVALID")
    else:
        if source_id not in trusted_source_ids:
            blockers.append("CALENDAR_SOURCE_NOT_TRUSTED")
        if source_id not in complete_coverage_source_ids:
            blockers.append("CALENDAR_ALL_RELEASE_COMPLETENESS_NOT_QUALIFIED")

    sequence = snapshot.get("sequence")
    if not _positive_int(sequence):
        blockers.append("CALENDAR_SOURCE_SEQUENCE_INVALID")

    fetched = _utc_datetime(snapshot.get("fetched_at_utc"))
    as_of = _utc_datetime(snapshot.get("source_as_of_utc"))
    coverage_start = _utc_datetime(snapshot.get("coverage_start_utc"))
    coverage_end = _utc_datetime(snapshot.get("coverage_end_utc"))
    if fetched is None or as_of is None:
        blockers.append("CALENDAR_TIMESTAMP_INVALID")
    if coverage_start is None or coverage_end is None:
        blockers.append("CALENDAR_COVERAGE_TIMESTAMP_INVALID")
    elif coverage_start >= coverage_end:
        blockers.append("CALENDAR_COVERAGE_WINDOW_INVALID")
    if snapshot.get("complete") is not True:
        blockers.append("CALENDAR_COVERAGE_NOT_EXPLICITLY_COMPLETE")

    padded_start, padded_end = _padded_horizon(required_start, required_end)
    if padded_start is None or padded_end is None:
        blockers.append("INVALID_REQUIRED_COVERAGE_WINDOW")
    elif (
        coverage_start is not None
        and coverage_end is not None
        and (coverage_start > padded_start or coverage_end < padded_end)
    ):
        blockers.append("CALENDAR_COVERAGE_INCOMPLETE_WITH_NEWS_PADDING")

    if fetched is not None and as_of is not None and fetched < as_of:
        blockers.append("CALENDAR_SOURCE_REVISION_FROM_FUTURE")
    if now is not None and fetched is not None and as_of is not None:
        if fetched > now or as_of > now:
            blockers.append("CALENDAR_TIMESTAMP_IN_FUTURE")
        elif check_freshness and _positive_age(max_age_seconds) and (
            (now - fetched).total_seconds() > max_age_seconds
            or (now - as_of).total_seconds() > max_age_seconds
        ):
            blockers.append("CALENDAR_SNAPSHOT_STALE")

    raw_events = snapshot.get("events")
    if not isinstance(raw_events, list) or len(raw_events) > MAX_EVENTS:
        blockers.append("CALENDAR_EVENTS_INVALID")
        return blockers, None

    events: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for raw in raw_events:
        if not isinstance(raw, Mapping) or set(raw) != _EVENT_KEYS:
            blockers.append("CALENDAR_EVENT_SCHEMA_INVALID")
            continue
        event_id = raw.get("event_id")
        if not _valid_token(event_id):
            blockers.append("CALENDAR_EVENT_ID_INVALID")
            continue
        if event_id in seen_ids:
            blockers.append("CALENDAR_EVENT_ID_DUPLICATE")
            continue
        seen_ids.add(event_id)

        revision = raw.get("revision")
        if not _positive_int(revision):
            blockers.append("CALENDAR_EVENT_REVISION_INVALID")
        scheduled = _utc_datetime(raw.get("scheduled_at_utc"))
        scheduled_window = None
        if scheduled is None:
            blockers.append("CALENDAR_EVENT_TIMESTAMP_INVALID")
        else:
            scheduled_window = _event_window(scheduled)
            if scheduled_window is None:
                blockers.append("CALENDAR_EVENT_WINDOW_PADDING_INVALID")
            if (
                coverage_start is not None
                and coverage_end is not None
                and not coverage_start <= scheduled <= coverage_end
            ):
                blockers.append("CALENDAR_EVENT_OUTSIDE_DECLARED_COVERAGE")

        raw_category = raw.get("category")
        category = (
            raw_category
            if isinstance(raw_category, str) and raw_category in _CATEGORIES
            else None
        )
        if category is None:
            blockers.append("CALENDAR_EVENT_CATEGORY_UNKNOWN")
        raw_applicability = raw.get("applicability")
        applicability = (
            raw_applicability
            if isinstance(raw_applicability, str)
            and raw_applicability in _APPLICABILITY_VALUES
            else None
        )
        expected_scope = _APPLICABILITY.get(category) if category is not None else None
        if applicability is None:
            blockers.append("CALENDAR_EVENT_APPLICABILITY_UNKNOWN")
        elif expected_scope is not None and applicability != expected_scope:
            blockers.append("CALENDAR_EVENT_CATEGORY_SCOPE_CONFLICT")
        raw_status = raw.get("status")
        status = (
            raw_status
            if isinstance(raw_status, str) and raw_status in _STATUSES
            else None
        )
        if status is None:
            blockers.append("CALENDAR_EVENT_STATUS_UNKNOWN")

        if (
            _positive_int(revision)
            and scheduled is not None
            and category is not None
            and applicability is not None
            and status is not None
            and scheduled_window is not None
        ):
            events.append({
                "event_id": event_id,
                "revision": revision,
                "scheduled_at": scheduled,
                "category": category,
                "applicability": applicability,
                "status": status,
            })

    return blockers, {
        "source_id": source_id,
        "sequence": sequence,
        "fetched_at": fetched,
        "source_as_of": as_of,
        "coverage_start": coverage_start,
        "coverage_end": coverage_end,
        "events": events,
    }


def _in_horizon(event: Mapping[str, Any], start: datetime, end: datetime) -> bool:
    stamp = event.get("scheduled_at")
    return isinstance(stamp, datetime) and start <= stamp <= end


def _window_row(event: Mapping[str, Any], snapshot_label: str) -> dict[str, Any]:
    stamp = event["scheduled_at"]
    return {
        "event_id": event["event_id"],
        "revision": event["revision"],
        "snapshot": snapshot_label,
        "start_utc": (stamp - WINDOW).isoformat().replace("+00:00", "Z"),
        "end_utc": (stamp + WINDOW).isoformat().replace("+00:00", "Z"),
    }


def assess_mffu_news_calendar(
    snapshot: Any,
    *,
    previous_snapshot: Any,
    resolved_profile: Any,
    now_utc: Any,
    required_coverage_start_utc: Any,
    required_coverage_end_utc: Any,
    trusted_source_ids: Any = (),
    complete_coverage_source_ids: Any = (),
    max_age_seconds: Any = None,
    reconciled_event_revisions: Any = None,
) -> dict[str, Any]:
    """Validate continuity and report account-wide MFFU news windows.

    Source trust, full-release completeness, freshness policy, and explicit
    event reconciliation must be supplied by a future approved control plane.
    Defaults are empty/unconfigured. Energy and agricultural T1 applicability
    remains blocked until an exact root mapping is independently approved.
    change_windows is revision-history metadata: when either side of a
    changed revision is in the requested horizon, it may include the other
    side's timestamp outside that horizon. windows and active references
    remain restricted to the padded horizon. now_utc must fall within the
    inclusive requested interval. Padding captures nearby releases and
    does not extend the interval where active windows can be assessed.
    Even a valid assessment cannot authorize an intent; this module has no
    provider, account, position/order readback, or production-route authority.
    """
    blockers: list[str] = []
    now = _utc_datetime(now_utc)
    required_start = _utc_datetime(required_coverage_start_utc)
    required_end = _utc_datetime(required_coverage_end_utc)
    horizon_start, horizon_end = _padded_horizon(required_start, required_end)
    now_outside_coverage = (
        now is not None
        and required_start is not None
        and required_end is not None
        and required_start < required_end
        and not required_start <= now <= required_end
    )
    if now_outside_coverage:
        blockers.append("CALENDAR_NOW_OUTSIDE_REQUIRED_COVERAGE")
    if not _positive_age(max_age_seconds):
        blockers.append("CALENDAR_FRESHNESS_POLICY_UNCONFIGURED")
    trusted, trust_blockers = _source_ids(
        trusted_source_ids, "CALENDAR_SOURCE_TRUST_UNCONFIGURED"
    )
    complete_sources, complete_blockers = _source_ids(
        complete_coverage_source_ids,
        "CALENDAR_ALL_RELEASE_COMPLETENESS_NOT_QUALIFIED",
    )
    blockers.extend(trust_blockers)
    blockers.extend(complete_blockers)
    if reconciled_event_revisions is None:
        reconciled: dict[str, int] = {}
    elif (
        not isinstance(reconciled_event_revisions, Mapping)
        or len(reconciled_event_revisions) > MAX_EVENTS
    ):
        blockers.append("CALENDAR_EVENT_RECONCILIATION_POLICY_INVALID")
        reconciled: dict[str, int] = {}
    else:
        reconciled = {}
        invalid_reconciliation = False
        for event_id, revision in reconciled_event_revisions.items():
            if not _valid_token(event_id) or not _positive_int(revision):
                blockers.append("CALENDAR_EVENT_RECONCILIATION_POLICY_INVALID")
                invalid_reconciliation = True
                break
            reconciled[event_id] = revision
        if invalid_reconciliation:
            # Never partially accept a malformed acknowledgment map.
            reconciled = {}

    current_blockers, current = _validate_snapshot(
        snapshot,
        now=now,
        required_start=required_start,
        required_end=required_end,
        trusted_source_ids=trusted,
        complete_coverage_source_ids=complete_sources,
        max_age_seconds=max_age_seconds,
        check_freshness=True,
    )
    previous_blockers, previous = _validate_snapshot(
        previous_snapshot,
        now=now,
        required_start=required_start,
        required_end=required_end,
        trusted_source_ids=trusted,
        complete_coverage_source_ids=complete_sources,
        max_age_seconds=max_age_seconds,
        check_freshness=False,
    )
    blockers.extend(current_blockers)
    if previous_snapshot is None:
        blockers.append("CALENDAR_PREVIOUS_SNAPSHOT_REQUIRED")
    else:
        blockers.extend(previous_blockers)

    limits, profile_blockers = _resolved_limits(resolved_profile)
    blockers.extend(profile_blockers)

    change_windows: list[dict[str, Any]] = []
    current_events: list[dict[str, Any]] = current["events"] if current else []
    previous_events: list[dict[str, Any]] = previous["events"] if previous else []
    unresolved_event_ids: set[str] = set()
    if current is not None and previous is not None:
        if current["source_id"] != previous["source_id"]:
            blockers.append("CALENDAR_SOURCE_CHANGED_WITHOUT_RECONCILIATION")
        if (
            not _positive_int(current["sequence"])
            or not _positive_int(previous["sequence"])
            or current["sequence"] <= previous["sequence"]
        ):
            blockers.append("CALENDAR_SOURCE_SEQUENCE_REPLAY_OR_REGRESSION")
        if (
            current["source_as_of"] is not None
            and previous["source_as_of"] is not None
            and current["source_as_of"] < previous["source_as_of"]
        ):
            blockers.append("CALENDAR_SOURCE_AS_OF_REGRESSION")
        if (
            current["fetched_at"] is not None
            and previous["fetched_at"] is not None
            and current["fetched_at"] < previous["fetched_at"]
        ):
            blockers.append("CALENDAR_FETCH_TIME_REGRESSION")

        if horizon_start is not None and horizon_end is not None:
            current_by_id = {event["event_id"]: event for event in current_events}
            previous_by_id = {event["event_id"]: event for event in previous_events}
            for event_id, old in previous_by_id.items():
                new = current_by_id.get(event_id)
                old_in_horizon = _in_horizon(old, horizon_start, horizon_end)
                new_in_horizon = (
                    new is not None
                    and _in_horizon(new, horizon_start, horizon_end)
                )
                if not old_in_horizon and not new_in_horizon:
                    continue
                if new is None:
                    if old_in_horizon:
                        change_windows.append(_window_row(old, "previous"))
                    if reconciled.get(event_id) != old["revision"]:
                        unresolved_event_ids.add(event_id)
                        blockers.append("CALENDAR_EVENT_OMITTED_WITHOUT_RECONCILIATION")
                    continue

                old_fields = (
                    old["scheduled_at"], old["category"],
                    old["applicability"], old["status"],
                )
                new_fields = (
                    new["scheduled_at"], new["category"],
                    new["applicability"], new["status"],
                )
                changed = old_fields != new_fields
                revision_regressed = new["revision"] < old["revision"]
                revision_conflict = new["revision"] == old["revision"] and changed
                status_unresolved = new["status"] != "SCHEDULED"
                if changed or revision_regressed or revision_conflict or status_unresolved:
                    # The surrounding horizon check establishes relevance. Keep
                    # both revisions as history even if one timestamp is outside
                    # the actionable window horizon.
                    change_windows.append(_window_row(old, "previous"))
                    change_windows.append(_window_row(new, "current"))
                    acknowledged = (
                        reconciled.get(event_id) == new["revision"]
                        and not revision_regressed
                        and not revision_conflict
                    )
                    if not acknowledged:
                        unresolved_event_ids.add(event_id)
                        if revision_regressed:
                            blockers.append("CALENDAR_EVENT_REVISION_REGRESSION")
                        elif revision_conflict:
                            blockers.append("CALENDAR_EVENT_REVISION_CONFLICT")
                        elif status_unresolved:
                            blockers.append("CALENDAR_EVENT_CANCEL_OR_RESCHEDULE_UNRECONCILED")
                        else:
                            blockers.append("CALENDAR_EVENT_CHANGE_REQUIRES_RECONCILIATION")

            for event_id, new in current_by_id.items():
                if (
                    event_id not in previous_by_id
                    and new["status"] != "SCHEDULED"
                    and _in_horizon(new, horizon_start, horizon_end)
                ):
                    change_windows.append(_window_row(new, "current"))
                    if reconciled.get(event_id) != new["revision"]:
                        unresolved_event_ids.add(event_id)
                        blockers.append("CALENDAR_EVENT_CANCEL_OR_RESCHEDULE_UNRECONCILED")

    window_candidates: list[tuple[dict[str, Any], str]] = [
        (event, "current") for event in current_events
        if (
            event["status"] == "SCHEDULED"
            or (
                event["status"] == "RESCHEDULED"
                and reconciled.get(event["event_id"]) == event["revision"]
            )
        )
        and horizon_start is not None
        and horizon_end is not None
        and _in_horizon(event, horizon_start, horizon_end)
    ]
    if (
        previous is not None
        and horizon_start is not None
        and horizon_end is not None
    ):
        previous_by_id = {event["event_id"]: event for event in previous_events}
        current_by_id = {event["event_id"]: event for event in current_events}
        for event_id in unresolved_event_ids:
            old = previous_by_id.get(event_id)
            new = current_by_id.get(event_id)
            if old is not None and _in_horizon(old, horizon_start, horizon_end):
                window_candidates.append((old, "previous"))
            if new is not None and _in_horizon(new, horizon_start, horizon_end):
                window_candidates.append((new, "current"))

    active_refs: list[str] = []
    active_events: list[dict[str, Any]] = []
    if now is not None:
        for event, snapshot_label in window_candidates:
            scheduled = event["scheduled_at"]
            event_window = _event_window(scheduled)
            if (
                event_window is not None
                and event_window[0] <= now <= event_window[1]
            ):
                ref = f"{event['event_id']}@{event['revision']}:{snapshot_label}"
                active_refs.append(ref)
                active_events.append(event)
    if active_refs:
        blockers.append("MFFU_ALL_RELEASE_T2_TPLUS2_NO_POSITION_OR_ORDER_WINDOW")

    restricted_t1_ids: list[str] = []
    t1_scope_unqualified_ids: list[str] = []
    current_event_ids = {event["event_id"] for event in current_events}
    all_known_events = current_events + [
        event for event in previous_events
        if (
            event["event_id"] not in current_event_ids
            or event["event_id"] in unresolved_event_ids
        )
    ]
    if horizon_start is not None and horizon_end is not None:
        all_known_events = [
            event for event in all_known_events
            if _in_horizon(event, horizon_start, horizon_end)
        ]
    if limits is not None:
        if limits["tier1_news_allowed"] is False:
            restricted_t1_ids = [
                event["event_id"] for event in all_known_events
                if event["category"].startswith("T1_")
            ]
            if any(event["category"].startswith("T1_") for event in active_events):
                blockers.append("MFFU_T1_NEWS_PROHIBITED_FOR_RESOLVED_STAGE")
        t1_scope_unqualified_ids = list(dict.fromkeys(
            event["event_id"] for event in all_known_events
            if event["applicability"] in {
                "ENERGY_SCOPE_UNQUALIFIED", "AGRICULTURE_SCOPE_UNQUALIFIED",
            }
        ))
        if t1_scope_unqualified_ids:
            blockers.append("MFFU_T1_PRODUCT_SCOPE_UNQUALIFIED")

    blockers = list(dict.fromkeys(
        blockers + ["MFFU_CALENDAR_CONTRACT_DOES_NOT_AUTHORIZE_ORDERS"]
    ))
    snapshot_valid = not current_blockers
    assessment_valid = not any(
        blocker != "MFFU_CALENDAR_CONTRACT_DOES_NOT_AUTHORIZE_ORDERS"
        for blocker in blockers
    )
    history_blockers = {
        "CALENDAR_SOURCE_CHANGED_WITHOUT_RECONCILIATION",
        "CALENDAR_SOURCE_SEQUENCE_REPLAY_OR_REGRESSION",
        "CALENDAR_SOURCE_AS_OF_REGRESSION",
        "CALENDAR_FETCH_TIME_REGRESSION",
    }
    window_observation_valid = (
        current is not None
        and previous is not None
        and not now_outside_coverage
        and not current_blockers
        and not previous_blockers
        and not trust_blockers
        and not complete_blockers
        and _positive_age(max_age_seconds)
        and "CALENDAR_EVENT_RECONCILIATION_POLICY_INVALID" not in blockers
        and not any(blocker in history_blockers for blocker in blockers)
    )
    window_rows: list[dict[str, Any]] = []
    seen_window_refs: set[str] = set()
    for event, snapshot_label in window_candidates:
        ref = f"{event['event_id']}@{event['revision']}:{snapshot_label}"
        if ref not in seen_window_refs:
            window_rows.append(_window_row(event, snapshot_label))
            seen_window_refs.add(ref)
    return {
        "schema_version": RESULT_SCHEMA,
        "snapshot_contract_valid": snapshot_valid,
        "assessment_valid": assessment_valid,
        "windows": window_rows if window_observation_valid else None,
        "active_window_event_refs": (
            list(dict.fromkeys(active_refs)) if window_observation_valid else None
        ),
        "active_window_event_ids": (
            list(dict.fromkeys(ref.split("@", 1)[0] for ref in active_refs))
            if window_observation_valid else None
        ),
        "change_windows": change_windows,
        "unresolved_event_ids": sorted(unresolved_event_ids),
        "restricted_t1_event_ids": list(dict.fromkeys(restricted_t1_ids)),
        "t1_scope_unqualified_event_ids": t1_scope_unqualified_ids,
        "blockers": blockers,
        "new_intents_blocked": True,
        "execution_authorized": False,
        "source_qualified": False,
        "provider_qualified": False,
        "account_qualified": False,
        "positions_and_working_orders_verified": False,
    }
