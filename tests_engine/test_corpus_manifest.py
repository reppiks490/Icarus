from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from icarus_engine.corpus_manifest import (
    CorpusManifestError,
    append_snapshot,
    build_snapshot,
    verify_manifest,
)

UTC = timezone.utc
WHEN = datetime(2026, 12, 1, 3, 0, tzinfo=UTC)


def _corpus(tmp_path):
    root = tmp_path / "corpus"
    (root / "nested").mkdir(parents=True)
    (root / "a.csv").write_text("ts,close\n1,100\n")
    (root / "nested" / "b.csv").write_text("ts,close\n2,101\n")
    (root / "notes.txt").write_text("not part of the CSV corpus")
    return root


def test_snapshot_hashes_only_the_declared_files_without_raw_rows(tmp_path):
    root = _corpus(tmp_path)
    snapshot = build_snapshot(root, built_at=WHEN)
    assert snapshot["file_count"] == 2
    assert [entry["path"] for entry in snapshot["files"]] == ["a.csv", "nested/b.csv"]
    assert all(len(entry["sha256"]) == 64 for entry in snapshot["files"])
    assert snapshot["total_bytes"] == (root / "a.csv").stat().st_size + (root / "nested" / "b.csv").stat().st_size
    text = json.dumps(snapshot)
    assert "ts,close" not in text and "100" not in [entry["path"] for entry in snapshot["files"]]
    assert snapshot["prev_snapshot_sha256"] is None
    assert len(snapshot["snapshot_sha256"]) == 64
    assert snapshot["root_name"] == "corpus"
    assert "root" not in snapshot          # absolute local paths are not embedded


def test_append_chains_snapshots_and_verify_accepts_them(tmp_path):
    root = _corpus(tmp_path)
    out = tmp_path / "manifest.jsonl"
    first = append_snapshot(root, out, built_at=WHEN)
    (root / "c.csv").write_text("ts,close\n3,102\n")
    second = append_snapshot(root, out, built_at=WHEN)
    assert first["prev_snapshot_sha256"] is None
    assert second["prev_snapshot_sha256"] == first["snapshot_sha256"]
    assert second["file_count"] == 3

    report = verify_manifest(out, root=root)
    assert report["ok"] is True
    assert report["snapshots"] == 2
    assert report["files"] == {"checked": 3, "missing": [], "changed": []}
    assert report["terminal_snapshot_sha256"] == second["snapshot_sha256"]


def test_verify_detects_changed_and_missing_files(tmp_path):
    root = _corpus(tmp_path)
    out = tmp_path / "manifest.jsonl"
    append_snapshot(root, out, built_at=WHEN)
    (root / "a.csv").write_text("ts,close\n1,999\n")
    (root / "nested" / "b.csv").unlink()
    report = verify_manifest(out, root=root)
    assert report["ok"] is False
    assert report["files"]["changed"] == ["a.csv"]
    assert report["files"]["missing"] == ["nested/b.csv"]


def test_verify_detects_a_rewritten_snapshot(tmp_path):
    root = _corpus(tmp_path)
    out = tmp_path / "manifest.jsonl"
    append_snapshot(root, out, built_at=WHEN)
    line = json.loads(out.read_text().splitlines()[0])
    line["files"][0]["sha256"] = "0" * 64
    out.write_text(json.dumps(line) + "\n")
    report = verify_manifest(out)
    assert report["ok"] is False
    assert any("snapshot hash mismatch" in problem for problem in report["problems"])


def test_append_refuses_an_existing_chain_that_does_not_verify(tmp_path):
    root = _corpus(tmp_path)
    out = tmp_path / "manifest.jsonl"
    append_snapshot(root, out, built_at=WHEN)
    line = json.loads(out.read_text().splitlines()[0])
    line["files"][0]["sha256"] = "0" * 64
    out.write_text(json.dumps(line) + "\n")
    with pytest.raises(CorpusManifestError):
        append_snapshot(root, out, built_at=WHEN)


def test_tail_truncation_leaves_a_valid_prefix_until_anchored(tmp_path):
    root = _corpus(tmp_path)
    out = tmp_path / "manifest.jsonl"
    first = append_snapshot(root, out, built_at=WHEN)
    append_snapshot(root, out, built_at=WHEN)
    out.write_text(out.read_text().splitlines()[0] + "\n")   # drop the last snapshot
    report = verify_manifest(out, root=root)
    assert report["ok"] is True and report["snapshots"] == 1
    assert report["terminal_snapshot_sha256"] == first["snapshot_sha256"]


def test_unterminated_tail_blocks_append_and_verify(tmp_path):
    root = _corpus(tmp_path)
    out = tmp_path / "manifest.jsonl"
    append_snapshot(root, out, built_at=WHEN)
    with open(out, "a", encoding="utf-8") as fh:
        fh.write('{"partial"')
    with pytest.raises(CorpusManifestError):
        append_snapshot(root, out, built_at=WHEN)
    with pytest.raises(CorpusManifestError):
        verify_manifest(out)


def test_lineage_metadata_is_recorded_and_must_name_real_files(tmp_path):
    root = _corpus(tmp_path)
    lineage = {
        "a.csv": {"source": "cme", "license": "internal", "transformation_revision": "r1"},
        "nested/b.csv": {"source": "databento", "license": "licensed"},
    }
    snapshot = build_snapshot(root, lineage=lineage, built_at=WHEN)
    assert snapshot["lineage"] == lineage
    with pytest.raises(CorpusManifestError):
        build_snapshot(root, lineage={"absent.csv": {"source": "x"}}, built_at=WHEN)
    with pytest.raises(CorpusManifestError):
        build_snapshot(root, lineage={"a.csv": "not-an-object"}, built_at=WHEN)


def test_symlinks_are_not_followed(tmp_path):
    root = _corpus(tmp_path)
    outside = tmp_path / "outside.csv"
    outside.write_text("ts,close\n9,9\n")
    (root / "link.csv").symlink_to(outside)
    snapshot = build_snapshot(root, built_at=WHEN)
    assert [entry["path"] for entry in snapshot["files"]] == ["a.csv", "nested/b.csv"]
    assert snapshot["symlinks_skipped"] == 1


def test_cli_appends_and_verifies(tmp_path, capsys):
    from icarus_engine.cli import main

    root = _corpus(tmp_path)
    out = tmp_path / "manifest.jsonl"
    assert main(["corpus-manifest", str(root), "--out", str(out)]) == 0
    assert main(["corpus-manifest", str(root), "--out", str(out), "--verify"]) == 0
    (root / "a.csv").write_text("ts,close\n1,0\n")
    assert main(["corpus-manifest", str(root), "--out", str(out), "--verify"]) == 1
    assert main(["corpus-manifest", str(tmp_path / "absent"), "--out", str(out)]) == 2


def test_empty_corpus_and_bad_arguments(tmp_path):
    root = tmp_path / "empty"
    root.mkdir()
    snapshot = build_snapshot(root, built_at=WHEN)
    assert snapshot["file_count"] == 0 and snapshot["files"] == []
    with pytest.raises(CorpusManifestError):
        build_snapshot(tmp_path / "absent")
    with pytest.raises(CorpusManifestError):
        build_snapshot(root, patterns=())
    with pytest.raises(CorpusManifestError):
        build_snapshot(root, patterns=("../outside.csv",))
    with pytest.raises(CorpusManifestError):
        build_snapshot(root, source_repo="not-a-repo")
