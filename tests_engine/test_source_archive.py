"""Source release checks using real commits, two repositories and offline exports."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest

from tools.source_archive import build, verify


def git(repo, *args, env=None):
    return subprocess.check_output(["git", "-C", str(repo), *args], env=env).decode().strip()


class SourceArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / "input repo"
        self.repo.mkdir()
        git(self.repo, "init", "--quiet")
        (self.repo / "entry").write_text("original $Format:%cr$\n", encoding="ascii")
        (self.repo / "excluded").write_text("internal\n", encoding="ascii")
        (self.repo / ".gitattributes").write_text("excluded export-ignore\nentry export-subst\n", encoding="ascii")
        git(self.repo, "add", ".")
        git(self.repo, "update-index", "--chmod=+x", "entry")
        env = dict(os.environ, GIT_AUTHOR_DATE="@1700000000 +0000", GIT_COMMITTER_DATE="@1700000000 +0000")
        git(self.repo, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
            "-c", "commit.gpgSign=false", "commit", "--quiet", "-m", "fixture", env=env)
        self.sha = git(self.repo, "rev-parse", "HEAD")

    def test_fresh_clones_and_dirty_trees_produce_identical_releases(self):
        second = self.root / "independent"
        git(self.root, "clone", "--no-local", "--quiet", str(self.repo), str(second))
        (self.repo / "entry").write_text("dirty\n", encoding="ascii")
        (self.repo / "private").write_text("untracked\n", encoding="ascii")
        (self.repo / ".git/info/attributes").write_text("entry export-ignore\n", encoding="ascii")
        git(self.repo, "config", "tar.umask", "0077")
        paths = self.root / "one", self.root / "two"
        first = build(self.repo, self.sha, paths[0])
        self.assertEqual(first, build(second, self.sha, paths[1]))
        for name in ("source.tar", "receipt.json"):
            self.assertEqual((paths[0] / name).read_bytes(), (paths[1] / name).read_bytes())
        self.assertEqual(verify(second, self.sha, paths[0]), first)
        with tarfile.open(paths[0] / "source.tar") as archive:
            self.assertEqual(set(archive.getnames()), {"source", "source/.gitattributes", "source/entry"})
            entry = archive.getmember("source/entry")
            self.assertEqual(entry.mtime, 1700000000)
            self.assertEqual(entry.mode & 0o777, 0o755)
            with archive.extractfile(entry) as stream:
                self.assertEqual(stream.read().splitlines(), [b"original $Format:%cr$"])

    def test_modified_archive_and_matching_forged_receipt_are_rejected(self):
        dest = self.root / "release"
        record = build(self.repo, self.sha, dest)
        data = (dest / "source.tar").read_bytes() + b"changed"
        (dest / "source.tar").write_bytes(data)
        record.update(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
        (dest / "receipt.json").write_text(json.dumps(record), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "differs"):
            verify(self.repo, self.sha, dest)

    def test_requires_full_commit_and_leaves_output_untouched_on_error(self):
        dest = self.root / "release"
        tree = git(self.repo, "rev-parse", "HEAD^{tree}")
        for invalid in ("HEAD", self.sha[:10], tree):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                build(self.repo, invalid, dest)
            self.assertFalse(dest.exists())
        build(self.repo, self.sha, dest)
        original = (dest / "source.tar").read_bytes()
        with self.assertRaisesRegex(ValueError, "new destination"):
            build(self.repo, self.sha, dest)
        self.assertEqual((dest / "source.tar").read_bytes(), original)
