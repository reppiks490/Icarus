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


class RefsError(ValueError):
    """A git query needed for the ref snapshot failed."""


def _git(root: Path, *args: str) -> str:
    try:
        result = subprocess.run(
            ["git", "-C", str(root), *args],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "").strip().splitlines()
        message = detail[-1] if detail else f"exit {exc.returncode}"
        raise RefsError(f"git {' '.join(args)} failed: {message}") from exc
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


def _cloud_landing(root: Path, branch_tips: set[str]) -> dict[str, Any]:
    """Read the five Freebuff cloud refs, including empty marker commits."""
    raw = _git(
        root,
        "for-each-ref",
        "--format=%(refname) %(objectname:short)",
        "refs/freebuff/landing/*/cloud",
    )
    commits: list[dict[str, Any]] = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        ref, tip = line.split(" ", 1)
        if tip in branch_tips:
            continue
        parents = _git(root, "show", "-s", "--format=%P", tip).split()
        parent = parents[0][:8] if parents else ""
        if parent:
            files, insertions, deletions = _shortstat(root, "diff", "--shortstat", parent, tip)
        else:
            files, insertions, deletions = 0, 0, 0
        commits.append({
            "commit": tip,
            "ref": ref,
            "parent": parent,
            "files": files,
            "insertions": insertions,
            "deletions": deletions,
            "empty": files == 0 and insertions == 0 and deletions == 0,
        })
    commits.sort(key=lambda item: (item["commit"], item["ref"]))
    snapshot = next((item for item in commits if not item["empty"]), None)
    return {
        "commits": commits,
        "snapshot_commit": (snapshot or {}).get("commit"),
        "snapshot_parent": (snapshot or {}).get("parent"),
        "snapshot_files": (snapshot or {}).get("files", 0),
        "snapshot_insertions": (snapshot or {}).get("insertions", 0),
        "snapshot_deletions": (snapshot or {}).get("deletions", 0),
        "empty_markers": [item["commit"] for item in commits if item["empty"]],
    }


def snapshot_refs(root: str | Path = ".", base: str = "HEAD") -> dict[str, Any]:
    """Return the live out-of-HEAD ref view, with ``base`` as the behind base."""
    root = Path(root)
    _git(root, "rev-parse", "--verify", f"{base}^{{commit}}")
    head = _git(root, "rev-parse", "--short", "HEAD")
    branches: list[dict[str, Any]] = []
    lane_commits = 0
    file_changes = 0
    insertions = 0
    deletions = 0
    branch_tips: set[str] = set()
    for name, ref in BRANCHES:
        try:
            tip = _git(root, "rev-parse", "--short", ref)
            ahead = _count(root, "rev-list", "--count", f"{base}..{ref}")
            behind = _count(root, "rev-list", "--count", f"{ref}..{base}")
            files, added, removed = _shortstat(root, "diff", "--shortstat", f"{base}...{ref}")
            authors = _authors(root, base, ref)
            areas = _areas(root, base, ref)
        except RefsError as exc:
            branches.append({
                "name": name,
                "ref": ref,
                "missing": True,
                "error": str(exc),
            })
            continue
        branch_tips.add(tip)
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
            "authors": authors,
            "files_changed": files,
            "insertions": added,
            "deletions": removed,
            "areas": areas,
        })
    cloud = _cloud_landing(root, branch_tips)
    outside = len([line for line in _git(root, "rev-list", "--all", "--not", "HEAD").splitlines() if line])
    all_refs = _count(root, "rev-list", "--count", "--all")
    tracked = lane_commits + len(cloud["commits"])
    return {
        "observed_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "head": head,
        "head_base": _git(root, "rev-parse", "--short", base),
        "outside_head": {
            "commits": outside,
            "lane_commits": lane_commits,
            "cloud_commits": len(cloud["commits"]),
            "tracked_commits": tracked,
            "other_commits": max(0, outside - tracked),
            "file_changes": file_changes,
            "insertions": insertions,
            "deletions": deletions,
            "branches": branches,
            "cloud_landing": cloud,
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
        if branch.get("missing"):
            problems.append(f"{branch['name']}: missing from the live repository")
            continue
        for field in ("tip", "ahead", "behind", "files_changed", "insertions", "deletions"):
            _compare(problems, f"{branch['name']}.{field}", expected.get(field), branch[field])
    recorded_cloud = recorded.get("cloud_landing") or {}
    live_cloud = live.get("cloud_landing") or {}
    for field in ("snapshot_commit", "snapshot_parent", "snapshot_files", "snapshot_insertions", "snapshot_deletions"):
        _compare(problems, f"cloud_landing.{field}", recorded_cloud.get(field), live_cloud.get(field))
    _compare(
        problems,
        "cloud_landing.empty_markers",
        sorted(recorded_cloud.get("empty_markers") or []),
        sorted(live_cloud.get("empty_markers") or []),
    )
    return problems
