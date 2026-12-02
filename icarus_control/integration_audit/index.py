"""Multi-session mirror index generation."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

from ..canonical import CanonicalizationError, load_json
from .records import DEFAULT_MIRROR, load_mirror


def _repository_root(base: Path) -> Path:
    """The nearest Git worktree root at or above ``base``, else ``base``."""
    for parent in (base, *base.parents):
        if (parent / ".git").exists():
            return parent
    return base


def _coordination_path(value: str | Path | None, base: Path) -> str | None:
    """Index paths are coordination paths, not host paths.

    Inside a Git worktree they are repository-relative, which keeps the DATA
    lane's ``coordination/bus/HANDOFF.md`` contract; a mirror outside a
    worktree is described relative to itself. Neither result depends on the
    working directory, so indexing the same mirror from two directories is
    stable. A path outside the chosen root is preserved as POSIX.
    """
    if not value:
        return None
    path = Path(value).resolve()
    try:
        return path.relative_to(_repository_root(base.resolve())).as_posix()
    except ValueError:
        return path.as_posix()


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
        session_path = _coordination_path(
            loaded["session_sources"].get(sid, str(base / "sessions" / f"{sid}.json")), base
        )
        summary_path = _coordination_path(loaded["summary_sources"].get(sid), base)
        sessions.append({
            "session_id": sid,
            "session_record": session_path,
            "summary_record": summary_path,
        })
        for dependency in session.get("initial_dependencies") or []:
            if isinstance(dependency, str) and dependency not in handoff_targets:
                handoff_targets.append(dependency)
    events = [_coordination_path(item["path"], base) for item in loaded["events"]]
    return {
        "schema_version": "icarus-coordination-index-v2",
        "publication_channel": "LOCAL_MIRROR_ONLY",
        "canonical_bus": "reppiks490/icarus-owner-actions",
        "sessions": sessions,
        "handoff_targets": handoff_targets,
        "events": events,
        "documents": documents,
        "handoff_digest": _coordination_path(handoff, base) if handoff.is_file() else None,
    }
