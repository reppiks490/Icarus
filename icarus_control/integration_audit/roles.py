"""Per-role receipt accounting for the integration packet."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping

from .records import ROLES, _stamp, session_is_terminal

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
        # Evidence keeps its provenance: a lane that ran several passes carries
        # superseded counts, and an untagged list makes them read as current.
        completed_label = (summary or {}).get("completed_at_utc") or "no summary"
        evidence = [
            f"[summary {completed_label}] {entry}"
            for entry in (summary or {}).get("evidence") or []
            if isinstance(entry, str)
        ]
        for doc in session_events:
            label = f"[{doc.get('at_utc')} {doc.get('type')}]"
            for entry in doc.get("evidence") or []:
                if isinstance(entry, str):
                    tagged = f"{label} {entry}"
                    if tagged not in evidence:
                        evidence.append(tagged)
        latest_type = (latest or {}).get("type")
        terminal = session_is_terminal(session_events, summary)
        session_status = session.get("status")
        if not session_status:
            if summary and terminal:
                session_status = "complete"
            elif latest_type in {"CLAIM", "PLAN", "UPDATE"}:
                session_status = "active"
            else:
                session_status = "complete" if terminal else "open"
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
            "session_status": session_status,
            "terminality": {
                "terminal": terminal,
                "latest_type": latest_type,
                "basis": (
                    "terminal event/summary not reopened by a later CLAIM or PLAN"
                    if terminal
                    else "no terminal event or summary"
                ),
            },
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
