"""Read-only integration audit for the ICARUS multi-agent coordination mirror.

Workers that cannot write to ``reppiks490/icarus-owner-actions`` publish their
session, event and summary records under ``coordination/bus`` in this repository.
The canonical bus compiles those records on its own ``main``; this module audits
the local mirror for a lead before anything is relayed or merged.

It reproduces the canonical fabric's *compiled view* rules deliberately:
the latest event's ``targets`` replace a session's reservation set, ``RELEASE``
and terminal events clear it, a stale session reserves nothing, and only mutual
``coordination_mode: cooperate`` records suppress a collision. Any divergence
from the canonical rules would make a green audit meaningless, so the rules are
pinned by tests.

Scope boundary: this module reads records and returns a verdict. It never writes
coordination records, mutates the runtime, restarts anything, or authorizes
execution, trading, merge or publication.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Mapping

from .canonical import CanonicalizationError, load_json, sha256_digest

SCHEMA_VERSION = "icarus-integration-audit-v1"
SESSION_SCHEMA = "icarus-coordination-session-v2"
EVENT_SCHEMA = "icarus-coordination-event-v2"
SUMMARY_SCHEMA = "icarus-coordination-summary-v2"

DEFAULT_MIRROR = "coordination/bus"
ROLES = ("DATA", "SCIENCE", "RELIABILITY", "INTEGRATION")

EVENT_TYPES = {
    "START", "PLAN", "CLAIM", "HEARTBEAT", "WAITING", "UPDATE", "BLOCKED",
    "HANDOFF", "RELEASE", "COMPLETE", "CANCELLED", "NOTE",
}
TERMINAL_TYPES = {"COMPLETE", "CANCELLED"}
SUMMARY_RESULTS = {"complete", "cancelled", "blocked"}

SESSION_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")
REPO_RE = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\Z")


def _stamp(value: Any, label: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty ISO-8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{label} is not a valid timestamp: {value!r}") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"{label} must include a timezone: {value!r}")
    return parsed.astimezone(timezone.utc)


def _safe_session_id(value: Any, label: str) -> str:
    if not isinstance(value, str) or not SESSION_ID_RE.fullmatch(value):
        raise ValueError(f"{label} is not a safe session id: {value!r}")
    return value


def _safe_repo(value: Any, label: str) -> str:
    if not isinstance(value, str) or not REPO_RE.fullmatch(value):
        raise ValueError(f"{label} is not a repository name: {value!r}")
    return value


def _safe_path(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty path")
    raw = value.strip().replace("\\", "/")
    parsed = PurePosixPath(raw)
    if parsed.is_absolute() or ".." in parsed.parts or raw.startswith("~"):
        raise ValueError(f"{label} is not a relative coordination path: {value!r}")
    if ":" in parsed.parts[0]:
        raise ValueError(f"{label} is not a relative coordination path: {value!r}")
    return str(parsed)


def _safe_string_list(value: Any, label: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ValueError(f"{label} must be a list of strings")
    return list(value)


def _overlap(left: str, right: str) -> bool:
    """Ancestor-directory reservation on normalized paths.

    The canonical fabric compares paths verbatim, so a reservation written with a
    trailing slash (``icarus_engine/umbra_lab/``) would never collide with a file
    inside it. Trailing separators are normalized here before applying the same
    equality/ancestor rule, which can only surface more conflicts, never fewer.
    """
    left = left.rstrip("/") or "/"
    right = right.rstrip("/") or "/"
    return left == right or left.startswith(right + "/") or right.startswith(left + "/")


def _mutual_cooperation(left: Mapping[str, Any], right: Mapping[str, Any]) -> bool:
    return (
        left.get("coordination_mode") == "cooperate"
        and right.get("coordination_mode") == "cooperate"
        and right.get("session_id") in (left.get("cooperates_with") or [])
        and left.get("session_id") in (right.get("cooperates_with") or [])
    )


def _record_sort_key(item: Mapping[str, Any]) -> tuple[datetime, str]:
    """Chronological order: parse the stamp, never compare its text.

    ``18:05:00.500Z`` sorts before ``18:05:00Z`` lexicographically because ``.``
    precedes ``Z``, which would make a later event lose to an earlier one.
    """
    doc = item.get("doc") or {}
    try:
        moment = _stamp(doc.get("at_utc"), "at_utc")
    except ValueError:
        moment = datetime.min.replace(tzinfo=timezone.utc)
    return (moment, str(doc.get("event_id") or ""))


def _load_records(
    directory: Path,
    parse_errors: list[dict[str, str]],
    sources: dict[str, str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Load ``<dir>/<session_id>.json`` records, recording filename/id drift."""
    records: dict[str, dict[str, Any]] = {}
    for path in sorted(directory.glob("*.json")) if directory.exists() else []:
        try:
            doc = load_json(path)
        except (OSError, CanonicalizationError) as exc:
            parse_errors.append({"path": str(path), "error": str(exc)})
            continue
        key = str(doc.get("session_id") or path.stem)
        if isinstance(doc.get("session_id"), str) and doc["session_id"] != path.stem:
            parse_errors.append({
                "path": str(path),
                "error": f"filename/id mismatch: {path.stem} != {doc['session_id']}",
            })
        records[key] = doc
        if sources is not None:
            sources[key] = str(path)
    return records


def _load_one(base: Path) -> dict[str, Any]:
    """Load one ``coordination/bus`` mirror without trusting any record."""
    events: list[dict[str, Any]] = []
    parse_errors: list[dict[str, str]] = []
    session_sources: dict[str, str] = {}
    summary_sources: dict[str, str] = {}
    sessions = _load_records(base / "sessions", parse_errors, session_sources)
    summaries = _load_records(base / "summaries", parse_errors, summary_sources)

    for path in sorted((base / "events").glob("**/*.json")) if (base / "events").exists() else []:
        try:
            doc = load_json(path)
        except (OSError, CanonicalizationError) as exc:
            parse_errors.append({"path": str(path), "error": str(exc)})
            continue
        events.append({"path": str(path), "doc": doc})

    # A lane may instead publish an outbox lane: <dir>/session.json plus
    # <dir>/events/**. Both shapes are the same v2 records, so both are read.
    lanes: list[Path] = []
    if (base / "session.json").is_file():
        lanes.append(base)
    if base.exists():
        for child in sorted(base.iterdir()):
            if child.is_dir() and (child / "session.json").is_file():
                lanes.append(child)
    for lane in lanes:
        try:
            doc = load_json(lane / "session.json")
        except (OSError, CanonicalizationError) as exc:
            parse_errors.append({"path": str(lane / "session.json"), "error": str(exc)})
            continue
        key = str(doc.get("session_id") or lane.name)
        if key in sessions:
            parse_errors.append({
                "path": str(lane / "session.json"),
                "error": f"duplicate session {key} appears twice under one mirror",
            })
        else:
            # An outbox directory name is a human label, not the session identity;
            # the canonical filename rule applies to sessions/<id>.json only.
            sessions[key] = doc
            session_sources[key] = str(lane / "session.json")
        for path in sorted((lane / "events").glob("**/*.json")) if (lane / "events").exists() else []:
            try:
                event_doc = load_json(path)
            except (OSError, CanonicalizationError) as exc:
                parse_errors.append({"path": str(path), "error": str(exc)})
                continue
            events.append({"path": str(path), "doc": event_doc})
        for name in ("summary.json", "summary", f"{key}.json"):
            candidate = lane / name if name.endswith(".json") else lane / f"{name}.json"
            if candidate.is_file():
                try:
                    summaries[key] = load_json(candidate)
                    summary_sources[key] = str(candidate)
                except (OSError, CanonicalizationError) as exc:
                    parse_errors.append({"path": str(candidate), "error": str(exc)})
                break

    events.sort(key=_record_sort_key)
    return {
        "root": str(base),
        "roots": [str(base)],
        "sessions": sessions,
        "summaries": summaries,
        "session_sources": session_sources,
        "summary_sources": summary_sources,
        "events": events,
        "parse_errors": parse_errors,
    }


def load_mirror(
    mirror: str | Path | Iterable[str | Path] = DEFAULT_MIRROR,
) -> dict[str, Any]:
    """Load one mirror, or merge several into one campaign view.

    Independent lanes mirror their own records, so an integration audit has to
    read more than one root without collapsing duplicate identities.
    """
    bases = [Path(mirror)] if isinstance(mirror, (str, Path)) else [Path(item) for item in mirror]
    if not bases:
        raise ValueError("at least one mirror root is required")
    merged: dict[str, Any] = {
        "root": str(bases[0]),
        "roots": [str(base) for base in bases],
        "sessions": {},
        "summaries": {},
        "session_sources": {},
        "summary_sources": {},
        "events": [],
        "parse_errors": [],
    }
    for base in bases:
        part = _load_one(base)
        for key, source_key in (("sessions", "session_sources"), ("summaries", "summary_sources")):
            for sid, doc in part[key].items():
                if sid in merged[key]:
                    merged["parse_errors"].append({
                        "path": str(base),
                        "error": f"duplicate session {sid} appears in more than one mirror",
                    })
                    continue
                merged[key][sid] = doc
                merged[source_key][sid] = part[source_key][sid]
        merged["events"].extend(part["events"])
        merged["parse_errors"].extend(part["parse_errors"])
    merged["events"].sort(key=_record_sort_key)
    merged["record_digest"] = sha256_digest({
        "sessions": merged["sessions"],
        "summaries": merged["summaries"],
        "events": [{"doc": item["doc"]} for item in merged["events"]],
    })
    merged["counts"] = {
        "sessions": len(merged["sessions"]),
        "events": len(merged["events"]),
        "summaries": len(merged["summaries"]),
        "parse_errors": len(merged["parse_errors"]),
    }
    return merged


def validate_mirror(mirror: Mapping[str, Any]) -> list[str]:
    """Return bus-compatibility errors for a loaded mirror.

    The rules follow the canonical ``coordination_fabric`` validator: required
    fields, exact schema identifiers, timezone-bearing timestamps, safe relative
    paths, repository-qualified targets, unique event ids, summary/session
    agreement, and only terminal orphan events.
    """
    errors = [f"{item['path']}: {item['error']}" for item in mirror.get("parse_errors", [])]
    sessions: dict[str, dict[str, Any]] = mirror.get("sessions") or {}
    session_ids = set(sessions)

    for sid, doc in sorted(sessions.items()):
        label = f"session {sid}"
        try:
            if doc.get("schema_version") != SESSION_SCHEMA:
                raise ValueError(f"unsupported session schema {doc.get('schema_version')!r}")
            if _safe_session_id(doc.get("session_id"), "session_id") != sid:
                raise ValueError("session_id does not match the loaded identity")
            _stamp(doc.get("started_at_utc"), "started_at_utc")
            stale = doc.get("stale_after_minutes")
            if not isinstance(stale, int) or isinstance(stale, bool) or not 1 <= stale <= 10080:
                raise ValueError("stale_after_minutes must be an integer in 1..10080")
            for field in ("actor", "model_family", "goal", "branch"):
                if not isinstance(doc.get(field), str) or not str(doc[field]).strip():
                    raise ValueError(f"{field} must be a non-empty string")
            _safe_repo(doc.get("home_repo"), "home_repo")
            _safe_string_list(doc.get("capabilities"), "capabilities")
            _safe_string_list(doc.get("initial_dependencies"), "initial_dependencies")
        except ValueError as exc:
            errors.append(f"{label}: {exc}")

    seen_events: set[tuple[str, str]] = set()
    orphans: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for item in mirror.get("events") or []:
        doc = item.get("doc") or {}
        path = item.get("path")
        event_id = doc.get("event_id")
        sid = doc.get("session_id")
        label = f"event {path}"
        try:
            if doc.get("schema_version") != EVENT_SCHEMA:
                raise ValueError(f"unsupported event schema {doc.get('schema_version')!r}")
            sid = _safe_session_id(sid, "session_id")
            if not isinstance(event_id, str) or not event_id.strip():
                raise ValueError("event_id must be a non-empty string")
            if doc.get("type") not in EVENT_TYPES:
                raise ValueError(f"unknown event type {doc.get('type')!r}")
            _stamp(doc.get("at_utc"), "at_utc")
            for field in ("phase", "summary"):
                if not isinstance(doc.get(field), str) or not str(doc[field]).strip():
                    raise ValueError(f"{field} must be a non-empty string")
            repos = [_safe_repo(repo, "repos[]") for repo in _safe_string_list(doc.get("repos"), "repos")]
            if len(set(repos)) != len(repos):
                raise ValueError("duplicate repositories in repos")
            for field in ("dependencies", "evidence", "cooperates_with"):
                _safe_string_list(doc.get(field), field)
            paths = doc.get("paths") or []
            if not isinstance(paths, list):
                raise ValueError("paths must be a list")
            for index, value in enumerate(paths):
                _safe_path(value, f"paths[{index}]")
            targets = doc.get("targets")
            if targets is not None:
                if not isinstance(targets, list):
                    raise ValueError("targets must be a list")
                for index, target in enumerate(targets):
                    if not isinstance(target, Mapping) or set(target) != {"repo", "path"}:
                        raise ValueError(f"targets[{index}] must contain exactly repo/path")
                    repo = _safe_repo(target["repo"], f"targets[{index}].repo")
                    if repo not in repos:
                        raise ValueError(f"targets[{index}].repo is not declared in repos")
                    _safe_path(target["path"], f"targets[{index}].path")
            key = (sid, event_id)
            if key in seen_events:
                raise ValueError(f"duplicate event_id {event_id!r} in session {sid}")
            seen_events.add(key)
            if sid not in session_ids:
                orphans.setdefault(sid, []).append((str(path), doc))
        except ValueError as exc:
            errors.append(f"{label}: {exc}")

    # The canonical fabric lets a pruned session's evidence survive only when the
    # orphan group proves terminal completion with at least one COMPLETE record.
    for sid, records in sorted(orphans.items()):
        if not any(doc.get("type") == "COMPLETE" for _, doc in records):
            errors.append(
                f"event {records[0][0]}: session {sid} is unknown and the orphan group "
                "has no COMPLETE record"
            )

    for sid, doc in sorted((mirror.get("summaries") or {}).items()):
        label = f"summary {sid}"
        try:
            if doc.get("schema_version") != SUMMARY_SCHEMA:
                raise ValueError(f"unsupported summary schema {doc.get('schema_version')!r}")
            if _safe_session_id(doc.get("session_id"), "session_id") != sid:
                raise ValueError("session_id does not match the loaded identity")
            if sid not in session_ids:
                raise ValueError(f"references unknown session {sid}")
            _stamp(doc.get("completed_at_utc"), "completed_at_utc")
            if doc.get("result") not in SUMMARY_RESULTS:
                raise ValueError(f"invalid summary result {doc.get('result')!r}")
            _safe_string_list(doc.get("evidence"), "evidence")
        except ValueError as exc:
            errors.append(f"{label}: {exc}")

    return errors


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
            if isinstance(event.get("cooperates_with"), list):
                cooperates = list(dict.fromkeys(event["cooperates_with"]))
            else:
                cooperates = list(dict.fromkeys(cooperates))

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
            {**row, "reserved_targets": row.get("declared_targets") or []}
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


def mirror_warnings(mirror: Mapping[str, Any]) -> list[str]:
    """Record shapes that are legal but weaker than they look."""
    warnings: list[str] = []
    for item in mirror.get("events") or []:
        doc = item.get("doc") or {}
        if (doc.get("paths") or []) and not (doc.get("targets") or []):
            warnings.append(
                f"{doc.get('event_id')}: paths declared without targets; "
                "reservations and lifetime overlap read targets only"
            )
    return warnings


def _is_count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _reproduction_matches(item: Mapping[str, Any]) -> bool:
    """Derive the verdict from the numbers; an evidence-free row is unverified."""
    if item.get("matches") is False:
        return False
    if item.get("exit_code") not in (0, None):
        return False
    numbers = [item.get(key) for key in ("passed", "expected_passed", "failed")]
    if not any(_is_count(value) for value in numbers):
        return False
    if _is_count(item.get("failed")) and item["failed"] > 0:
        return False
    passed, expected = item.get("passed"), item.get("expected_passed")
    # A bare passed count with no expectation is not a verdict; require both.
    if not (_is_count(passed) and _is_count(expected)):
        return False
    return passed == expected


def _reproduction_verdict(item: Mapping[str, Any], matched: bool) -> str:
    if matched:
        return "verified"
    # Without both counts there is nothing to compare, however many other
    # numbers the row carries.
    if not (_is_count(item.get("passed")) and _is_count(item.get("expected_passed"))):
        return "unverifiable"
    return "mismatch"


def audit(
    mirror: str | Path | Iterable[str | Path] = DEFAULT_MIRROR,
    *,
    roles: Iterable[str] = ROLES,
    reproduction: Iterable[Mapping[str, Any]] = (),
    now: datetime | None = None,
) -> dict[str, Any]:
    """Produce the integration packet: compatibility, conflicts, roles, reproduction."""
    moment = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    loaded = load_mirror(mirror)
    errors = validate_mirror(loaded)
    rows = compile_reservations(loaded, moment)
    conflicts = find_conflicts(rows)
    # The live view is necessarily empty once every lane is terminal, so the
    # lifetime scan repeats the check over every target a session ever declared.
    lifetime = find_conflicts(rows, lifetime=True)
    warnings = mirror_warnings(loaded)
    role_view = role_receipts(loaded, roles)
    assurance = [entry for entry in role_view.values() if entry["status"] == "ABSENT"]
    reproduction_rows = []
    for item in reproduction:
        row = dict(item)
        row["derived_matches"] = _reproduction_matches(item)
        row["verdict"] = _reproduction_verdict(item, row["derived_matches"])
        reproduction_rows.append(row)
    mismatched = [item for item in reproduction_rows if not item["derived_matches"]]

    counts = loaded["counts"]
    if counts["sessions"] == 0 and counts["events"] == 0 and not errors:
        compatibility = "EMPTY"
    elif counts["sessions"] == 0 or counts["events"] == 0:
        # Identity without activity, or activity without identity: readable in
        # shape but no evidence chain, so never absent and never valid.
        compatibility = "UNREADABLE"
    elif errors:
        compatibility = "INVALID"
    else:
        compatibility = "VALID"

    packet = {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": moment.isoformat().replace("+00:00", "Z"),
        "mirror": {
            "root": loaded["root"],
            "roots": loaded["roots"],
            "record_digest": loaded["record_digest"],
            "counts": loaded["counts"],
        },
        "compatibility": {
            "status": compatibility,
            "errors": errors,
            "warnings": warnings,
            "checked": [
                "session/event/summary schema identifiers",
                "timezone-bearing timestamps",
                "relative coordination paths",
                "repository-qualified targets",
                "unique event ids per session",
                "summary/session agreement",
                "terminal-only orphan events",
            ],
        },
        "sessions": rows,
        "conflicts": {
            "status": "OPEN" if conflicts else "CLEAR",
            "items": conflicts,
            "lifetime_status": "OVERLAP" if lifetime else "CLEAR",
            "lifetime_items": lifetime,
            "note": (
                "status covers live reservations; once every lane is terminal it is "
                "necessarily CLEAR, so lifetime_items is the non-overlap check that "
                "can still fail."
            ),
        },
        "roles": role_view,
        "role_gaps": [entry["role"] for entry in assurance],
        "reproduction": reproduction_rows,
        "reproduction_failures": mismatched,
        "execution_authorized": False,
        "note": (
            "Read-only integration audit of a local coordination mirror. A VALID, "
            "CLEAR result does not authorize execution, merge or publication, and it "
            "does not substitute for the canonical bus compile."
        ),
    }
    packet["packet_digest"] = sha256_digest(packet)
    return packet


def build_index(mirror: str | Path | Iterable[str | Path] = DEFAULT_MIRROR) -> dict[str, Any]:
    """Build a multi-session mirror index from the records actually present.

    ``coordination/bus/INDEX.json`` as first written by the DATA lane is
    single-session: its ``session_record``/``summary_record`` keys and its
    ``listed == actual`` test cannot describe two workers in one mirror. This
    builder emits a v2 index covering every session, which is the merge-safe
    replacement a lead can write after combining branches.
    """
    bases = [Path(mirror)] if isinstance(mirror, (str, Path)) else [Path(item) for item in mirror]
    if len(bases) != 1:
        raise ValueError("mirror index generation requires exactly one root")
    base = bases[0]
    loaded = load_mirror(base)
    if loaded["parse_errors"]:
        raise ValueError("refusing to index a mirror with unreadable records")
    previous: dict[str, Any] = {}
    if (base / "INDEX.json").is_file():
        try:
            candidate = load_json(base / "INDEX.json")
            previous = candidate if isinstance(candidate, dict) else {}
        except (OSError, CanonicalizationError):
            previous = {}
    documents = previous.get("documents") if isinstance(previous.get("documents"), list) else []
    handoff = base / "HANDOFF.md"
    sessions: list[dict[str, Any]] = []
    handoff_targets: list[str] = []
    for sid, session in sorted(loaded["sessions"].items()):
        # Use where each record was actually loaded from: an outbox lane keeps
        # session.json and events/ under a label directory, not sessions/<id>.json.
        session_path = loaded["session_sources"].get(sid, str(base / "sessions" / f"{sid}.json"))
        summary_path = loaded["summary_sources"].get(sid)
        sessions.append({
            "session_id": sid,
            "session_record": session_path,
            "summary_record": summary_path,
        })
        for dependency in session.get("initial_dependencies") or []:
            if isinstance(dependency, str) and dependency not in handoff_targets:
                handoff_targets.append(dependency)
    events = [item["path"] for item in loaded["events"]]
    return {
        "schema_version": "icarus-coordination-index-v2",
        "publication_channel": "LOCAL_MIRROR_ONLY",
        "canonical_bus": "reppiks490/icarus-owner-actions",
        "sessions": sessions,
        "handoff_targets": handoff_targets,
        "events": events,
        "documents": documents,
        "handoff_digest": handoff.as_posix() if handoff.is_file() else None,
    }


def _print_packet(packet: Mapping[str, Any], fmt: str) -> None:
    if fmt == "json":
        print(json.dumps(packet, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False))
        return
    mirror = packet["mirror"]
    print(f"mirror      {' + '.join(mirror.get('roots') or [mirror['root']])}")
    print(f"digest      {mirror['record_digest'][:23]}...")
    print(f"records     sessions={mirror['counts']['sessions']} events={mirror['counts']['events']} "
          f"summaries={mirror['counts']['summaries']}")
    print(f"compatible  {packet['compatibility']['status']}")
    for error in packet["compatibility"]["errors"]:
        print(f"  - {error}")
    for warning in packet["compatibility"].get("warnings") or []:
        print(f"  ! {warning}")
    conflicts = packet["conflicts"]
    print(f"conflicts   live={conflicts['status']} lifetime={conflicts['lifetime_status']}")
    for item in conflicts["items"] + conflicts["lifetime_items"]:
        print(f"  - {item['sessions'][0]} vs {item['sessions'][1]} "
              f"({item['repo']}): {item['path_pairs']}")
    for role, entry in packet["roles"].items():
        handoffs = f"; {len(entry['handoffs'])} handoff(s)" if entry.get("handoffs") else ""
        print(f"role {role:<12} {entry['status']:<8} {entry['detail']}{handoffs}")
    if packet["reproduction"]:
        print("reproduction")
        for item in packet["reproduction"]:
            print(f"  - {item.get('claim')}: passed={item.get('passed')} "
                  f"expected={item.get('expected_passed')} verdict={item.get('verdict')} "
                  f"(claimed matches={item.get('matches')})")
    print(f"execution_authorized={packet['execution_authorized']}")


def _mirrors(args: argparse.Namespace) -> list[str]:
    roots = getattr(args, "mirror", None) or [DEFAULT_MIRROR]
    return list(roots)


def parse_now(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    return _stamp(value, "--now")


def cmd_validate(args: argparse.Namespace) -> int:
    loaded = load_mirror(_mirrors(args))
    errors = validate_mirror(loaded)
    counts = loaded["counts"]
    valid = not errors and counts["sessions"] > 0 and counts["events"] > 0
    print(json.dumps({
        "valid": valid,
        "counts": counts,
        "record_digest": loaded["record_digest"],
        "errors": errors,
        "warnings": mirror_warnings(loaded),
    }, sort_keys=True, indent=2))
    return 0 if valid else 1


def cmd_reservations(args: argparse.Namespace) -> int:
    loaded = load_mirror(_mirrors(args))
    rows = compile_reservations(loaded, parse_now(args.now))
    print(json.dumps(rows, sort_keys=True, indent=2))
    return 0


def cmd_conflicts(args: argparse.Namespace) -> int:
    loaded = load_mirror(_mirrors(args))
    rows = compile_reservations(loaded, parse_now(args.now))
    conflicts = find_conflicts(rows)
    lifetime = find_conflicts(rows, lifetime=True)
    print(json.dumps({
        "status": "OPEN" if conflicts else "CLEAR",
        "items": conflicts,
        "lifetime_status": "OVERLAP" if lifetime else "CLEAR",
        "lifetime_items": lifetime,
    }, sort_keys=True, indent=2))
    # The live view is empty once every lane is terminal; the exit code must
    # still fail on a lifetime overlap or CI would pass over real overlap.
    return 1 if (conflicts or lifetime) else 0


def cmd_index(args: argparse.Namespace) -> int:
    index = build_index(_mirrors(args))
    payload = json.dumps(index, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        target = Path(args.out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(payload, encoding="utf-8")
        print(f"wrote {target} ({len(index['sessions'])} sessions, {len(index['events'])} events)")
    else:
        print(payload, end="")
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    reproduction: list[Mapping[str, Any]] = []
    if args.reproduction:
        value = load_json(Path(args.reproduction))
        if not isinstance(value, list):
            raise ValueError("--reproduction must contain a JSON array")
        reproduction = value
    packet = audit(
        _mirrors(args),
        reproduction=reproduction,
        now=parse_now(args.now),
    )
    if args.out:
        target = Path(args.out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(packet, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
            encoding="utf-8",
        )
    _print_packet(packet, args.format)
    # The exit status must reflect every check the packet prints, not just schema
    # compatibility: a live conflict, a lifetime overlap or a failed reproduction
    # is a failed audit. Role gaps are reported, not exit-failing, because an
    # absent lane is a campaign fact the lead must decide about, not a tool error.
    failed = (
        packet["compatibility"]["status"] != "VALID"
        or packet["conflicts"]["status"] == "OPEN"
        or packet["conflicts"]["lifetime_status"] == "OVERLAP"
        or bool(packet["reproduction_failures"])
    )
    return 1 if failed else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="icarus-integration-audit",
        description=(
            "Read-only audit of the local ICARUS coordination-bus mirror. "
            "Never authorizes execution, merge or publication."
        ),
    )
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--mirror",
        action="append",
        default=None,
        help=f"mirror root (repeatable; default {DEFAULT_MIRROR})",
    )
    common.add_argument("--now", default=None, help="override the audit clock (ISO-8601)")
    sub = parser.add_subparsers(dest="command", required=True)

    validate = sub.add_parser("validate", parents=[common], help="bus-compatibility of the mirror")
    validate.set_defaults(fn=cmd_validate)

    reservations = sub.add_parser("reservations", parents=[common], help="compiled live reservations")
    reservations.set_defaults(fn=cmd_reservations)

    conflicts = sub.add_parser("conflicts", parents=[common], help="reservation conflicts")
    conflicts.set_defaults(fn=cmd_conflicts)

    index = sub.add_parser("index", parents=[common], help="build a multi-session mirror index")
    index.add_argument("--out", default=None)
    index.set_defaults(fn=cmd_index)

    report = sub.add_parser("report", parents=[common], help="write the integration packet")
    report.add_argument("--out", default=None)
    report.add_argument("--reproduction", default=None, help="JSON array of reproduction receipts")
    report.add_argument("--format", choices=("text", "json"), default="text")
    report.set_defaults(fn=cmd_report)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.fn(args) or 0)
    except (OSError, CanonicalizationError, ValueError) as exc:
        print(f"icarus-integration-audit: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
