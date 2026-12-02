"""Coordination-record loading and schema validation for the integration audit."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Mapping

from ..canonical import CanonicalizationError, load_json, sha256_digest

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


def _require_execution_disabled(doc: Mapping[str, Any]) -> None:
    """A lane may carry the flag, but only as false; the audit grants no authority."""
    if "execution_authorized" in doc and doc["execution_authorized"] is not False:
        raise ValueError(
            f"execution_authorized must be false, not {doc['execution_authorized']!r}"
        )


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


def session_is_terminal(
    events: Iterable[Mapping[str, Any]], summary: Mapping[str, Any] | None
) -> bool:
    """Whether a lane finished, independent of any campaign-role naming.

    A terminal event ends the lane unless a later CLAIM/PLAN reopens it; a durable
    summary does the same unless a claim or plan follows its completion time. This
    is the single terminality fact the packet and the role receipts share.
    """
    session_events = list(events)
    terminal_at = -1
    for index, doc in enumerate(session_events):
        if doc.get("type") in TERMINAL_TYPES:
            terminal_at = index
    reopened = terminal_at >= 0 and any(
        doc.get("type") in {"CLAIM", "PLAN"} for doc in session_events[terminal_at + 1:]
    )
    if terminal_at >= 0 and not reopened:
        return True
    if (summary or {}).get("result") not in SUMMARY_RESULTS:
        return False
    try:
        completed_at = _stamp((summary or {}).get("completed_at_utc"), "completed_at_utc")
    except ValueError:
        return True
    for doc in session_events:
        if doc.get("type") not in {"CLAIM", "PLAN"}:
            continue
        try:
            if _stamp(doc.get("at_utc"), "at_utc") > completed_at:
                return False
        except ValueError:
            return False
    return True


def session_has_evidence(
    events: Iterable[Mapping[str, Any]], summary: Mapping[str, Any] | None
) -> bool:
    """Whether a lane published any verification evidence at all."""
    for entry in (summary or {}).get("evidence") or []:
        if isinstance(entry, str) and entry.strip():
            return True
    for doc in events:
        for entry in doc.get("evidence") or []:
            if isinstance(entry, str) and entry.strip():
                return True
    return False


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
            _require_execution_disabled(doc)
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
            _require_execution_disabled(doc)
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
            _require_execution_disabled(doc)
        except ValueError as exc:
            errors.append(f"{label}: {exc}")

    return errors


def authority_declarations(mirror: Mapping[str, Any]) -> list[dict[str, Any]]:
    """List every record that declares execution authority other than false."""
    found: list[dict[str, Any]] = []
    for kind, label in (("sessions", "session"), ("summaries", "summary")):
        for sid, doc in sorted((mirror.get(kind) or {}).items()):
            if "execution_authorized" in doc and doc["execution_authorized"] is not False:
                found.append({"record": f"{label} {sid}", "value": doc["execution_authorized"]})
    for item in mirror.get("events") or []:
        doc = item.get("doc") or {}
        if "execution_authorized" in doc and doc["execution_authorized"] is not False:
            found.append({"record": f"event {doc.get('event_id')}", "value": doc["execution_authorized"]})
    return found

def mirror_warnings(mirror: Mapping[str, Any]) -> list[str]:
    """Record shapes that are legal but weaker than they look."""
    warnings: list[str] = []
    events_by_session: dict[str, list[Mapping[str, Any]]] = {}
    for item in mirror.get("events") or []:
        doc = item.get("doc") or {}
        sid = doc.get("session_id")
        if isinstance(sid, str):
            events_by_session.setdefault(sid, []).append(doc)
    summaries = mirror.get("summaries") or {}
    # A finished lane's paths are a change list, not a live reservation, even
    # when the record is a post-COMPLETE handoff. Only an unfinished session can
    # still be claiming paths it never expressed as targets.
    terminal = {
        sid: session_is_terminal(events, summaries.get(sid))
        for sid, events in events_by_session.items()
    }
    for item in mirror.get("events") or []:
        doc = item.get("doc") or {}
        if doc.get("type") in TERMINAL_TYPES or doc.get("type") == "RELEASE":
            continue
        sid = doc.get("session_id")
        if isinstance(sid, str) and terminal.get(sid):
            continue
        if (doc.get("paths") or []) and not (doc.get("targets") or []):
            warnings.append(
                f"{doc.get('event_id')}: paths declared without targets; "
                "reservations and lifetime overlap read targets only"
            )
    return warnings
