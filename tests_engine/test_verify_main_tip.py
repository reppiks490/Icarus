from __future__ import annotations

import json

import pytest

from icarus_engine import verify


TIP = "a" * 40


def _check_tip(tmp_path, commit, *, runs=None):
    (tmp_path / "icarus_engine").mkdir()
    (tmp_path / "commit.json").write_text(json.dumps(commit), encoding="utf-8")
    payload = {"workflow_runs": []} if runs is None else runs
    (tmp_path / "runs.json").write_text(json.dumps(payload), encoding="utf-8")
    return verify.main([
        "--root", str(tmp_path), "--main-tip", "--branch-sha", TIP,
        "--runs-json", str(tmp_path / "runs.json"),
        "--commit-json", str(tmp_path / "commit.json"),
    ])


def test_rename_out_of_source_tree_requires_verification(tmp_path, capsys):
    commit = {"sha": TIP, "files": [
        {"status": "renamed", "filename": "docs/retired.md",
         "previous_filename": "icarus_engine/retired.py"},
    ]}
    assert _check_tip(tmp_path, commit) == 1
    assert "has no verify run" in capsys.readouterr().err


def test_rename_within_documentation_is_exempt(tmp_path, capsys):
    commit = {"sha": TIP, "files": [
        {"status": "renamed", "filename": "docs/new.md", "previous_filename": "docs/old.md"},
    ]}
    assert _check_tip(tmp_path, commit) == 0
    assert "needs no code verification" in capsys.readouterr().out


@pytest.mark.parametrize("commit", [
    {"sha": "b" * 40, "files": [{"status": "added", "filename": "docs/guide.md"}]},
    {"sha": TIP, "files": [{"status": "renamed", "filename": "docs/guide.md"}]},
    {"sha": TIP, "files": [{"status": "unexpected", "filename": "docs/guide.md"}]},
    {"sha": TIP, "files": [{"status": "modified", "filename": "docs/../icarus_engine/rules.json"}]},
    {"sha": TIP, "files": [None]},
])
def test_unusable_file_evidence_cannot_exempt_tip(tmp_path, commit):
    assert _check_tip(tmp_path, commit) == 1


def test_verified_tip_does_not_need_file_exemption(tmp_path, capsys):
    commit = {"sha": "b" * 40, "files": []}
    runs = {"workflow_runs": [
        {"head_sha": TIP, "status": "completed", "conclusion": "success"},
    ]}
    assert _check_tip(tmp_path, commit, runs=runs) == 0
    assert "is verified by a successful verify run" in capsys.readouterr().out


@pytest.mark.parametrize("runs", [
    {"message": "Service unavailable"},
    {"workflow_runs": [None]},
    {"workflow_runs": [{}]},
    {"workflow_runs": [{"head_sha": TIP}]},
])
def test_malformed_run_evidence_cannot_exempt_tip(tmp_path, capsys, runs):
    commit = {"sha": TIP, "files": [{"status": "modified", "filename": "docs/guide.md"}]}
    assert _check_tip(tmp_path, commit, runs=runs) == 1
    assert "workflow-runs payload" in capsys.readouterr().err
