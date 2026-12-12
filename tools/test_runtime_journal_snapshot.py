"""Offline tests: only temporary, synthetic journal data."""
import hashlib
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

TOOL = Path(__file__).with_name("runtime_journal_snapshot.py")


class JournalSnapshotTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.source = self.root / "paper journal é.db"
        self.dest = self.root / "snapshot.db"

    def call(self, source=None, dest=None):
        return subprocess.run(
            [sys.executable, str(TOOL), str(source or self.source), str(dest or self.dest)],
            capture_output=True, encoding="utf-8", timeout=10,
        )

    def test_includes_committed_wal_rows_not_uncommitted_rows(self):
        with closing(sqlite3.connect(self.source)) as writer:
            writer.execute("PRAGMA journal_mode=WAL")
            writer.executescript("""
                CREATE TABLE trades(id INTEGER PRIMARY KEY);
                CREATE TABLE fills(id INTEGER PRIMARY KEY);
                CREATE TABLE equity(ts REAL, equity REAL);
                CREATE TABLE log(ts REAL, level TEXT, msg TEXT);
            """)
            writer.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            writer.execute("INSERT INTO log VALUES (1, 'INFO', 'old but retained')")
            writer.commit()
            writer.execute("INSERT INTO log VALUES (2, 'INFO', 'uncommitted')")
            raw = self.root / "main-only.db"
            shutil.copyfile(self.source, raw)
            with closing(sqlite3.connect(raw.as_uri() + "?immutable=1", uri=True)) as copied:
                self.assertEqual(copied.execute("SELECT msg FROM log").fetchall(), [])
            result = self.call()
            self.assertEqual(result.returncode, 0, result.stderr)
            receipt = json.loads(result.stdout)
            self.assertEqual(receipt, {"status": "verified", "sha256": hashlib.sha256(self.dest.read_bytes()).hexdigest(), "size_bytes": self.dest.stat().st_size})
            self.assertNotIn("old but retained", result.stdout)
            self.assertFalse(Path(str(self.dest) + "-wal").exists())
            self.assertFalse(Path(str(self.dest) + "-shm").exists())
            with closing(sqlite3.connect(self.dest.as_uri() + "?mode=ro", uri=True)) as recovered:
                self.assertEqual(recovered.execute("PRAGMA quick_check").fetchone(), ("ok",))
                self.assertEqual(recovered.execute("SELECT msg FROM log").fetchall(), [("old but retained",)])
            writer.rollback()
            self.assertEqual(writer.execute("SELECT msg FROM log").fetchall(), [("old but retained",)])

    def test_invalid_inputs_do_not_publish_or_create_source(self):
        missing = self.call()
        self.assertEqual(missing.returncode, 1)
        self.assertIn("snapshot refused", missing.stderr)
        self.assertFalse(self.source.exists())
        self.source.write_bytes(b"not a sqlite database")
        corrupt = self.call()
        self.assertEqual(corrupt.returncode, 1)
        self.assertIn("not a database", corrupt.stderr)
        self.assertFalse(self.dest.exists())
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), [self.source.name])

    def test_refuses_existing_destination_and_sqlite_sidecars(self):
        self.dest.write_bytes(b"existing")
        with closing(sqlite3.connect(self.source)) as source:
            source.execute("CREATE TABLE unrelated(id)")
        self.assertIn("already exists", self.call().stderr)
        self.assertEqual(self.dest.read_bytes(), b"existing")
        self.dest.unlink()
        wal = Path(str(self.dest) + "-wal")
        wal.write_bytes(b"existing sidecar")
        self.assertIn("already exists", self.call().stderr)
        self.assertEqual(wal.read_bytes(), b"existing sidecar")
        self.assertFalse(self.dest.exists())


    def test_rejects_unrelated_valid_sqlite_file(self):
        with closing(sqlite3.connect(self.source)) as connection:
            connection.execute("CREATE TABLE unrelated(id)")
        result = self.call()
        self.assertEqual(result.returncode, 1)
        self.assertIn("required tables are missing", result.stderr)
        self.assertFalse(self.dest.exists())

    def test_commit_after_first_read_is_outside_snapshot_boundary(self):
        import runtime_journal_snapshot as utility
        from icarus_engine.runtime import Journal

        journal = Journal(str(self.source))
        self.addCleanup(journal.close)
        journal.log("INFO", "before")
        check_schema = utility._check_schema
        calls = 0

        def insert_after_first_read(connection):
            nonlocal calls
            check_schema(connection)
            calls += 1
            if calls == 1:
                journal.log("INFO", "after")

        with patch.object(utility, "_check_schema", side_effect=insert_after_first_read):
            utility.snapshot(self.source, self.dest)
        self.assertEqual(calls, 2)
        with closing(sqlite3.connect(self.dest.as_uri() + "?mode=ro", uri=True)) as restored:
            self.assertEqual(restored.execute("SELECT msg FROM log ORDER BY ts").fetchall(), [("before",)])
        self.assertEqual(journal.con.execute("SELECT count(*) FROM log").fetchone(), (2,))

    def test_truncated_staging_image_is_not_published(self):
        import runtime_journal_snapshot as utility
        from icarus_engine.runtime import Journal

        journal = Journal(str(self.source))
        self.addCleanup(journal.close)
        journal.log("INFO", "kept in origin")
        verify = utility._verify

        def truncate_then_verify(stage):
            self.assertNotEqual(stage, self.source)
            self.assertGreater(stage.stat().st_size, 512)
            with stage.open("r+b") as image:
                image.truncate(512)
            return verify(stage)

        with patch.object(utility, "_verify", side_effect=truncate_then_verify) as check:
            with self.assertRaises((sqlite3.DatabaseError, ValueError)):
                utility.snapshot(self.source, self.dest)
        check.assert_called_once()
        self.assertFalse(self.dest.exists())
        self.assertEqual(list(self.root.glob(".icarus-journal-*")), [])
        self.assertEqual(journal.con.execute("SELECT msg FROM log").fetchall(),
                         [("kept in origin",)])

    def test_destination_created_at_publication_is_not_replaced(self):
        import runtime_journal_snapshot as utility
        from icarus_engine.runtime import Journal

        journal = Journal(str(self.source))
        self.addCleanup(journal.close)
        link = utility.os.link

        def competing_writer(stage, destination):
            with destination.open("xb") as file:
                file.write(b"competing writer")
            return link(stage, destination)

        with patch.object(utility.os, "link", side_effect=competing_writer) as publish:
            with self.assertRaises(FileExistsError):
                utility.snapshot(self.source, self.dest)
        publish.assert_called_once()
        self.assertEqual(self.dest.read_bytes(), b"competing writer")
        self.assertEqual(list(self.root.glob(".icarus-journal-*")), [])

    def test_native_journal_snapshot_preserves_old_log_without_startup_prune(self):
        from icarus_engine.runtime import Journal

        journal = Journal(str(self.source))
        self.addCleanup(journal.close)
        journal.con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        journal.con.execute("INSERT INTO log(ts,level,msg,run_id) VALUES (1,'INFO','native-old',42)")
        journal.con.commit()
        journal.log("INFO", "native-new")
        result = self.call()
        self.assertEqual(result.returncode, 0, result.stderr)
        with closing(sqlite3.connect(self.dest.as_uri() + "?mode=ro", uri=True)) as restored:
            self.assertEqual(restored.execute("SELECT msg FROM log ORDER BY ts").fetchall(),
                             [("native-old",), ("native-new",)])
        self.assertEqual(journal.con.execute("SELECT count(*) FROM log").fetchone(), (2,))


if __name__ == "__main__":
    unittest.main()
