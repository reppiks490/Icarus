"""PEPE ASCENSION — behaviour-driven companion state for ICARUS.

The companion is *presentation only*. It is derived exclusively from real
events already stored in the Sovereign Intelligence Fabric
(:mod:`icarus_engine.intelligence_fabric`); it never invents activity, never
reads market state, and never carries authority. Every payload restates the
repository's authority flags so a consumer cannot mistake motion for meaning.

Two properties keep it usable against a live fabric:

* **Incremental** — a process-local fold memo is advanced with only the rows
  added since the previous poll. When the file signature changes, the folded
  content is re-hashed in streaming batches before the memo is reused, so a
  rewrite cannot leave stale counters behind; the fold itself still costs
  O(new events). The fold is a dozen integers; cue rows are capped.
* **Bounded** — no row list is ever materialised. Reads stream in batches and a
  fabric that is missing, empty or not SQLite degrades to an inert state
  instead of failing the request.

Vocabulary is the fabric's own — ``claim``, ``alert``, ``anomaly``,
``research``, ``risk``, ``system``, ``human_note``, ``agent_note``,
``decision_request``, ``decision_response`` — plus the collaboration
protocol's ``work-kind:*`` and ``transition:*`` tags. No new event type is
invented to drive an animation.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Mapping, Optional, Sequence, Tuple

SCHEMA_VERSION = "icarus-pepe-ascension-v1"

AUTHORITY = {
    "presentation_only": True,
    "paper_only": True,
    "execution_authorized": False,
    "production_decision_authorized": False,
}

BEHAVIORS: Tuple[str, ...] = (
    "idle",
    "deep_reasoning",
    "terminal_execution",
    "debugging",
    "scientific_research",
    "collaboration",
    "skill_acquisition",
    "remote_computation",
    "frustration",
    "breakthrough",
)

BEHAVIOR_LABELS = {
    "idle": "Idle",
    "deep_reasoning": "Deep reasoning",
    "terminal_execution": "Terminal execution",
    "debugging": "Debugging",
    "scientific_research": "Scientific research",
    "collaboration": "Inter-agent collaboration",
    "skill_acquisition": "Skill acquisition",
    "remote_computation": "Remote computation",
    "frustration": "Frustration",
    "breakthrough": "Verified breakthrough",
}

MOODS = {
    "idle": "calm",
    "deep_reasoning": "focused",
    "terminal_execution": "focused",
    "debugging": "frustrated",
    "scientific_research": "focused",
    "collaboration": "social",
    "skill_acquisition": "curious",
    "remote_computation": "curious",
    "frustration": "frustrated",
    "breakthrough": "triumphant",
}

# (minimum xp, id, label) — strictly increasing thresholds.
RANKS: Tuple[Tuple[int, str, str], ...] = (
    (0, "hatchling", "Hatchling"),
    (4, "scout", "Scout"),
    (9, "analyst", "Analyst"),
    (16, "researcher", "Researcher"),
    (25, "architect", "Architect"),
    (36, "luminary", "Luminary"),
    (49, "ascended_omega", "Ascended \u03a9"),
)

FAILURE_TRANSITIONS = {"failed", "rejected", "expired"}
SUCCESS_TRANSITIONS = {"completed"}
COLLABORATION_TRANSITIONS = {"challenge", "challenge_response", "escalated"}
SCIENTIFIC_WORK_KINDS = {
    "evidence", "model_review", "hypothesis_challenge", "cross_verification",
    "investigation", "risk_review",
}
COLLABORATION_WORK_KINDS = {"delegation", "synthesis"}
FAILURE_EVENT_TYPES = {"anomaly", "risk", "alert"}
FRUSTRATION_STREAK = 3
MAX_CUES = 8
FRESH_SECONDS = 900.0
FABRIC_ENV = "ICARUS_FABRIC_DB"
FABRIC_CANDIDATES = ("intelligence_fabric.db", os.path.join("state", "intelligence_fabric.db"))
CACHE_LIMIT = 4


# ── record helpers ────────────────────────────────────────────────────────────
def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _payload(event: Mapping[str, Any]) -> Mapping[str, Any]:
    return _mapping(event.get("payload"))


def _tag_set(event: Mapping[str, Any]) -> set:
    tags = event.get("tags")
    if isinstance(tags, (str, bytes)) or tags is None:
        return set()
    try:
        return {str(tag) for tag in tags}
    except TypeError:
        return set()


def _work_kind(event: Mapping[str, Any]) -> Optional[str]:
    for tag in _tag_set(event):
        if tag.startswith("work-kind:"):
            return tag.split(":", 1)[1]
    request = _mapping(_payload(event).get("request"))
    kind = request.get("work_kind")
    return str(kind) if isinstance(kind, str) else None


def _transition(event: Mapping[str, Any]) -> Optional[str]:
    value = _payload(event).get("transition")
    if isinstance(value, str):
        return value
    for tag in _tag_set(event):
        if tag.startswith("transition:"):
            return tag.split(":", 1)[1]
    return None


def _evidence(event: Mapping[str, Any]) -> Sequence[Any]:
    value = event.get("evidence_ids")
    if isinstance(value, (str, bytes)) or value is None:
        return ()
    try:
        return tuple(value)
    except TypeError:
        return ()


def _is_failure(event: Mapping[str, Any]) -> bool:
    """A completed or explicitly collaborative transition is never a failure.

    ``risk`` and ``alert`` describe attention on the work, not its outcome, so
    a risk review that *completed* must not animate as debugging or feed a
    frustration streak.
    """
    transition = _transition(event)
    if transition in SUCCESS_TRANSITIONS or transition in COLLABORATION_TRANSITIONS:
        return False
    return event.get("event_type") in FAILURE_EVENT_TYPES or transition in FAILURE_TRANSITIONS


def _is_verified(event: Mapping[str, Any]) -> bool:
    if event.get("event_type") == "decision_response":
        return True
    return _transition(event) in SUCCESS_TRANSITIONS and bool(_evidence(event))


def _xp_for(event: Mapping[str, Any]) -> int:
    """Deterministic experience contribution; no wall clock involved."""
    if event.get("event_type") == "decision_response":
        return 2
    transition = _transition(event)
    if transition in SUCCESS_TRANSITIONS:
        return 3 if _evidence(event) else 1
    if transition == "challenge_response":
        return 1
    return 0


# ── classification ────────────────────────────────────────────────────────────
def classify(event: Mapping[str, Any], failure_streak: int = 0) -> str:
    """Map one fabric record to exactly one behaviour.

    Precedence is explicit and stable: a verified result outranks a bad streak,
    a bad streak outranks a single failure, and a failure outranks the work it
    interrupted. Callers get the same answer for the same record and streak.
    """
    event_type = event.get("event_type")
    transition = _transition(event)
    work_kind = _work_kind(event)

    if _is_verified(event):
        return "breakthrough"
    if failure_streak >= FRUSTRATION_STREAK:
        return "frustration"
    if _is_failure(event):
        return "debugging"
    if event.get("source_kind") == "foreign_lens":
        return "remote_computation"
    if (
        event_type == "decision_request"
        or transition in COLLABORATION_TRANSITIONS
        or work_kind in COLLABORATION_WORK_KINDS
    ):
        return "collaboration"
    if work_kind in SCIENTIFIC_WORK_KINDS or transition == "evidence_added":
        return "scientific_research"
    if (event_type == "research" or work_kind == "research"
            or transition in {"accepted", "started", "partial_result"}):
        # A collaboration request carries work-kind:research on an agent_note
        # root; it is reasoning work, not idle time.
        return "deep_reasoning"
    if event_type == "claim":
        return "skill_acquisition"
    if event_type == "system":
        return "terminal_execution"
    return "idle"


def _intensity(event: Mapping[str, Any], behavior: str) -> float:
    severity = event.get("severity")
    base = 0.35
    if isinstance(severity, int) and not isinstance(severity, bool):
        base += 0.06 * max(0, min(5, severity))
    if event.get("event_type") in FAILURE_EVENT_TYPES:
        base += 0.1
    if behavior == "breakthrough":
        base += 0.15
    return round(min(1.0, base), 3)


def _rank_for(xp: int) -> Dict[str, Any]:
    index = 0
    for position, (threshold, _id, _label) in enumerate(RANKS):
        if xp >= threshold:
            index = position
    threshold, rank_id, label = RANKS[index]
    if index + 1 < len(RANKS):
        next_xp = RANKS[index + 1][0]
        span = max(1, next_xp - threshold)
        progress = round(min(1.0, (xp - threshold) / span), 3)
        next_label = RANKS[index + 1][2]
    else:
        next_xp = None
        progress = 1.0
        next_label = None
    return {
        "index": index,
        "id": rank_id,
        "label": label,
        "omega": rank_id == "ascended_omega",
        "xp": xp,
        "level_floor": threshold,
        "next_xp": next_xp,
        "next_label": next_label,
        "progress": progress,
    }


# ── fold ──────────────────────────────────────────────────────────────────────
def _new_fold() -> Dict[str, Any]:
    return {
        "xp": 0,
        "verified": 0,
        "failures": 0,
        "completed": 0,
        "collaborations": 0,
        "research": 0,
        "events": 0,
        "streak": 0,
        "last_sequence": 0,
        "last_event_id": None,
        "last_at": None,
        "behavior": "idle",
        "since": None,
        "event_id": None,
        "intensity": 0.35,
    }


def _fold_event(fold: Dict[str, Any], event: Mapping[str, Any]) -> Optional[str]:
    """Advance the accumulator by one record; return its behaviour."""
    sequence = event.get("sequence")
    if isinstance(sequence, bool) or not isinstance(sequence, int):
        return None
    failure = _is_failure(event)
    fold["events"] += 1
    if sequence >= fold["last_sequence"]:
        # Keep the head row with the head sequence so an append can be told
        # apart from a replacement that reuses the same first records.
        fold["last_sequence"] = sequence
        fold["last_event_id"] = event.get("event_id")
    stamp = _parse_time(event.get("received_at"))
    if stamp is not None:
        previous = _parse_time(fold.get("last_at"))
        # Freshness follows the newest record *time*, not the last row appended:
        # a backfilled event must not age out activity that is still live.
        if previous is None or stamp >= previous:
            fold["last_at"] = event.get("received_at")
    fold["streak"] = fold["streak"] + 1 if failure else 0
    if failure:
        fold["failures"] += 1
    fold["xp"] += _xp_for(event)
    if _is_verified(event):
        fold["verified"] += 1
    if _transition(event) in SUCCESS_TRANSITIONS:
        fold["completed"] += 1
    action = classify(event, fold["streak"])
    if action == "collaboration":
        fold["collaborations"] += 1
    elif action in {"scientific_research", "deep_reasoning"}:
        fold["research"] += 1
    if action != "idle":
        if action != fold["behavior"]:
            fold["since"] = event.get("received_at")
            fold["event_id"] = event.get("event_id")
        fold["behavior"] = action
        fold["intensity"] = _intensity(event, action)
    return action


def _parse_time(value: Any) -> Optional[datetime]:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _activity_age(fold: Mapping[str, Any], now: Any) -> Optional[float]:
    moment = _parse_time(now)
    since = _parse_time(fold.get("last_at") or fold.get("since"))
    if moment is None or since is None:
        return None
    return max(0.0, (moment - since).total_seconds())


def _state(
    fold: Mapping[str, Any],
    *,
    cues: Sequence[Mapping[str, Any]],
    cue_cursor: int,
    pending: bool,
    available: bool,
    reason: Optional[str],
    now: Any,
) -> Dict[str, Any]:
    age = _activity_age(fold, now)
    behavior = str(fold["behavior"])
    if age is not None and age > FRESH_SECONDS and behavior != "idle":
        behavior = "idle"
        reason = reason or "inactive"
    return {
        "schema_version": SCHEMA_VERSION,
        **AUTHORITY,
        "available": bool(available),
        "reason": reason,
        "reset": False,
        "cursor": int(fold["last_sequence"]),
        "fabric_id": "",
        "cue_cursor": int(cue_cursor),
        "pending": bool(pending),
        "activity_age_seconds": None if age is None else round(age, 3),
        "last_activity_at": fold.get("last_at"),
        "rank": _rank_for(int(fold["xp"])),
        "behavior": {
            "id": behavior,
            "label": BEHAVIOR_LABELS[behavior],
            "mood": MOODS[behavior],
            "intensity": float(fold["intensity"]) if behavior != "idle" else 0.2,
            "since": fold["since"],
            "event_id": fold["event_id"],
        },
        "counters": {
            "events": int(fold["events"]),
            "verified": int(fold["verified"]),
            "failures": int(fold["failures"]),
            "completed": int(fold["completed"]),
            "collaborations": int(fold["collaborations"]),
            "research": int(fold["research"]),
        },
        "cues": list(cues),
    }


def _cue(event: Mapping[str, Any], behavior: str, sequence: Any) -> Dict[str, Any]:
    return {
        "sequence": sequence if isinstance(sequence, int) else event.get("sequence"),
        "event_id": event.get("event_id"),
        "behavior": behavior,
        "at": event.get("received_at"),
        "intensity": _intensity(event, behavior),
    }


def _empty_state(reason: str, after_sequence: int, now: Any) -> Dict[str, Any]:
    state = _state(_new_fold(), cues=(), cue_cursor=after_sequence, pending=False,
                   available=False, reason=reason, now=now)
    # Nothing was read, so report the caller's cursor rather than a fabricated
    # regression to zero: a transient unreadable fabric must not rewind clients.
    state["cursor"] = after_sequence
    return state


# ── pure derivation (tests, CLI, replay) ─────────────────────────────────────
def derive(
    events: Iterable[Mapping[str, Any]],
    *,
    after_sequence: int = 0,
    available: bool = True,
    reason: Optional[str] = None,
    now: Any = None,
) -> Dict[str, Any]:
    """Fold an arbitrary iterable of fabric records into one snapshot."""
    fold = _new_fold()
    cues: List[Dict[str, Any]] = []
    examined = 0
    cue_cursor = after_sequence
    pending = False
    for event in events:
        if not isinstance(event, Mapping):
            continue
        action = _fold_event(fold, event)
        if action is None or not isinstance(event.get("sequence"), int):
            continue
        sequence = int(event["sequence"])
        if sequence <= after_sequence:
            continue
        if examined >= MAX_CUES:
            # Keep folding for exact rank/counters; only the cue window is capped.
            pending = True
            continue
        examined += 1
        cue_cursor = max(cue_cursor, sequence)
        if action != "idle":
            cues.append(_cue(event, action, sequence))
    return _state(fold, cues=cues, cue_cursor=cue_cursor, pending=pending,
                  available=available, reason=reason, now=now)


# ── fabric read (read-only, incremental, bounded) ────────────────────────────
def fabric_path(path: Optional[str] = None, base_dir: Optional[str] = None) -> str:
    """Explicit path first, then the two conventional engine locations."""
    explicit = (path or os.environ.get(FABRIC_ENV) or "").strip()
    if explicit:
        return explicit
    if base_dir:
        for relative in FABRIC_CANDIDATES:
            candidate = Path(base_dir) / relative
            if candidate.is_file():
                return str(candidate)
    return ""


_CACHE: Dict[str, Dict[str, Any]] = {}
_CACHE_LOCK = threading.Lock()


def _decode(row: Sequence[Any]) -> Optional[Dict[str, Any]]:
    try:
        envelope = json.loads(str(row[2]))
    except (TypeError, ValueError):
        return None
    if not isinstance(envelope, dict):
        return None
    envelope.setdefault("sequence", int(row[0]))
    envelope.setdefault("event_id", str(row[1]))
    envelope.setdefault("attention_score", float(row[3]))
    return envelope


def _rows(connection: sqlite3.Connection, after: int = 0, batch: int = 512) -> Iterator[Mapping[str, Any]]:
    cursor = connection.execute(
        "SELECT sequence, event_id, envelope_json, attention_score "
        "FROM fabric_events WHERE sequence > ? ORDER BY sequence ASC",
        (after,),
    )
    while True:
        rows = cursor.fetchmany(batch)
        if not rows:
            return
        for row in rows:
            decoded = _decode(row)
            if decoded is not None:
                yield decoded


def _cue_window(connection: sqlite3.Connection, after: int) -> Tuple[List[Dict[str, Any]], int, bool]:
    """Cues after `after`, carrying the real failure streak in from context."""
    rows = connection.execute(
        "SELECT sequence, event_id, envelope_json, attention_score "
        "FROM fabric_events WHERE sequence > ? ORDER BY sequence ASC LIMIT ?",
        (after, MAX_CUES + 1),
    ).fetchall()
    # One row over the cap decides `pending` without reading the rest of the
    # fabric; the cursor advances past silent events so a poll cannot loop.
    pending = len(rows) > MAX_CUES
    window = rows[:MAX_CUES]
    streak = 0
    if window:
        # Context rows recover the streak a window starts inside, so the third
        # consecutive failure cues frustration exactly like the standing state.
        seeds = connection.execute(
            "SELECT sequence, event_id, envelope_json, attention_score "
            "FROM fabric_events WHERE sequence <= ? ORDER BY sequence DESC LIMIT ?",
            (after, FRUSTRATION_STREAK - 1),
        ).fetchall()
        for row in reversed(seeds):
            event = _decode(row)
            if event is not None:
                streak = streak + 1 if _is_failure(event) else 0
    cue_cursor = after
    cues: List[Dict[str, Any]] = []
    for row in window:
        sequence = int(row[0])
        # Advance over undecodable rows too: a corrupt envelope must not pin
        # the client cursor (and its fast re-poll) forever.
        cue_cursor = max(cue_cursor, sequence)
        event = _decode(row)
        if event is None:
            continue
        streak = streak + 1 if _is_failure(event) else 0
        action = classify(event, streak)
        if action != "idle":
            cues.append(_cue(event, action, sequence))
    return cues, cue_cursor, pending


def _generation(connection: sqlite3.Connection) -> str:
    """Stable identity for one fabric generation.

    Only the first record names the generation, so appending never looks like
    a replacement and the client is not told to restart. Divergence behind the
    cached head is caught separately by the prefix fingerprint and head check
    in snapshot().
    """
    row = connection.execute(
        "SELECT event_id FROM fabric_events ORDER BY sequence ASC LIMIT 1"
    ).fetchone()
    if not row:
        return ""
    return hashlib.sha256(str(row[0]).encode("utf-8")).hexdigest()[:32]


def _history_hash(connection: sqlite3.Connection, head_sequence: int) -> str:
    """Content hash of every row the cached fold has already consumed.

    Streaming batches keep memory flat. Comparing it whenever the file changed
    catches a rewritten envelope even when the rewrite is accompanied by an
    append (which the count/head shape alone cannot distinguish).
    """
    if head_sequence <= 0:
        return ""
    digest = hashlib.sha256()
    cursor = connection.execute(
        "SELECT event_id, envelope_json FROM fabric_events "
        "WHERE sequence <= ? ORDER BY sequence ASC",
        (int(head_sequence),),
    )
    while True:
        rows = cursor.fetchmany(512)
        if not rows:
            break
        for row in rows:
            digest.update(str(row[0]).encode("utf-8"))
            digest.update(b"\n")
            digest.update(str(row[1]).encode("utf-8"))
            digest.update(b"\n")
    return digest.hexdigest()[:32]


def _remember(path: str, signature: Tuple[int, ...], generation: str,
              history: str, fold: Mapping[str, Any]) -> None:
    with _CACHE_LOCK:
        if len(_CACHE) >= CACHE_LIMIT and path not in _CACHE:
            _CACHE.pop(next(iter(_CACHE)), None)
        _CACHE[path] = {
            "signature": signature,
            "generation": generation,
            "history": history,
            "head_sequence": int(fold["last_sequence"]),
            "head_id": fold["last_event_id"],
            "fold": dict(fold),
        }


def snapshot(path: Optional[str] = None, *, after_sequence: int = 0, now: Any = None,
             base_dir: Optional[str] = None) -> Dict[str, Any]:
    """Compose companion state from the real fabric, reading only new rows."""
    if isinstance(after_sequence, bool) or not isinstance(after_sequence, int) or after_sequence < 0:
        raise ValueError("after_sequence must be a non-negative integer")
    # The endpoint must age out month-old activity; derive() stays clock-free
    # for deterministic replay, while snapshot() reflects the current moment.
    moment = datetime.now(timezone.utc) if now is None else now
    target = fabric_path(path, base_dir)
    if not target or not Path(target).is_file():
        return _empty_state("fabric_unlinked", after_sequence, moment)
    try:
        stat = os.stat(target)
        connection = sqlite3.connect(Path(target).resolve().as_uri() + "?mode=ro", uri=True)
    except (OSError, sqlite3.Error):
        return _empty_state("fabric_unreadable", after_sequence, moment)
    try:
        try:
            count, maximum = connection.execute(
                "SELECT COUNT(*), COALESCE(MAX(sequence), 0) FROM fabric_events"
            ).fetchone()
        except sqlite3.Error:
            return _empty_state("fabric_unreadable", after_sequence, moment)
        count, maximum = int(count), int(maximum)
        generation = _generation(connection)
        signature = (int(stat.st_size), int(stat.st_mtime_ns), count, maximum,
                     int(stat.st_dev), int(stat.st_ino))
        reset = False
        with _CACHE_LOCK:
            entry = _CACHE.get(target)
            same_fabric = entry is not None and entry["generation"] == generation
            if same_fabric and entry["head_sequence"]:
                # Appends keep the cached head; a replacement must still have
                # the same row at that sequence.
                head = connection.execute(
                    "SELECT event_id FROM fabric_events WHERE sequence = ?",
                    (entry["head_sequence"],),
                ).fetchone()
                same_fabric = bool(head) and head[0] == entry["head_id"]
            if same_fabric and entry["signature"] != signature:
                # The file changed: it is either an append or a rewrite (or
                # both). Re-read the folded content and prove it is unchanged
                # before extending the memo, so stale counters cannot survive.
                same_fabric = (_history_hash(connection, entry["head_sequence"])
                               == entry["history"])
            current = same_fabric and entry["signature"] == signature
            extendable = (same_fabric
                          and entry["fold"]["events"] <= count
                          and entry["fold"]["last_sequence"] <= maximum)
            # A cold fold that abandons real history is a generation change the
            # client must apply even when the first record is unchanged.
            reset = bool(entry is not None and entry["fold"]["events"] > 0
                         and not (current or extendable))
            fold = dict(entry["fold"]) if (current or extendable) else _new_fold()
            start = None if current else (int(fold["last_sequence"]) if extendable else 0)
        if start is not None:
            for event in _rows(connection, after=start):
                _fold_event(fold, event)
            _remember(target, signature, generation,
                      _history_hash(connection, fold["last_sequence"]), fold)
        cues, cue_cursor, pending = _cue_window(connection, after_sequence)
    except sqlite3.Error:
        return _empty_state("fabric_unreadable", after_sequence, moment)
    finally:
        connection.close()
    state = _state(fold, cues=cues, cue_cursor=cue_cursor, pending=pending,
                   available=True, reason=None, now=moment)
    state["fabric_id"] = generation
    state["reset"] = reset
    return state


def main(argv: Optional[Sequence[str]] = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Print the PEPE ASCENSION snapshot as JSON.")
    parser.add_argument("--fabric", default=None, help=f"fabric database (default: ${FABRIC_ENV})")
    parser.add_argument("--after", type=int, default=0, help="only emit cues after this sequence")
    arguments = parser.parse_args(argv)
    print(json.dumps(snapshot(arguments.fabric, after_sequence=arguments.after), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":  # pragma: no cover - manual entry point
    raise SystemExit(main())