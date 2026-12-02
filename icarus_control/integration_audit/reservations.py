"""Reservation compilation and conflict detection mirroring coordination_fabric."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Iterable, Mapping

from .records import TERMINAL_TYPES, _mutual_cooperation, _overlap, _stamp

def compile_reservations(mirror: Mapping[str, Any], now: datetime) -> list[dict[str, Any]]:
    """Rebuild per-session reserved targets using the canonical fabric's rules."""
    by_session: dict[str, list[dict[str, Any]]] = {sid: [] for sid in (mirror.get("sessions") or {})}
    for item in mirror.get("events") or []:
        sid = (item.get("doc") or {}).get("session_id")
        if isinstance(sid, str):
            by_session.setdefault(sid, []).append(item)

    rows: list[dict[str, Any]] = []
    for sid, session in sorted((mirror.get("sessions") or {}).items()):
        events = by_session.get(sid) or []
        latest = events[-1]["doc"] if events else None
        try:
            last_at = _stamp(latest["at_utc"], "at_utc") if latest else _stamp(
                session.get("started_at_utc"), "started_at_utc"
            )
        except ValueError:
            continue
        terminal = bool(latest and latest.get("type") in TERMINAL_TYPES)
        stale_after = session.get("stale_after_minutes")
        stale = bool(
            not terminal
            and isinstance(stale_after, int)
            and not isinstance(stale_after, bool)
            and (now - last_at) > timedelta(minutes=stale_after)
        )

        reserved: list[dict[str, str]] = []
        # Every target the session ever declared, which terminal events must not
        # clear: this is the lifetime view used when the live view is empty.
        declared: dict[tuple[str, str], dict[str, str]] = {}
        mode = "independent"
        cooperates: list[str] = []
        # Cooperation declared on a claim is not withdrawn by a COMPLETE that
        # omits the list, so the lifetime view keeps the union of every declared
        # partner and a cooperative mode if any event declared one.
        cooperated: list[str] = []
        lifetime_mode = "independent"
        for item in events:
            event = item["doc"]
            if event.get("type") in TERMINAL_TYPES or event.get("type") == "RELEASE":
                reserved = []
            elif "targets" in event:
                # An empty list means "no targets now": the latest targets replace,
                # they do not add to, the previous reservation.
                reserved = [
                    {"repo": target["repo"], "path": target["path"]}
                    for target in event["targets"]
                    if isinstance(target, Mapping) and "repo" in target and "path" in target
                ]
                for target in reserved:
                    declared[(target["repo"].lower(), target["path"])] = target
            if isinstance(event.get("coordination_mode"), str):
                mode = event["coordination_mode"]
                if mode == "cooperate":
                    lifetime_mode = "cooperate"
            if isinstance(event.get("cooperates_with"), list):
                cooperates = list(dict.fromkeys(event["cooperates_with"]))
                for name in event["cooperates_with"]:
                    if isinstance(name, str) and name not in cooperated:
                        cooperated.append(name)

        deduped = list({(target["repo"], target["path"]): target for target in reserved}.values())
        active = [] if (stale or terminal) else deduped
        if not latest:
            status = "registered"
        elif latest.get("type") == "COMPLETE":
            status = "complete"
        elif latest.get("type") == "CANCELLED":
            status = "cancelled"
        else:
            status = "active"
        rows.append({
            "session_id": sid,
            "branch": session.get("branch"),
            "status": status,
            "latest_type": (latest or {}).get("type", "REGISTERED"),
            "last_event_at_utc": (
                latest.get("at_utc") if latest else session.get("started_at_utc")
            ),
            "stale": stale,
            "reclaimable": stale and not terminal,
            "coordination_mode": mode,
            "cooperates_with": cooperates,
            "cooperated_with": cooperated,
            "lifetime_mode": lifetime_mode,
            "declared_targets": list(declared.values()),
            "reserved_targets": active,
        })
    return rows


def find_conflicts(
    rows: Iterable[Mapping[str, Any]],
    *,
    include_terminal: bool = False,
    lifetime: bool = False,
) -> list[dict[str, Any]]:
    """Report overlapping reservations, exempting mutual cooperation.

    ``lifetime`` scans every target a session ever declared (terminal events
    cannot hide historical overlap); ``include_terminal`` additionally keeps
    stale and completed rows in the live scan.
    """
    candidates = list(rows)
    if lifetime:
        candidates = [
            {
                **row,
                "reserved_targets": row.get("declared_targets") or [],
                # A completed cooperative pair must not look like an overlap
                # just because its COMPLETE events carried an empty list.
                "cooperates_with": row.get("cooperated_with") or row.get("cooperates_with") or [],
                "coordination_mode": row.get("lifetime_mode") or row.get("coordination_mode"),
            }
            for row in candidates
        ]
        include_terminal = True
    live = [row for row in candidates if row.get("reserved_targets")]
    if not include_terminal:
        live = [row for row in live if not row.get("stale")]
    collisions: list[dict[str, Any]] = []
    for index, left in enumerate(live):
        for right in live[index + 1:]:
            if _mutual_cooperation(left, right):
                continue
            by_repo: dict[str, set[tuple[str, str]]] = {}
            for left_target in left["reserved_targets"]:
                for right_target in right["reserved_targets"]:
                    # GitHub repository names are case-insensitive; comparing them
                    # verbatim lets the same repo escape overlap detection.
                    if left_target["repo"].lower() != right_target["repo"].lower():
                        continue
                    if _overlap(left_target["path"], right_target["path"]):
                        by_repo.setdefault(left_target["repo"], set()).add(
                            (left_target["path"], right_target["path"])
                        )
            for repo, pairs in sorted(by_repo.items()):
                collisions.append({
                    "sessions": [left["session_id"], right["session_id"]],
                    "repo": repo,
                    "path_pairs": [list(pair) for pair in sorted(pairs)],
                    "severity": "collision",
                })
    return collisions
