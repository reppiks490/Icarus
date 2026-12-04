"""Path-boundary probes for CSV discovery and paper-workspace resolution.

The CSV helper advertises files under an authorized root; a symlink planted in
that root (zip extraction and synced folders can create one) must not launder an
outside file as an owner corpus entry. Paper-workspace ids are a fixed set, so
the probes here pin that traversal, absolute paths, NUL bytes, case variants and
unknown ids cannot select a file outside ``command_centers``.
"""
from __future__ import annotations

import errno
import os
import unicodedata
from pathlib import Path

import pytest

from icarus_engine import csv_access
from icarus_engine.paper_workspaces import PaperWorkspaceManager


@pytest.fixture
def corpus(tmp_path, monkeypatch):
    root = tmp_path / "authorized"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    monkeypatch.delenv("ICARUS_CSV_ROOT", raising=False)
    # Keep the scan to this fixture; the real plant/repo roots are host state.
    monkeypatch.setattr(csv_access, "plant_root", lambda: str(tmp_path / "plant"))
    monkeypatch.setattr(csv_access, "repo_root", lambda: str(tmp_path / "repo"))
    return root, outside


def _names(root: Path) -> set[str]:
    return {row["name"] for row in csv_access.list_csvs("all", explicit=str(root))}


def _symlink_or_skip(source: Path, target: Path) -> None:
    try:
        os.symlink(source, target)
    except OSError as exc:
        if (getattr(exc, "winerror", None) == 1314
                or exc.errno in {errno.EACCES, errno.EPERM}):
            pytest.skip(
                "this host cannot create symlinks without Developer Mode or "
                "SeCreateSymbolicLinkPrivilege"
            )
        raise


def test_symlinked_file_outside_root_is_not_listed_as_a_corpus_entry(corpus):
    root, outside = corpus
    (root / "ok.csv").write_text("time,close\n1,1\n", encoding="utf-8")
    (outside / "secret.csv").write_text("time,close\n2,2\n", encoding="utf-8")
    _symlink_or_skip(outside / "secret.csv", root / "linked.csv")
    assert _names(root) == {"ok.csv"}


def test_symlinked_directory_outside_root_is_not_walked(corpus):
    root, outside = corpus
    (outside / "secret.csv").write_text("time,close\n2,2\n", encoding="utf-8")
    _symlink_or_skip(outside, root / "linked-dir")
    assert "secret.csv" not in _names(root)


def test_symlink_inside_root_to_an_inside_file_is_still_listed(corpus):
    root, _outside = corpus
    (root / "ok.csv").write_text("time,close\n1,1\n", encoding="utf-8")
    _symlink_or_skip(root / "ok.csv", root / "alias.csv")
    assert _names(root) == {"alias.csv", "ok.csv"}


def test_authorized_root_may_itself_be_a_symlink(corpus, tmp_path):
    root, _outside = corpus
    real = root / "real"
    real.mkdir()
    (real / "ok.csv").write_text("time,close\n1,1\n", encoding="utf-8")
    link = tmp_path / "root-link"
    _symlink_or_skip(real, link)
    assert _names(link) == {"ok.csv"}


@pytest.mark.parametrize("probe", [
    "bad\x00root",
    "x" * 5000,
    "no-such-directory",
    "regular-file.txt",
    "",
])
def test_malformed_explicit_roots_are_ignored_instead_of_crashing(corpus, tmp_path, probe):
    root, _outside = corpus
    (tmp_path / "regular-file.txt").write_text("not a directory", encoding="utf-8")
    target = probe if probe != "regular-file.txt" else str(tmp_path / probe)
    assert csv_access.list_csvs("all", explicit=target) == []


def test_dot_components_are_normalized_before_scanning(corpus):
    root, _outside = corpus
    nested = root / "nested"
    nested.mkdir()
    (nested / "ok.csv").write_text("time,close\n1,1\n", encoding="utf-8")
    assert _names(root / "nested" / "..") == {"ok.csv"}


def test_unicode_spellings_are_distinct_files_not_a_boundary_crossing(corpus):
    root, _outside = corpus
    composed = "caf" + "\u00e9" + ".csv"
    decomposed = unicodedata.normalize("NFD", "caf" + "\u00e9") + ".csv"
    (root / "plain.csv").write_text("time,close\n1,1\n", encoding="utf-8")
    (root / composed).write_text("time,close\n1,1\n", encoding="utf-8")
    (root / decomposed).write_text("time,close\n1,1\n", encoding="utf-8")
    listed = _names(root)
    assert "plain.csv" in listed
    assert composed in listed and decomposed in listed


def _manager(tmp_path: Path) -> PaperWorkspaceManager:
    manager = PaperWorkspaceManager.__new__(PaperWorkspaceManager)
    manager.root = tmp_path / "command_centers"
    manager.root.mkdir()
    return manager


@pytest.mark.parametrize("profile_id", [
    "../escape",
    "cc1/../../escape",
    "/etc/passwd",
    "cc1\x00",
    "",
    ".",
    "..",
    "cc5",
    "CC1",
    "cc1 ",
])
def test_workspace_ids_cannot_select_a_path_outside_command_centers(tmp_path, profile_id):
    with pytest.raises(ValueError):
        _manager(tmp_path)._path(profile_id)


def test_workspace_paths_stay_under_the_manager_root(tmp_path):
    manager = _manager(tmp_path)
    for profile_id in ("cc1", "cc2", "cc3", "cc4"):
        assert manager._path(profile_id).parent == manager.root


def test_workspace_save_writes_only_inside_the_manager_root(tmp_path):
    manager = _manager(tmp_path)
    manager._save({"id": "cc1", "schema_version": 2})
    assert (manager.root / "cc1.json").is_file()
    assert not (tmp_path / "escape.json").exists()
