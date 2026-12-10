"""Standard-library fake serving dashboard tests for the guarded PC adopter.

The fixtures are synthetic and no test contacts the owner's machine or broker.
"""
from __future__ import annotations

import importlib.util
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "adopt_horizon_ui.py"
spec = importlib.util.spec_from_file_location("icarus_horizon_adopter", SCRIPT)
adopter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adopter)
REVIEWED_TARGET_SHA256 = dict(adopter.TARGET_SHA256)

OLD = {"experience-ui.js": b"legacy-js-function", "experience-ui.css": b"legacy-css"}
NEW = {"experience-ui.js": b"reviewed-js-20261209", "experience-ui.css": b"reviewed-css-20261209"}


class FakeTargetHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/healthz":
            self.respond(b'{"ok":true,"warm":true}', "application/json")
        elif self.path[1:] in adopter.ASSETS:
            name = self.path[1:]
            data = (self.server.stale_bytes[name] if self.server.stale_bytes else
                    (self.server.target / name).read_bytes())
            if self.server.redirect:
                self.send_response(302)
                self.send_header("Location", "http://example.com/")
                self.end_headers()
            else:
                self.respond(data, "text/javascript")
        else:
            self.send_error(404)

    def respond(self, body: bytes, ctype: str):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class AdoptionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "home"
        self.home.mkdir()
        self.source = Path(self.tmp.name) / "source"
        self.package = Path(self.tmp.name) / "target" / "icarus_engine"
        (self.source / "icarus_engine").mkdir(parents=True)
        self.package.mkdir(parents=True)
        for name in adopter.ASSETS:
            (self.source / "icarus_engine" / name).write_bytes(NEW[name])
            (self.package / name).write_bytes(OLD[name])
        (self.package / "server.py").write_text('"/experience-ui.js" "/experience-ui.css" "/blackbox" "/chronofold-ui.js"')
        (self.package / "dashboard.html").write_text('IcarusExperience experience-ui.js experience-ui.css eqChart')
        (self.package / "chronofold-ui.js").write_text('/* fixture */')
        (self.package / "blackbox.html").write_text('<!-- fixture -->')
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeTargetHandler)
        self.server.target = self.package
        self.server.stale_bytes = None
        self.server.redirect = False
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.probe = adopter.LocalProbe(self.server.server_port)
        self.patch = patch.multiple(adopter,
            TARGET_SHA256={n: adopter.sha256(v) for n, v in NEW.items()},
            LEGACY_BLOBS={n: adopter.git_blob(v) for n, v in OLD.items()})
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.home_patch = patch.object(adopter.Path, "home", return_value=self.home)
        self.home_patch.start()
        self.addCleanup(self.home_patch.stop)

    def disk(self):
        return {n: (self.package / n).read_bytes() for n in adopter.ASSETS}

    def prepared_receipt(self):
        write_receipt = adopter.write_receipt

        def stop_after_preparation(path, receipt):
            write_receipt(path, receipt)
            raise InterruptedError("stop after persisting the prepared receipt")

        with patch.object(adopter, "write_receipt", side_effect=stop_after_preparation):
            with self.assertRaisesRegex(InterruptedError, "persisting the prepared receipt"):
                adopter.adopt(self.source, self.package, self.probe, True)
        receipts = list(adopter.owner_dir().glob("adoption-*/receipt.json"))
        self.assertEqual(len(receipts), 1)
        self.assertEqual(json.loads(receipts[0].read_bytes())["state"], "prepared")
        return receipts[0]

    def test_preflight_is_read_only(self):
        result = adopter.adopt(self.source, self.package, self.probe, False)
        self.assertEqual(result["state"], "ready")
        self.assertTrue(result["served_verified"])
        self.assertEqual(self.disk(), OLD)
        self.assertFalse((self.home / ".icarus-horizon-adoption").exists())

    def test_apply_and_restore_verified_by_actual_http(self):
        result = adopter.adopt(self.source, self.package, self.probe, True)
        self.assertEqual(result["state"], "applied")
        self.assertEqual(self.disk(), NEW)
        self.probe.verify(NEW)
        receipt = Path(result["receipt"])
        self.assertTrue(receipt.exists())
        self.assertEqual(adopter.adopt(self.source, self.package, self.probe, True)["state"], "already-installed")
        restored = adopter.restore(receipt, self.package, self.probe)
        self.assertEqual(restored["state"], "restored")
        self.assertEqual(self.disk(), OLD)
        self.probe.verify(OLD)

    def test_unknown_modified_target_blocks_before_write(self):
        (self.package / "experience-ui.js").write_bytes(b"concurrent developer changes")
        with self.assertRaisesRegex(adopter.Blocked, "unknown target"):
            adopter.adopt(self.source, self.package, self.probe, True)
        self.assertEqual(self.disk()["experience-ui.js"], b"concurrent developer changes")

    def test_served_bytes_mismatch_blocks_without_backup(self):
        self.server.stale_bytes = {**OLD, "experience-ui.js": b"another-running-checkout"}
        with self.assertRaisesRegex(adopter.Blocked, "wrong runtime"):
            adopter.adopt(self.source, self.package, self.probe, True)
        self.assertEqual(self.disk(), OLD)
        self.assertFalse((self.home / ".icarus-horizon-adoption").exists())

    def test_changed_source_refuses_install(self):
        (self.source / "icarus_engine" / "experience-ui.css").write_bytes(b"unauthorized variant")
        with self.assertRaisesRegex(adopter.Blocked, "does not match reviewed merge"):
            adopter.adopt(self.source, self.package, self.probe, True)
        self.assertEqual(self.disk(), OLD)

    def test_one_new_one_old_refuses_partial_install(self):
        (self.package / "experience-ui.js").write_bytes(NEW["experience-ui.js"])
        with self.assertRaisesRegex(adopter.Blocked, "mixed legacy/new"):
            adopter.adopt(self.source, self.package, self.probe, True)
        self.assertEqual(self.disk()["experience-ui.css"], OLD["experience-ui.css"])

    def test_http_redirect_never_followed(self):
        self.server.redirect = True
        with self.assertRaisesRegex(adopter.Blocked, "redirected"):
            adopter.adopt(self.source, self.package, self.probe, True)
        self.assertEqual(self.disk(), OLD)

    def test_unreachable_port_fails_closed(self):
        self.server.shutdown()
        self.server.server_close()
        with self.assertRaises(adopter.Blocked):
            adopter.adopt(self.source, self.package, self.probe, True)
        self.assertEqual(self.disk(), OLD)

    def test_post_apply_stale_served_data_rolls_back(self):
        class FailAfterOneProbe:
            def __init__(self, underlying):
                self.underlying = underlying
                self.calls = 0
            def verify(self, files):
                self.calls += 1
                if self.calls >= 3 and files == NEW:
                    raise adopter.Blocked("injected stale response")
                return self.underlying.verify(files)
        with self.assertRaisesRegex(adopter.Blocked, "rolled-back"):
            adopter.adopt(self.source, self.package, FailAfterOneProbe(self.probe), True)
        self.assertEqual(self.disk(), OLD)
        self.probe.verify(OLD)

    def test_restore_rejects_unreviewed_post_install_edits(self):
        result = adopter.adopt(self.source, self.package, self.probe, True)
        (self.package / "experience-ui.js").write_bytes(b"new work after deployment")
        with self.assertRaisesRegex(adopter.Blocked, "changed after deployment"):
            adopter.restore(Path(result["receipt"]), self.package, self.probe)
        self.assertEqual(self.disk()["experience-ui.js"], b"new work after deployment")

    def test_symlinked_asset_is_rejected(self):
        outside = Path(self.tmp.name) / "elsewhere.js"
        outside.write_bytes(OLD["experience-ui.js"])
        (self.package / "experience-ui.js").unlink()
        try:
            (self.package / "experience-ui.js").symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation not permitted on this runner")
        with self.assertRaisesRegex(adopter.Blocked, "non-symlinked"):
            adopter.adopt(self.source, self.package, self.probe, True)
        self.assertEqual(outside.read_bytes(), OLD["experience-ui.js"])

    def test_missing_research_route_refuses_install(self):
        (self.package / "server.py").write_text('"/experience-ui.js" "/experience-ui.css" "/blackbox"')
        with self.assertRaisesRegex(adopter.Blocked, "navigation routes"):
            adopter.adopt(self.source, self.package, self.probe, True)
        self.assertEqual(self.disk(), OLD)

    def test_receipt_finalization_failure_restores_originals(self):
        original_write = adopter.write_receipt
        failures = []

        def fail_final_receipt(path, record):
            if record["state"] == "applied" and not failures:
                failures.append("injected")
                raise OSError("simulated receipt disk full")
            return original_write(path, record)

        with patch.object(adopter, "write_receipt", side_effect=fail_final_receipt):
            with self.assertRaisesRegex(adopter.Blocked, "rolled-back"):
                adopter.adopt(self.source, self.package, self.probe, True)
        self.assertEqual(failures, ["injected"])
        self.assertEqual(self.disk(), OLD)
        self.probe.verify(OLD)

    def test_restore_validation_failure_recovers_installed_version(self):
        result = adopter.adopt(self.source, self.package, self.probe, True)
        receipt_path = Path(result["receipt"])

        class FailAfterRestoreProbe:
            def verify(inner, files):
                if files == OLD:
                    raise adopter.Blocked("injected restore served-byte failure")
                self.probe.verify(files)

        with self.assertRaisesRegex(adopter.Blocked, "restore verification failed"):
            adopter.restore(receipt_path, self.package, FailAfterRestoreProbe())
        self.assertEqual(self.disk(), NEW)
        self.probe.verify(NEW)
        self.assertEqual(__import__("json").loads(receipt_path.read_text())["state"], "applied")

    def test_restore_prepared_receipt_at_each_replacement_boundary(self):
        receipt_path = self.prepared_receipt()
        prepared = receipt_path.read_bytes()
        mixed = {**OLD, "experience-ui.js": NEW["experience-ui.js"]}
        for state, installed in (("all-old", OLD), ("mixed", mixed), ("all-new", NEW)):
            with self.subTest(state=state):
                receipt_path.write_bytes(prepared)
                for name, data in installed.items():
                    (self.package / name).write_bytes(data)

                result = adopter.restore(receipt_path, self.package, self.probe)

                self.assertEqual(result["state"], "restored")
                self.assertTrue(result["served_verified"])
                self.assertEqual(self.disk(), OLD)
                self.probe.verify(OLD)
                restored = json.loads(receipt_path.read_bytes())
                self.assertEqual(restored["state"], "restored")
                self.assertEqual(restored["previous_sha256"], json.loads(prepared)["previous_sha256"])

    def test_restore_prepared_receipt_refuses_unknown_asset(self):
        receipt_path = self.prepared_receipt()
        prepared = receipt_path.read_bytes()
        drifted = {**OLD, "experience-ui.js": b"unrecognized asset contents"}
        (self.package / "experience-ui.js").write_bytes(drifted["experience-ui.js"])

        with self.assertRaisesRegex(adopter.Blocked, "changed after deployment"):
            adopter.restore(receipt_path, self.package, self.probe)

        self.assertEqual(self.disk(), drifted)
        self.assertEqual(receipt_path.read_bytes(), prepared)

    def test_restore_prepared_receipt_refuses_backup_with_only_a_matching_recorded_hash(self):
        receipt_path = self.prepared_receipt()
        name = "experience-ui.js"
        (self.package / name).write_bytes(NEW[name])
        changed_backup = b"unrecognized backup contents"
        (receipt_path.parent / (name + ".bak")).write_bytes(changed_backup)
        receipt = json.loads(receipt_path.read_bytes())
        receipt["previous_sha256"][name] = adopter.sha256(changed_backup)
        adopter.write_receipt(receipt_path, receipt)

        with self.assertRaisesRegex(adopter.Blocked, "backup integrity changed"):
            adopter.restore(receipt_path, self.package, self.probe)

        self.assertEqual(self.disk(), {**OLD, name: NEW[name]})
        self.assertEqual(json.loads(receipt_path.read_bytes())["state"], "prepared")

    def test_restore_prepared_receipt_can_retry_after_final_receipt_write_fails(self):
        receipt_path = self.prepared_receipt()
        prepared = receipt_path.read_bytes()
        mixed = {**OLD, "experience-ui.js": NEW["experience-ui.js"]}
        (self.package / "experience-ui.js").write_bytes(mixed["experience-ui.js"])
        replace = adopter.os.replace

        def fail_receipt_replace(source, target):
            if target == receipt_path:
                raise OSError("receipt replacement failed")
            replace(source, target)

        with patch.object(adopter.os, "replace", side_effect=fail_receipt_replace):
            with self.assertRaisesRegex(adopter.Blocked, "restore verification failed"):
                adopter.restore(receipt_path, self.package, self.probe)

        self.assertEqual(self.disk(), mixed)
        self.probe.verify(mixed)
        self.assertEqual(receipt_path.read_bytes(), prepared)
        self.assertEqual(adopter.restore(receipt_path, self.package, self.probe)["state"], "restored")
        self.assertEqual(self.disk(), OLD)

    def test_restore_reports_failed_recovery_receipt_write(self):
        result = adopter.adopt(self.source, self.package, self.probe, True)
        receipt_path = Path(result["receipt"])
        prior_receipt = receipt_path.read_bytes()

        class FailRestoreAndRecoveryProbe:
            def __init__(inner):
                inner.calls = 0

            def verify(inner, files):
                inner.calls += 1
                if inner.calls > 1:
                    raise adopter.Blocked("injected restore/recovery readback failure")
                self.probe.verify(files)

        with patch.object(adopter, "write_receipt", side_effect=OSError("injected receipt write failure")):
            with self.assertRaisesRegex(adopter.Blocked, "served:Blocked,receipt:OSError"):
                adopter.restore(receipt_path, self.package, FailRestoreAndRecoveryProbe())
        self.assertEqual(self.disk(), NEW)
        self.probe.verify(NEW)
        self.assertEqual(receipt_path.read_bytes(), prior_receipt)

    def test_failure_while_installing_second_asset_restores_both(self):
        original_atomic = adopter.atomic_bytes
        failed = []

        def fail_second(path, data, mode):
            if path.name == "experience-ui.css" and data == NEW["experience-ui.css"] and not failed:
                failed.append(True)
                raise OSError("injected second-asset write failure")
            return original_atomic(path, data, mode)

        with patch.object(adopter, "atomic_bytes", side_effect=fail_second):
            with self.assertRaisesRegex(adopter.Blocked, "state=rolled-back"):
                adopter.adopt(self.source, self.package, self.probe, True)
        self.assertEqual(self.disk(), OLD)
        self.probe.verify(OLD)

    def test_rollback_failure_is_reported_and_receipt_preserved(self):
        original_atomic = adopter.atomic_bytes
        failed = []

        def fail_first_rollback(path, data, mode):
            if path.name == "experience-ui.js" and data == OLD["experience-ui.js"] and not failed:
                failed.append(True)
                raise OSError("injected rollback write failure")
            return original_atomic(path, data, mode)

        class FailNewProbe:
            def verify(inner, files):
                if files == NEW:
                    raise adopter.Blocked("injected post-update failure")
                return self.probe.verify(files)

        with patch.object(adopter, "atomic_bytes", side_effect=fail_first_rollback):
            with self.assertRaisesRegex(adopter.Blocked, "state=rollback-failed") as caught:
                adopter.adopt(self.source, self.package, FailNewProbe(), True)
        self.assertEqual(len(failed), 1)
        self.assertEqual(self.disk()["experience-ui.js"], NEW["experience-ui.js"])
        self.assertEqual(self.disk()["experience-ui.css"], OLD["experience-ui.css"])
        receipt_path = Path(str(caught.exception).partition("receipt=")[2])
        self.assertEqual(__import__("json").loads(receipt_path.read_text())["state"], "rollback-failed")

    def test_already_installed_requires_actual_served_files(self):
        for name in adopter.ASSETS:
            (self.package / name).write_bytes(NEW[name])
        result = adopter.adopt(self.source, self.package, self.probe, True)
        self.assertEqual(result["state"], "already-installed")
        self.assertFalse((self.home / ".icarus-horizon-adoption").exists())

    @unittest.skipUnless((SCRIPT.parent.parent / "icarus_engine" / "experience-ui.js").is_file(),
                         "reviewed Icarus asset fixture unavailable in isolated contributor workspace")
    def test_reviewed_source_assets_equal_pinned_hashes(self):
        # setUp replaces TARGET_SHA256 with synthetic fixture hashes. Restore
        # reviewed source hashes for this independent published-source check.
        files = adopter.source_bytes(SCRIPT.parent.parent)
        with patch.object(adopter, "TARGET_SHA256", REVIEWED_TARGET_SHA256):
            adopter.check_source(files)

    def test_pinned_production_hashes_reject_synthetic_fixture(self):
        with patch.object(adopter, "TARGET_SHA256", REVIEWED_TARGET_SHA256):
            with self.assertRaisesRegex(adopter.Blocked, "does not match reviewed merge"):
                adopter.check_source(adopter.source_bytes(self.source))


if __name__ == "__main__":
    unittest.main()
