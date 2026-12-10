"""Portable scratch queue tests using isolated roots and disk fixtures."""
from multiprocessing import get_context
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from icarus_engine.umbra_lab.scratch_admission import (
    STAGE_PREFIX,
    release,
    reservations,
    reserve,
)


def _contend(root, starting, outcomes):
    with patch.object(shutil, "disk_usage", return_value=SimpleNamespace(free=100)):
        starting.wait(timeout=15)
        outcomes.put(reserve(root, 70)["status"])


class ScratchAdmissionTests(unittest.TestCase):
    def test_two_processes_reserve_neither_more_than_available_nor_extra_stage(self):
        with TemporaryDirectory() as root:
            context = get_context("spawn")
            starting = context.Barrier(3)
            outcomes = context.Queue()
            workers = [context.Process(target=_contend, args=(root, starting, outcomes))
                       for _ in range(2)]
            try:
                for worker in workers:
                    worker.start()
                starting.wait(timeout=15)
                self.assertCountEqual(
                    [outcomes.get(timeout=15), outcomes.get(timeout=15)],
                    ["reserved", "deferred"],
                )
                for worker in workers:
                    worker.join(timeout=15)
                    self.assertEqual(worker.exitcode, 0)
            finally:
                for worker in workers:
                    if worker.is_alive():
                        worker.terminate()
                        worker.join(timeout=5)
                outcomes.close()
                outcomes.join_thread()
            rows = reservations(root)
            self.assertEqual([row["reserved_bytes"] for row in rows], [70])
            self.assertEqual(
                [path.name for path in Path(root).glob(STAGE_PREFIX + "*")],
                [STAGE_PREFIX + rows[0]["id"]],
            )

    def test_holds_accounting_until_staged_payload_is_empty(self):
        with TemporaryDirectory() as root, patch.object(
            shutil, "disk_usage", return_value=SimpleNamespace(free=100)
        ):
            entry = reserve(root, 60, keep_free_bytes=20)
            payload = Path(entry["directory"]) / "fixture.json"
            payload.write_text("{}", encoding="utf-8")
            with self.assertRaises(OSError):
                release(root, entry["id"])
            self.assertTrue(payload.exists())
            self.assertEqual(reserve(root, 21, keep_free_bytes=20)["status"], "deferred")
            payload.unlink()
            self.assertTrue(release(root, entry["id"]))
            self.assertFalse(release(root, entry["id"]))
            self.assertEqual(reserve(root, 80, keep_free_bytes=20)["status"], "reserved")

    def test_stage_creation_error_rolls_back_accounting(self):
        with TemporaryDirectory() as root, patch.object(Path, "mkdir", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                reserve(root, 1)
            self.assertEqual(reservations(root), [])

    def test_releases_tracked_missing_stage_and_validates_arguments(self):
        with TemporaryDirectory() as root:
            with self.assertRaises(ValueError):
                reserve(root, True)
            with self.assertRaises(ValueError):
                reserve(root, 1, keep_free_bytes=-1)
            with self.assertRaises(ValueError):
                release(root, "../outside")
            entry = reserve(root, 1)
            Path(entry["directory"]).rmdir()
            self.assertTrue(release(root, entry["id"]))
            self.assertEqual(reservations(root), [])

    def test_uses_current_free_space_for_each_admission(self):
        with TemporaryDirectory() as root, patch.object(shutil, "disk_usage", side_effect=[
            SimpleNamespace(free=100), SimpleNamespace(free=90),
        ]) as disk_usage:
            self.assertEqual(reserve(root, 50)["status"], "reserved")
            result = reserve(root, 50)
            self.assertEqual(result["status"], "deferred")
            self.assertEqual(result["available_bytes"], 40)
            self.assertEqual(disk_usage.call_count, 2)


if __name__ == "__main__":
    unittest.main()
