"""Mechanics-only fixtures: these do not represent market data or integrations."""

import hashlib
import io
import json
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from external_execution_archive_audit import (  # noqa: E402
    AuditError,
    _safe_archive_path,
    _safe_link,
    audit_archive,
    attach_repository_lists,
    load_manifest,
    main,
)


def _fixture(tmp_path, *, files=None, links=None, manifest_sha=None):
    files = files if files is not None else {"source-repos/vendor__engine/engine.py": b"print('not executed')"}
    links = links or {}
    tar_path = tmp_path / "sources.tar"
    with tarfile.open(tar_path, "w") as archive:
        for name, data in files.items():
            entry = tarfile.TarInfo(name)
            entry.size = len(data)
            archive.addfile(entry, io.BytesIO(data))
        for name, target in links.items():
            entry = tarfile.TarInfo(name)
            entry.type = tarfile.SYMTYPE
            entry.linkname = target
            archive.addfile(entry)
    zst_path = tmp_path / "sources.tar.zst"
    with zst_path.open("wb") as out:
        subprocess.run(["zstd", "-q", "-c", str(tar_path)], stdout=out, check=True)
    digest = hashlib.sha256(zst_path.read_bytes()).hexdigest()
    manifest = {
        "archive": {"filename": "sources.tar.zst", "bytes": zst_path.stat().st_size,
                    "sha256": manifest_sha or digest, "entries": 1},
        "repositories": [{"repository": "vendor/engine", "directory": "source-repos/vendor__engine",
                          "commit": "a" * 40, "license_files_at_root": ["LICENSE"],
                          "snapshot_included": True}],
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return manifest_path, zst_path


class ExecutionArchiveAuditTests(unittest.TestCase):
    def setUp(self):
        self._temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self._temporary.cleanup)
        self.tmp_path = Path(self._temporary.name)

    def _fixture(self, **kwargs):
        return _fixture(self.tmp_path, **kwargs)

    def test_realistic_snapshot_is_not_a_used_integration(self):
        manifest, archive = self._fixture()
        result = audit_archive(manifest, archive)
        self.assertEqual(result["acceptance_counts"]["source_snapshots_verified"], 1)
        self.assertEqual(result["acceptance_counts"]["actually_invoked_by_icarus_verified"], 0)
        self.assertEqual(result["acceptance_counts"]["exact_head_integrations_verified"], 0)
        self.assertEqual(result["repositories"][0]["installed"], "unverified")

    def test_sha_mismatch_blocks(self):
        manifest, archive = self._fixture(manifest_sha="0" * 64)
        with self.assertRaisesRegex(AuditError, "SHA-256"):
            audit_archive(manifest, archive)

    def test_traversal_and_absolute_paths_block(self):
        for name in ("source-repos/vendor__engine/../../escape.py", "/tmp/escape.py", "C:\\escape.py"):
            manifest, archive = self._fixture(files={name: b"no"})
            with self.assertRaisesRegex(AuditError, "validation failed"):
                audit_archive(manifest, archive)

    def test_internal_symlink_allowed_and_escape_blocked(self):
        manifest, archive = self._fixture(links={"source-repos/vendor__engine/README.md": "engine.py"})
        self.assertEqual(audit_archive(manifest, archive)["archive"]["confined_symlinks"], 1)
        manifest, archive = self._fixture(links={"source-repos/vendor__engine/README.md": "../../outside"})
        with self.assertRaisesRegex(AuditError, "Repository-escaping"):
            audit_archive(manifest, archive)

    def test_unmanifested_directory_blocks(self):
        manifest, archive = self._fixture(files={"source-repos/other__repo/engine.py": b"no"})
        with self.assertRaisesRegex(AuditError, "Unmanifested"):
            audit_archive(manifest, archive)

    def test_unsafe_manifest_directory_blocks(self):
        manifest, _ = self._fixture()
        payload = json.loads(manifest.read_text())
        payload["repositories"][0]["directory"] = "source-repos/../outside"
        manifest.write_text(json.dumps(payload))
        with self.assertRaisesRegex(AuditError, "non-canonical"):
            load_manifest(manifest)

    def test_output_cannot_overwrite_archive_or_manifest(self):
        manifest, archive = self._fixture()
        self.assertEqual(
            main(["--manifest", str(manifest), "--archive", str(archive), "--output", str(manifest)]),
            2,
        )
        self.assertEqual(load_manifest(manifest)[0]["archive"]["entries"], 1)

    def test_missing_archive_blocks(self):
        manifest, archive = self._fixture()
        archive.unlink()
        self.assertEqual(main(["--manifest", str(manifest), "--archive", str(archive)]), 2)

    def test_symlink_normalization(self):
        member = tarfile.TarInfo("source-repos/vendor__engine/lib/LICENSE")
        member.type = tarfile.SYMTYPE
        member.linkname = "../LICENSE"
        self.assertTrue(_safe_link(member, "source-repos/vendor__engine"))
        member.linkname = "../../../LICENSE"
        self.assertFalse(_safe_link(member, "source-repos/vendor__engine"))
        self.assertFalse(_safe_archive_path("source-repos/vendor__engine/../evil"))

    def test_repository_list_crosswalk_is_not_installation_or_usage(self):
        manifest, archive = self._fixture()
        names = self.tmp_path / "all-repos.txt"
        names.write_text("vendor/engine\nother/tool\nother/tool\n")
        result = attach_repository_lists(audit_archive(manifest, archive), [names])
        crosswalk = result["named_repository_crosswalk"]
        self.assertEqual(crosswalk["distinct_named"], 2)
        self.assertEqual(crosswalk["named_with_verified_snapshot"], 1)
        self.assertEqual(crosswalk["named_without_verified_snapshot"], ["other/tool"])
        self.assertEqual(result["acceptance_counts"]["actually_invoked_by_icarus_verified"], 0)

    def test_invalid_repository_list_blocks(self):
        manifest, archive = self._fixture()
        names = self.tmp_path / "all-repos.txt"
        names.write_text("vendor/engine\n../../escape\n")
        with self.assertRaisesRegex(AuditError, "Invalid repository identity"):
            attach_repository_lists(audit_archive(manifest, archive), [names])


if __name__ == "__main__":
    unittest.main()
