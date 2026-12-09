import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "tools/research/verify_blackbox_release.py"
spec = importlib.util.spec_from_file_location("verify_blackbox_release", SCRIPT)
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


def digest(data):
    return hashlib.sha256(data).hexdigest()


class OfflineReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.assets = self.root / "icarus_engine"
        self.assets.mkdir()
        script_path = "code/phase22_dashboard.py"
        script = b"print('synthetic export')\n"
        self.source = self.root / script_path
        self.source.parent.mkdir()
        self.source.write_bytes(script)
        self.package = self.assets / "oracle-phase22-summary.json"
        self.package.write_bytes(b"synthetic export\n")
        patcher = patch.multiple(release, SOURCE_SHA256={script_path: digest(script)},
                                 ORACLE_SHA256=digest(self.package.read_bytes()))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.parent = self.make_receipt("blackbox-release.json", "BASE_SHA256", {"case_count": 4})
        self.make_receipt("blackbox-horizon-release.json", "HORIZON_SHA256",
                          {"source_transfer": {"parent_receipt_id": self.parent}})
        replay_pins = {}
        for module, function, artifact in (
            ("blackbox", "demo_receipt", "blackbox-release.json"),
            ("blackbox_horizon", "horizon_demo", "blackbox-horizon-release.json"),
        ):
            content = json.loads((self.assets / artifact).read_bytes())
            source = f"def {function}():\n    return {content!r}\n".encode()
            (self.assets / f"{module}.py").write_bytes(source)
            replay_pins[f"icarus_engine/{module}.py"] = digest(source)
        patcher = patch.object(release, "REPLAY_SHA256", replay_pins)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.make_receipt("blackbox-rios-audit.json", "RIOS_SHA256",
                          {"parent_receipt_id": self.parent, "result": {"verdict": "REJECTED"}},
                          "audit_id")

    def make_receipt(self, filename, pin, payload, id_key="receipt_id"):
        identity = digest(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode())
        data = json.dumps({**payload, id_key: identity}).encode()
        (self.assets / filename).write_bytes(data)
        patcher = patch.object(release, pin, digest(data))
        patcher.start()
        self.addCleanup(patcher.stop)
        return identity

    def test_report_is_repeatable_and_separates_archived_evidence(self):
        report = release.verify(self.root, self.root)
        self.assertEqual(report, release.verify(self.root, self.root))
        self.assertTrue(report["passed"])
        self.assertTrue(report["checks"]["oracle"]["exact_bytes"])
        self.assertEqual(report["checks"]["horizon"]["parent_receipt_id"], self.parent)
        self.assertEqual(report["checks"]["rios"]["mode"], "archive_read")
        self.assertEqual(report["checks"]["rios"]["historical_verdict"], "REJECTED")

    def test_crlf_equivalence_is_reported_separately(self):
        self.package.write_bytes(b"synthetic export\r\n")
        row = release.compare_oracle(self.root, self.assets)
        self.assertEqual(row["status"], "verified")
        self.assertFalse(row["exact_bytes"])
        self.assertNotEqual(row["generated_sha256"], row["package_raw_sha256"])

    def test_changed_package_fails_without_hiding_independent_receipts(self):
        self.package.write_bytes(b"other export\n")
        report = release.verify(self.root, self.root)
        self.assertFalse(report["passed"])
        self.assertEqual(report["checks"]["oracle"]["status"], "mismatch")
        self.assertEqual(report["checks"]["horizon"]["status"], "verified")

    def test_missing_source_and_modified_source_are_not_executed(self):
        self.source.unlink()
        with patch.object(release.subprocess, "run") as run:
            self.assertEqual(release.observe(release.compare_oracle, self.root, self.assets)["status"], "missing")
            self.source.write_bytes(b"print('different code')\n")
            self.assertEqual(release.observe(release.compare_oracle, self.root, self.assets)["status"], "failed")
            run.assert_not_called()

    def test_pinned_child_with_unrelated_parent_is_rejected(self):
        self.make_receipt("blackbox-horizon-release.json", "HORIZON_SHA256",
                          {"source_transfer": {"parent_receipt_id": "0" * 64}})
        report = release.verify(self.root, self.root)
        self.assertEqual(report["checks"]["horizon"]["status"], "failed")
        self.assertTrue(report["checks"]["oracle"]["exact_bytes"])

    def test_modified_parent_marks_both_dependent_checks(self):
        p = self.assets / "blackbox-release.json"
        p.write_bytes(p.read_bytes().replace(b"4,", b"4.0,"))
        checks = release.verify(self.root, self.root)["checks"]
        self.assertEqual(checks["horizon"]["status"], "failed")
        self.assertEqual(checks["rios"]["status"], "failed")
        self.assertEqual(checks["oracle"]["status"], "verified")

    def test_same_parent_but_different_replayed_receipt_fails(self):
        self.make_receipt("blackbox-horizon-release.json", "HORIZON_SHA256",
                          {"source_transfer": {"parent_receipt_id": self.parent}, "extra": 4})
        checks = release.verify(self.root, self.root)["checks"]
        self.assertEqual(checks["horizon"]["status"], "failed")
        self.assertEqual(checks["rios"]["mode"], "archive_read")

    def test_cli_missing_inputs_returns_json_and_nonzero(self):
        empty = self.root / "absent"
        run = subprocess.run([sys.executable, str(SCRIPT), "--oracle", str(empty),
                              "--icarus", str(empty)], stdout=subprocess.PIPE, check=False)
        self.assertEqual(run.returncode, 1)
        checks = json.loads(run.stdout)["checks"]
        self.assertEqual({item["status"] for item in checks.values()}, {"missing"})
