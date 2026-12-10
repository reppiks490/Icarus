"""Acceptance-boundary regressions; native HTTP itself runs on the real artifact in CI."""
from copy import deepcopy
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from icarus_engine.external_qlib_evidence import ENV_KEYS
from icarus_engine.external_qlib_native import QLIB_REVISION
from tools import rehearse_external_qlib_workspace as workspace
from tools.rehearse_external_qlib_workspace import (
    WorkspaceRehearsalRejected, evidence_environment, rehearse_workspace, validate_projection,
)


def valid_payload():
    return {"execution_authorized": False, "production_decision_authorized": False,
            "external_research": {"qlib": {
                "status": "PASS", "evidence_state": "VERIFIED_RECEIPT", "freshness": "FRESH",
                "dataset_kind": "synthetic", "evidence_kind": "SYNTHETIC_INTEROPERABILITY",
                "producer_revision": "a" * 40, "receipt_sha256": "b" * 64,
                "qlib_revision": QLIB_REVISION, "native_runtime_executed": True,
                "model_trained": True, "model_approved": False, "forecasting_validated": False,
                "market_validated": False, "execution_authorized": False,
                "production_decision_authorized": False, "authority_granted": "NONE"}}}


class WorkspaceAcceptanceTests(unittest.TestCase):
    def test_browser_content_proof_rejects_empty_partial_and_occluded_targets(self):
        good = [{"id": target[0], "fully_in_viewport": True, "unobscured": True}
                for target in workspace.BROWSER_TARGETS]
        workspace._require_browser_targets(good)
        occluded = deepcopy(good)
        occluded[3]["unobscured"] = False
        coerced = deepcopy(good)
        coerced[0]["fully_in_viewport"] = 1
        duplicate = deepcopy(good)
        duplicate[-1]["id"] = duplicate[0]["id"]
        for candidate in ([], good[:-1], occluded, coerced, duplicate):
            with self.subTest(candidate=candidate):
                with self.assertRaises(WorkspaceRehearsalRejected):
                    workspace._require_browser_targets(candidate)

    def test_browser_failure_diagnostics_are_bounded_and_redact_the_token(self):
        token = "temporary-secret-token"
        diagnostic = workspace.browser_failure_diagnostic(
            "SCREENSHOT_390", RuntimeError(token + "!" * 9000), token,
            [token + "?" * 2000] * 20,
        )
        self.assertEqual(diagnostic["status"], "FAIL")
        self.assertEqual(diagnostic["stage"], "SCREENSHOT_390")
        self.assertEqual(len(diagnostic["detail"]), 4000)
        self.assertEqual(len(diagnostic["page_errors"]), 10)
        self.assertNotIn(token, str(diagnostic))
        self.assertTrue(all(len(item) == 1000 for item in diagnostic["page_errors"]))
        self.assertIs(diagnostic["execution_authorized"], False)
        self.assertIs(diagnostic["owner_device_verified"], False)
        nested = workspace.browser_failure_diagnostic(
            "LAYOUT", WorkspaceRehearsalRejected("LAYOUT_INVALID", detail=token + " geometry"),
            token, [],
        )
        self.assertIn("geometry", nested["detail"])
        self.assertNotIn(token, nested["detail"])

    def test_projection_rejects_authority_and_truthiness_escalation(self):
        for key, value in (("execution_authorized", True), ("market_validated", 0),
                           ("model_approved", 1), ("native_runtime_executed", 1),
                           ("authority_granted", "EXECUTION")):
            with self.subTest(key=key, value=value):
                payload = deepcopy(valid_payload())
                payload["external_research"]["qlib"][key] = value
                with self.assertRaises(WorkspaceRehearsalRejected):
                    validate_projection(payload, "a" * 40, "b" * 64)

    def test_projection_rejects_wrong_revision_staleness_and_missing_native_execution(self):
        for key, value in (("producer_revision", "c" * 40), ("receipt_sha256", "c" * 64),
                           ("freshness", "STALE"), ("dataset_kind", "market"),
                           ("model_trained", False), ("status", "SKIPPED")):
            with self.subTest(key=key):
                payload = valid_payload()
                payload["external_research"]["qlib"][key] = value
                with self.assertRaises(WorkspaceRehearsalRejected):
                    validate_projection(payload, "a" * 40, "b" * 64)

    def test_environment_restored_on_exception(self):
        original = {ENV_KEYS[0]: "prior-root", "ICARUS_FEED": "databento"}
        with patch.dict(os.environ, original, clear=True):
            with self.assertRaises(RuntimeError):
                with evidence_environment(dict.fromkeys(ENV_KEYS, "temporary")):
                    self.assertEqual(os.environ["ICARUS_FEED"], "file")
                    raise RuntimeError("test interruption")
            self.assertEqual(dict(os.environ), original)

    def test_consumer_source_requires_actual_matching_clean_commit(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "workspace.py"
            source.write_text("# exercised source\n", encoding="utf-8")
            def git(*args):
                return subprocess.check_output(["git", "-C", str(root), *args], stderr=subprocess.PIPE)
            git("init")
            git("add", "workspace.py")
            git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                "commit", "-m", "Source identity fixture")
            revision = git("rev-parse", "HEAD").decode().strip()
            with patch.object(workspace, "SOURCE_ROOT", root), \
                    patch.object(workspace, "SOURCE_PATHS", ("workspace.py",)):
                identity = workspace.workspace_source_identity(revision)
                self.assertEqual(identity["consumer_source_revision"], revision)
                self.assertIs(identity["consumer_source_bound_to_revision"], True)
                with self.assertRaisesRegex(ValueError, "SOURCE_REVISION_MISMATCH"):
                    workspace.workspace_source_identity("0" * 40)
                source.write_text("# different code\n", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "TRACKED_SOURCE_DIRTY"):
                    workspace.workspace_source_identity(revision)

    def test_loopback_opener_bypasses_inherited_proxies(self):
        with patch("urllib.request.build_opener") as build:
            response = build.return_value.open.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = b'{"status":"ok"}'
            status, body = workspace._request("http://127.0.0.1:1234", "temporary-token")
            self.assertEqual((status, body), (200, {"status": "ok"}))
            self.assertEqual(build.call_args.args[0].proxies, {})

    def test_missing_artifact_cannot_publish_passing_report(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "report"
            with self.assertRaises(ValueError):
                rehearse_workspace(Path(temporary) / "missing", expected_receipt_sha256="b" * 64,
                                   producer_revision="a" * 40, output=output)
            self.assertFalse(output.exists())

    def test_report_cannot_modify_the_verified_artifact_inventory(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with self.assertRaisesRegex(WorkspaceRehearsalRejected, "OUTPUT_INSIDE_ARTIFACT"):
                rehearse_workspace(root, expected_receipt_sha256="b" * 64,
                                   producer_revision="a" * 40, output=root / "report")

    def test_existing_output_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            marker = root / "retained.txt"
            marker.write_text("keep", encoding="utf-8")
            with self.assertRaisesRegex(WorkspaceRehearsalRejected, "OUTPUT_ALREADY_EXISTS"):
                rehearse_workspace(root / "artifact", expected_receipt_sha256="b" * 64,
                                   producer_revision="a" * 40, output=root)
            self.assertEqual(marker.read_text(encoding="utf-8"), "keep")


if __name__ == "__main__":
    unittest.main()
