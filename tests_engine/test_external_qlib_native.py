"""Dependency-free refusal and experiment-boundary tests, not native Qlib proof."""
from __future__ import annotations

from contextlib import redirect_stderr
import io
import json
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from icarus_engine import external_qlib_native as native


class NativeQlibBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.qlib = self.root / "qlib-source"
        self.qlib.mkdir()

    def test_fixed_plan_is_chronological_and_explicitly_not_a_forecast(self):
        rows = native.synthetic_rows()
        plan = native.experiment_plan(rows)
        self.assertEqual(len(rows), 24)
        self.assertEqual(plan["train_timestamps"][0], "2026-01-05T14:30:00Z")
        self.assertEqual(plan["train_timestamps"][-1], "2026-01-05T15:45:00Z")
        self.assertEqual(plan["test_timestamps"][0], "2026-01-05T15:50:00Z")
        self.assertEqual(plan["test_timestamps"][-1], "2026-01-05T16:25:00Z")
        self.assertEqual(len(plan["train_timestamps"]), 16)
        self.assertEqual(len(plan["test_timestamps"]), 8)
        self.assertFalse(set(plan["train_timestamps"]) & set(plan["test_timestamps"]))
        self.assertEqual(plan["claim_scope"], "synthetic_api_interoperability")
        self.assertEqual(plan["label"], "same_bar_high_minus_low")
        self.assertFalse(plan["forecasting_validated"])
        self.assertFalse(plan["test_used_for_fit"])
        self.assertFalse(plan["model_parameters"]["include_valid"])
        for row in rows:
            self.assertEqual(row["high"] - row["low"], row["close"] - row["open"] + 2)

    def test_existing_output_is_preserved(self):
        output = self.root / "evidence"
        output.mkdir()
        sentinel = output / "keep.txt"
        sentinel.write_text("existing evidence", encoding="utf-8")
        with self.assertRaisesRegex(native.NativeExecutionRejected, "OUTPUT_ALREADY_EXISTS"):
            native.run_native(output, self.qlib)
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "existing evidence")

    def test_output_cannot_be_created_inside_upstream_checkout(self):
        with self.assertRaisesRegex(native.NativeExecutionRejected, "OUTPUT_INSIDE_SOURCE_CHECKOUT"):
            native._output_path(self.qlib / "output", self.root / "producer", self.qlib)

    def test_output_cannot_be_created_through_symlink_parent(self):
        linked = self.root / "linked"
        try:
            linked.symlink_to(self.qlib, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("platform cannot create directory symlinks")
        with self.assertRaisesRegex(native.NativeExecutionRejected, "OUTPUT_PARENT_SYMLINK"):
            native._output_path(linked / "output", self.root / "producer", self.qlib)

    def test_caller_revision_must_equal_observed_git_revision(self):
        values = [str(self.qlib).encode(), b"a" * 40]
        with patch.object(native, "_git", side_effect=values):
            with self.assertRaisesRegex(native.NativeExecutionRejected, "SOURCE_REVISION_MISMATCH"):
                native._check_checkout(self.qlib, "b" * 40)

    def test_tracked_dirty_source_cannot_receive_revision_receipt(self):
        values = [str(self.qlib).encode(), b"a" * 40, b" M tracked.py\n"]
        with patch.object(native, "_git", side_effect=values):
            with self.assertRaisesRegex(native.NativeExecutionRejected, "TRACKED_SOURCE_DIRTY"):
                native._check_checkout(self.qlib, "a" * 40)

    def test_loaded_file_must_match_committed_blob(self):
        (self.qlib / "runner.py").write_bytes(b"uncommitted code\n")
        with patch.object(native, "SOURCE_PATHS", ("runner.py",)), \
                patch.object(native, "_git", return_value=b"committed code\n"):
            with self.assertRaisesRegex(native.NativeExecutionRejected, "PRODUCER_SOURCE_NOT_REVISION_BOUND"):
                native._source_identity(self.qlib, "a" * 40)

    def test_missing_native_distribution_is_failure(self):
        with patch.object(native.metadata, "version", side_effect=native.metadata.PackageNotFoundError("pyqlib")):
            with self.assertRaisesRegex(native.NativeExecutionRejected, "NATIVE_QLIB_NOT_INSTALLED"):
                native._check_qlib_install(self.qlib)

    def test_different_native_version_is_failure(self):
        with patch.object(native.metadata, "version", return_value="0.9.6"):
            with self.assertRaisesRegex(native.NativeExecutionRejected, "NATIVE_QLIB_VERSION_MISMATCH"):
                native._check_qlib_install(self.qlib)

    def test_same_version_from_other_checkout_is_rejected(self):
        with patch.object(native.metadata, "version", return_value="0.9.7"), \
                patch.object(native.util, "find_spec", return_value=SimpleNamespace(origin=str(self.root / "different" / "__init__.py"))):
            with self.assertRaisesRegex(native.NativeExecutionRejected, "NATIVE_QLIB_IMPORT_SOURCE_MISMATCH"):
                native._check_qlib_install(self.qlib)

    def test_dump_failure_is_not_swallowed(self):
        error = subprocess.CalledProcessError(1, ["synthetic dump"], stderr="x" * 7000 + "fixture conversion failed")
        library_output = io.StringIO()
        with patch.object(native.subprocess, "run", side_effect=error), redirect_stderr(library_output):
            with self.assertRaisesRegex(native.NativeExecutionRejected, "NATIVE_QLIB_DUMP_FAILED") as rejected:
                native._run_dump(self.qlib, self.root, self.root)
        self.assertEqual(library_output.getvalue(), "")
        self.assertEqual(len(rejected.exception.diagnostic), 6000)
        self.assertTrue(rejected.exception.diagnostic.endswith("fixture conversion failed"))

    def test_dump_timeout_is_failure(self):
        with patch.object(native.subprocess, "run", side_effect=subprocess.TimeoutExpired("dump", 120)):
            with self.assertRaisesRegex(native.NativeExecutionRejected, "NATIVE_QLIB_DUMP_TIMEOUT"):
                native._run_dump(self.qlib, self.root, self.root)

    def test_partial_staging_does_not_publish_success_or_leave_output(self):
        output = self.root / "evidence"
        with patch.object(native, "_check_checkout", return_value="a" * 40), \
                patch.object(native, "_source_identity", return_value=[]), \
                patch.object(native, "_check_qlib_install", return_value={"qlib_dump_sha256": "b" * 64}), \
                patch.object(native, "_run_dump", side_effect=native.NativeExecutionRejected("NATIVE_QLIB_DUMP_FAILED")):
            with self.assertRaisesRegex(native.NativeExecutionRejected, "NATIVE_QLIB_DUMP_FAILED"):
                native.run_native(output, self.qlib)
        self.assertFalse(output.exists())
        self.assertEqual(list(self.root.iterdir()), [self.qlib])

    def test_cli_dependency_or_execution_failure_returns_nonzero(self):
        diagnostics = io.StringIO()
        with patch.object(native, "run_native", side_effect=ImportError("native dependency missing")), redirect_stderr(diagnostics):
            code = native.main(["--output", str(self.root / "evidence"), "--qlib-source", str(self.qlib)])
        self.assertEqual(code, 2)
        failure = json.loads(diagnostics.getvalue())
        self.assertEqual(failure["status"], "FAIL")
        self.assertFalse(failure["execution_authorized"])
        self.assertFalse((self.root / "evidence").exists())

    def test_cli_owns_bounded_native_failure_diagnostics(self):
        diagnostics = io.StringIO()
        failure = native.NativeExecutionRejected("NATIVE_QLIB_DUMP_FAILED", diagnostic="upstream explanation")
        with patch.object(native, "run_native", side_effect=failure), redirect_stderr(diagnostics):
            code = native.main(["--output", str(self.root / "evidence"), "--qlib-source", str(self.qlib)])
        self.assertEqual(code, 2)
        lines = diagnostics.getvalue().splitlines()
        self.assertEqual(lines[0], "upstream explanation")
        self.assertEqual(json.loads(lines[1])["reason"], "NATIVE_QLIB_DUMP_FAILED")

    def test_nonfinite_or_incorrect_native_values_fail(self):
        for bad in (float("nan"), float("inf"), -float("inf"), 2.1):
            with self.subTest(value=bad):
                with self.assertRaisesRegex(native.NativeExecutionRejected, "BAD_NATIVE_VALUE"):
                    native._numeric_equal(bad, 2.0, "BAD_NATIVE_VALUE")

    def test_manifest_refuses_linked_artifact(self):
        (self.root / "fixture.txt").write_text("synthetic", encoding="utf-8")
        try:
            (self.root / "linked.txt").symlink_to(self.root / "fixture.txt")
        except (OSError, NotImplementedError):
            self.skipTest("platform cannot create file symlinks")
        with self.assertRaisesRegex(native.NativeExecutionRejected, "OUTPUT_CONTAINS_SYMLINK"):
            native._artifact_manifest(self.root)


if __name__ == "__main__":
    unittest.main()
