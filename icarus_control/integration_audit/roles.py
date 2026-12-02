"""Per-role receipt accounting for the integration packet."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping

from .records import ROLES, SUMMARY_RESULTS, TERMINAL_TYPES, _stamp

def _role_of(session_id: str, goal: str) -> str | None:
    """Identify the campaign role from the session id, then fall back to the goal.

    Lane ids vary (``-data-worker-1``, ``-reliability-ultra3``), so a standalone
    token in the id is decisive; the goal is only a fallback and must say
    ``<ROLE> WORKER`` to avoid matching a lane that merely names other roles.
    """
    tokens = [token for token in re.split(r"[^a-z0-9]+", session_id.lower()) if token]
    for role in ROLES:
        if role.lower() in tokens:
            return role
    haystack = f"{session_id} {goal}".upper()
    for role in ROLES:
        if f"{role} WORKER" in haystack:
            return role
    return None


def _start_stamp(value: Any) -> datetime:
    """Order retried lanes by parsed time, not by raw ISO string."""
    try:
        return _stamp(value, "started_at_utc")
    except ValueError:
        return datetime(1970, 1, 1, tzinfo=timezone.utc)


def role_receipts(mirror: Mapping[str, Any], roles: Iterable[str] = ROLES) -> dict[str, Any]:
    """Summarise what each campaign role actually published."""
    sessions = mirror.get("sessions") or {}
    summaries = mirror.get("summaries") or {}
    events = mirror.get("events") or []
    by_role: dict[str, dict[str, Any]] = {}
    for role in roles:
        candidates = []
        for sid, doc in sessions.items():
            goal = str(doc.get("goal") or "")
            if _role_of(sid, goal) == role:
                candidates.append((_start_stamp(doc.get("started_at_utc")), sid))
        if not candidates:
            by_role[role] = {
                "role": role,
                "status": "ABSENT",
                "session_id": None,
                "evidence": [],
                "handoffs": [],
                "superseded_sessions": [],
                "detail": "no session record names this role in the local mirror",
            }
            continue
        _, sid = sorted(candidates)[-1]
        session = sessions[sid]
        summary = summaries.get(sid)
        session_events = [item["doc"] for item in events if item["doc"].get("session_id") == sid]
        latest = session_events[-1] if session_events else None
        evidence = list((summary or {}).get("evidence") or [])
        for doc in session_events:
            for entry in doc.get("evidence") or []:
                if entry not in evidence:
                    evidence.append(entry)
        latest_type = (latest or {}).get("type")
        # A terminal event followed only by handoffs still ends the lane; a later
        # CLAIM/PLAN would reopen it. Latest-event-only would call a completed
        # lane "open" purely because it handed work off afterwards.
        terminal_at = -1
        for index, doc in enumerate(session_events):
            if doc.get("type") in TERMINAL_TYPES:
                terminal_at = index
        reopened = terminal_at >= 0 and any(
            doc.get("type") in {"CLAIM", "PLAN"} for doc in session_events[terminal_at + 1:]
        )
        terminal_by_event = terminal_at >= 0 and not reopened
        # A durable summary is terminal only if nothing re-claimed the lane after
        # it; otherwise a stale summary would hide active work.
        terminal_by_summary = (summary or {}).get("result") in SUMMARY_RESULTS
        if terminal_by_summary:
            try:
                completed_at = _stamp((summary or {}).get("completed_at_utc"), "completed_at_utc")
            except ValueError:
                completed_at = None
            if completed_at is not None:
                for doc in session_events:
                    if doc.get("type") not in {"CLAIM", "PLAN"}:
                        continue
                    try:
                        reopened_later = _stamp(doc.get("at_utc"), "at_utc") > completed_at
                    except ValueError:
                        reopened_later = True
                    if reopened_later:
                        terminal_by_summary = False
                        break
        terminal = terminal_by_event or terminal_by_summary
        handoffs = [
            {
                "event_id": doc.get("event_id"),
                "summary": doc.get("summary"),
                "paths": doc.get("paths") or [],
            }
            for doc in session_events
            if doc.get("type") == "HANDOFF"
        ]
        by_role[role] = {
            "role": role,
            "status": "TERMINAL" if terminal else "OPEN",
            "session_id": sid,
            "branch": session.get("branch"),
            "result": (summary or {}).get("result") or (latest_type or "").lower() or None,
            "latest_type": latest_type,
            "event_count": len(session_events),
            "evidence": evidence,
            "handoffs": handoffs,
            "superseded_sessions": [sid for _, sid in sorted(candidates)[:-1]],
            "detail": (
                "receipt published with evidence"
                if evidence
                else "terminal record without verification evidence"
            ),
        }
    return by_role
