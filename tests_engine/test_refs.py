"""Hermetic tests for the read-only refs snapshot/drift checker."""
from __future__ import annotations

from pathlib import Path

import pytest

from icarus_control.integration_audit import refs


def _live_snapshot() -> dict:
    return {
        "outside_head": {
            "commits": 1,
            "lane_commits": 1,
            "cloud_commits": 1,
            "file_changes": 1,
            "insertions": 2,
            "deletions": 3,
            "branches": [{
                "name": "LEAD",
                "ref": "freebuff/lead",
                "tip": "aaaa1111",
                "ahead": 1,
                "behind": 0,
                "authors": {"A": 1},
                "files_changed": 1,
                "insertions": 2,
                "deletions": 3,
                "areas": {"docs": 1},
            }],
            "cloud_landing": {
                "snapshot_commit": "live-commit",
                "snapshot_parent": "live-parent",
                "snapshot_files": 1,
                "snapshot_insertions": 2,
                "snapshot_deletions": 3,
                "empty_markers": ["live-empty"],
            },
        },
    }


def _recorded_document() -> dict:
    return {
        "scope": {"head_base": "base"},
        "outside_head": {
            "commits": 1,
            "lane_commits": 1,
            "cloud_commits": 1,
            "file_changes": 1,
            "insertions": 2,
            "deletions": 3,
            "branches": [{
                "name": "LEAD",
                "tip": "aaaa1111",
                "ahead": 1,
                "behind": 0,
                "files_changed": 1,
                "insertions": 2,
                "deletions": 3,
            }],
            "cloud_landing": {
                "snapshot_commit": "live-commit",
                "snapshot_parent": "live-parent",
                "snapshot_files": 1,
                "snapshot_insertions": 2,
                "snapshot_deletions": 3,
                "empty_markers": ["live-empty"],
            },
        },
    }


def test_shortstat_parses_changed_and_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        refs,
        "_git",
        lambda *args, **kwargs: " 3 files changed, 10 insertions(+), 2 deletions(-)\n",
    )
    assert refs._shortstat(Path("."), "diff", "--shortstat") == (3, 10, 2)

    monkeypatch.setattr(refs, "_git", lambda *args, **kwargs: "")
    assert refs._shortstat(Path("."), "diff", "--shortstat") == (0, 0, 0)


def test_check_refs_reports_forged_cloud_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    live = _live_snapshot()
    document = _recorded_document()
    document["outside_head"]["cloud_landing"].update({
        "snapshot_commit": "forged",
        "snapshot_parent": "forged-parent",
        "empty_markers": ["recorded-empty"],
    })
    monkeypatch.setattr(refs, "snapshot_refs", lambda root, base: live)

    problems = refs.check_refs(Path("."), document)

    assert problems == [
        "cloud_landing.snapshot_commit: recorded 'forged', live 'live-commit'",
        "cloud_landing.snapshot_parent: recorded 'forged-parent', live 'live-parent'",
        "cloud_landing.empty_markers: recorded ['recorded-empty'], live ['live-empty']",
    ]


def test_check_refs_reports_missing_live_branch(monkeypatch: pytest.MonkeyPatch) -> None:
    live = _live_snapshot()
    live["outside_head"]["branches"] = [{
        "name": "LEAD",
        "ref": "freebuff/lead",
        "missing": True,
        "error": "deleted",
    }]
    monkeypatch.setattr(refs, "snapshot_refs", lambda root, base: live)

    assert refs.check_refs(Path("."), _recorded_document()) == [
        "LEAD: missing from the live repository",
    ]


def test_check_refs_accepts_a_matching_snapshot(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(refs, "snapshot_refs", lambda root, base: _live_snapshot())
    assert refs.check_refs(Path("."), _recorded_document()) == []
