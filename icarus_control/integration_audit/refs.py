"""Read-only snapshot and drift check for the refs outside HEAD.

``HISTORY.md`` §8 records a point-in-time view of the four unmerged lane
branches and the cloud-landing refs. The refs move, so the document must not
silently become a claim about the present. This module re-reads the refs and
compares them with the recorded snapshot; it never writes a record, merges,
fetches or changes a ref.
"""
from __future__ import annotations

import re
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

BRANCHES = (
    ("LEAD", "freebuff/complete-all-icarus-goals"),
    ("DATA", "freebuff/icarus-data-readiness-audit"),
    ("RELIABILITY", "freebuff/icarus-reliability-audit-and-claim"),
    ("SCIENCE", "freebuff/icarus-science-worker-audit-guidelines"),
)

_SHORTSTAT = re.compile(
    r"(?P<files>\d+) files? changed"
    r"(?:, (?P<insertions>\d+) insertions?\(\+\))?"
    r"(?:, (?P<deletions>\d+) deletions?\(-\))?"
)


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return result.stdout.strip()


def _count(root: Path, *args: str) -> int:
    return int(_git(root, *args).strip() or 0)


def _shortstat(root: Path, *args: str) -> tuple[int, int, int]:
    match = _SHORTSTAT.search(_git(root, *args))
    if not match:
        return 0, 0, 0
    return (
        int(match.group("files") or 0),
        int(match.group("insertions") or 0),
        int(match.group("deletions") or 0),
    )


def _areas(root: Path, base: str, ref: str) -> dict[str, int]:
    paths = _git(root, "diff", "--name-only", f"{base}...{ref}").splitlines()
    counts = Counter(path.split("/", 1)[0] if "/" in path else "." for path in paths)
    return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))


def _authors(root: Path, base: str, ref: str) -> dict[str, int]:
    names = _git(root, "log", f"{base}..{ref}", "--format=%an").splitlines()
    counts = Counter(name for name in names if name)
    return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))


def snapshot_refs(root: str | Path = ".", base: str = "HEAD") -> dict[str, Any]:
    """Return the live out-of-HEAD ref view, with ``base`` as the behind base."""
    root = Path(root)
    head = _git(root, "rev-parse", "--short", "HEAD")
    branches: list[dict[str, Any]] = []
    lane_commits = 0
    file_changes = 0
    insertions = 0
    deletions = 0
    for name, ref in BRANCHES:
        tip = _git(root, "rev-parse", "--short", ref)
        ahead = _count(root, "rev-list", "--count", f"{base}..{ref}")
        behind = _count(root, "rev-list", "--count", f"{ref}..{base}")
        files, added, removed = _shortstat(root, "diff", "--shortstat", f"{base}...{ref}")
        lane_commits += ahead
        file_changes += files
        insertions += added
        deletions += removed
        branches.append({
            "name": name,
            "ref": ref,
            "tip": tip,
            "ahead": ahead,
            "behind": behind,
            "authors": _authors(root, base, ref),
            "files_changed": files,
            "insertions": added,
            "deletions": removed,
            "areas": _areas(root, base, ref),
        })
    outside = len([line for line in _git(root, "rev-list", "--all", "--not", "HEAD").splitlines() if line])
    all_refs = _count(root, "rev-list", "--count", "--all")
    return {
        "observed_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "head": head,
        "head_base": _git(root, "rev-parse", "--short", base),
        "outside_head": {
            "commits": outside,
            "lane_commits": lane_commits,
            "cloud_commits": max(0, outside - lane_commits),
            "file_changes": file_changes,
            "insertions": insertions,
            "deletions": deletions,
            "branches": branches,
        },
        "all_refs_commits": all_refs,
    }


def _compare(problems: list[str], label: str, expected: Any, actual: Any) -> None:
    if expected != actual:
        problems.append(f"{label}: recorded {expected!r}, live {actual!r}")


def check_refs(
    root: str | Path,
    document: Mapping[str, Any],
    base: str | None = None,
) -> list[str]:
    """Compare a recorded ``HISTORY.json`` snapshot with the live refs."""
    scope = document.get("scope") or {}
    recorded = document.get("outside_head") or {}
    selected_base = base or str(scope.get("head_base") or "HEAD")
    live = snapshot_refs(root, selected_base)["outside_head"]
    problems: list[str] = []
    _compare(problems, "outside_head.commits", recorded.get("commits"), live["commits"])
    _compare(problems, "outside_head.lane_commits", recorded.get("lane_commits"), live["lane_commits"])
    _compare(problems, "outside_head.cloud_commits", recorded.get("cloud_commits"), live["cloud_commits"])
    _compare(problems, "outside_head.file_changes", recorded.get("file_changes"), live["file_changes"])
    _compare(problems, "outside_head.insertions", recorded.get("insertions"), live["insertions"])
    _compare(problems, "outside_head.deletions", recorded.get("deletions"), live["deletions"])
    recorded_branches = {
        str(branch.get("name")): branch
        for branch in recorded.get("branches") or []
        if isinstance(branch, Mapping)
    }
    for branch in live["branches"]:
        expected = recorded_branches.get(branch["name"])
        if expected is None:
            problems.append(f"{branch['name']}: missing from the recorded snapshot")
            continue
        for field in ("tip", "ahead", "behind", "files_changed", "insertions", "deletions"):
            _compare(problems, f"{branch['name']}.{field}", expected.get(field), branch[field])
    return problems
