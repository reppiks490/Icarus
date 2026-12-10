"""Offline publication boundaries; no provider, GitHub, or credential calls."""
from __future__ import annotations

import copy
import hashlib
import importlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


REPOSITORY = "reppiks490/Icarus"
HEAD = "a" * 40
RUN = 48410900092
ATTEMPT = 1
ROOT = Path(__file__).resolve().parents[1]
COLLECTION = "automation_intelligence/provider_collection_v1"


class PublicationWorkflowTests(unittest.TestCase):
    def test_workflow_preserves_pr_gating_and_exact_source_revision(self):
        workflow = (ROOT / ".github/workflows/provider-exhaustive-collection.yml").read_text()
        self.assertIn("contents: read", workflow)
        self.assertNotIn("contents: write", workflow)
        self.assertNotIn("[skip ci]", workflow)
        self.assertNotRegex(workflow, r"\bgit (?:add|commit|push|rebase|config)\b")
        self.assertIn("ref: ${{ github.sha }}", workflow)
        self.assertIn("persist-credentials: false", workflow)

    def test_workflow_retains_review_candidate_without_changing_acquisition(self):
        workflow = (ROOT / ".github/workflows/provider-exhaustive-collection.yml").read_text()
        for expected in (
            "tools.provider_publication_bundle", "tests/test_provider_publication_bundle.py",
            "REVIEW_PROMOTION_PENDING", "provider-publication-${{ matrix.provider }}-${{ github.run_id }}-${{ github.run_attempt }}",
            "--request-budget 20 --delay-seconds 13", "actions/cache/restore@v4",
            "actions/cache/save@v4", ".provider_collection_archives/providers-${{ github.run_id }}-${{ github.run_attempt }}-${{ matrix.provider }}/",
            "--source-head '${{ github.sha }}'", "if-no-files-found: error",
        ):
            self.assertIn(expected, workflow)
        self.assertIn("steps.collection.outcome == 'success'", workflow)
        self.assertIn("steps.publication_bundle.outcome == 'success'", workflow)


class PublicationBundleTests(unittest.TestCase):
    def setUp(self):
        self.module = importlib.import_module("tools.provider_publication_bundle")
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "checkout"
        self.root.mkdir()
        self.output = Path(self.temp.name) / "review"
        self.provider = "intrinio"
        self.run = f"providers-{RUN}-{ATTEMPT}-{self.provider}"
        self.paths = self.expected_paths()
        self.receipt = {
            "schema_version": "icarus-provider-collection-cycle-v1", "run_id": self.run,
            "started_at_utc": "2026-12-09T21:00:00+00:00", "completed_at_utc": "2026-12-09T21:00:01+00:00",
            "providers": {self.provider: {"status": "BLOCKED_AUTHENTICATION", "credential_present": True,
                         "requests": 1, "collected_pages": 0, "collected_rows": 0, "research_features": []}},
            "requests": 1, "catalog": {"coverage_complete": False},
            "execution_authorized": False, "chatgpt_tokens_used": 0, "paid_model_calls": 0,
            "databento_excluded": True, "raw_payloads_public": False,
        }
        self.event = {
            "schema_version": "icarus-mcp-event-v1", "event_id": self.run + "-provider-coverage",
            "at_utc": self.receipt["completed_at_utc"], "category": "AUDIT", "source": "MACRO_AUTOMATION",
            "status": "DEGRADED", "severity": "MEDIUM", "surface": ["Provider entitlement and collection coverage"],
            "summary": "Provider catalog acquisition: 1 requests; full coverage remains explicitly incomplete.",
            "paths": [self.paths["cycle_receipt"]],
            "evidence": [{"classification": "FACT", "provider_status": {self.provider: "BLOCKED_AUTHENTICATION"},
                          "catalog": self.receipt["catalog"]}], "execution_authorized": False,
        }
        self.write_inputs()
        self.head_patch = patch.object(self.module, "checkout_head", return_value=HEAD)
        self.head_patch.start()
        self.addCleanup(self.head_patch.stop)

    def expected_paths(self):
        return {
            "cycle_receipt": f"{COLLECTION}/cycles/{self.run}/receipt.json",
            "latest": f"{COLLECTION}/latest/{self.provider}.json",
            "mcp_event": f"automation_intelligence/mcp_interface/events/provider-coverage-{self.run}.json",
            "encrypted_checkpoint": f"{COLLECTION}/checkpoints/{self.provider}.enc",
        }

    def write_json(self, path, data, *, sort_keys=True):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(data, indent=2, sort_keys=sort_keys) + "\n")

    def write_inputs(self):
        self.write_json(self.paths["cycle_receipt"], self.receipt)
        self.write_json(self.paths["latest"], self.receipt)
        self.write_json(self.paths["mcp_event"], self.event)

    def prepare(self, **overrides):
        args = dict(root=self.root, output=self.output, provider=self.provider,
                    run_id=RUN, attempt=ATTEMPT, head_sha=HEAD, repository=REPOSITORY)
        args.update(overrides)
        return self.module.prepare_bundle(**args)

    def verify(self, **overrides):
        args = dict(bundle=self.output, provider=self.provider, run_id=RUN,
                    attempt=ATTEMPT, head_sha=HEAD, repository=REPOSITORY)
        args.update(overrides)
        return self.module.verify_bundle(**args)

    def assert_rejected_without_output(self, **overrides):
        with self.assertRaises(ValueError):
            self.prepare(**overrides)
        self.assertFalse(self.output.exists())

    def test_complete_bundle_preserves_original_bytes_and_exact_hashes(self):
        manifest = self.prepare()
        self.assertEqual(manifest["publication_status"], "REVIEW_PROMOTION_PENDING")
        self.assertFalse(manifest["execution_authorized"])
        self.assertEqual(manifest["source"], {
            "repository": REPOSITORY, "workflow": ".github/workflows/provider-exhaustive-collection.yml",
            "run_id": RUN, "run_attempt": ATTEMPT, "head_sha": HEAD,
            "collection_run_id": self.run,
        })
        self.assertEqual({item["role"] for item in manifest["files"]}, {"cycle_receipt", "latest", "mcp_event"})
        for item in manifest["files"]:
            raw = (self.root / item["path"]).read_bytes()
            self.assertEqual((self.output / "files" / item["path"]).read_bytes(), raw)
            self.assertEqual(item["sha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(item["size_bytes"], len(raw))
        self.assertEqual(self.verify(), manifest)
        actual = {p.relative_to(self.output).as_posix() for p in self.output.rglob("*") if p.is_file()}
        self.assertEqual(actual, {"manifest.json", "SHA256SUMS"} | {"files/" + item["path"] for item in manifest["files"]})

    def test_candidate_bytes_are_deterministic_for_same_source(self):
        self.prepare()
        other = Path(self.temp.name) / "second"
        self.prepare(output=other)
        a = {str(p.relative_to(self.output)): p.read_bytes() for p in self.output.rglob("*") if p.is_file()}
        b = {str(p.relative_to(other)): p.read_bytes() for p in other.rglob("*") if p.is_file()}
        self.assertEqual(a, b)

    def test_latest_semantic_changes_are_rejected(self):
        changed = copy.deepcopy(self.receipt)
        changed["providers"][self.provider]["status"] = "COLLECTED_PARTIAL"
        self.write_json(self.paths["latest"], changed)
        self.assert_rejected_without_output()

    def test_json_boolean_and_number_types_cannot_substitute_for_each_other(self):
        changed = copy.deepcopy(self.receipt)
        changed["execution_authorized"] = 0
        self.write_json(self.paths["latest"], changed)
        self.assert_rejected_without_output()

    def test_overflowed_json_numbers_cannot_enter_matching_receipts(self):
        for role in ("cycle_receipt", "latest"):
            path = self.root / self.paths[role]
            path.write_text(path.read_text().replace('"requests": 1', '"requests": 1e400'))
        self.assert_rejected_without_output()

    def test_other_run_or_provider_cannot_be_substituted(self):
        for field, value in (("run_id", "providers-1-1-intrinio"), ("providers", {"fred": {"status": "BLOCKED"}})):
            with self.subTest(field=field):
                original = copy.deepcopy(self.receipt)
                self.receipt[field] = value
                self.write_inputs()
                self.assert_rejected_without_output()
                self.receipt = original

    def test_mcp_event_must_reference_exact_cycle_and_status(self):
        cases = [
            ("event_id", "providers-1-1-intrinio-provider-coverage"),
            ("paths", [f"{COLLECTION}/cycles/other/receipt.json"]),
            ("evidence", [{"classification": "FACT", "provider_status": {"fred": "COLLECTED_PARTIAL"}, "catalog": {}}]),
            ("execution_authorized", True),
        ]
        for field, value in cases:
            with self.subTest(field=field):
                event = copy.deepcopy(self.event)
                event[field] = value
                self.write_json(self.paths["mcp_event"], event)
                self.assert_rejected_without_output()

    def test_missing_required_file_does_not_create_partial_candidate(self):
        (self.root / self.paths["mcp_event"]).unlink()
        self.assert_rejected_without_output()

    def test_standby_serialization_difference_is_preserved_and_old_checkpoint_omitted(self):
        self.provider = "bybit"
        self.run = f"providers-{RUN}-{ATTEMPT}-bybit"
        self.paths = self.expected_paths()
        self.receipt = {
            "schema_version": "icarus-provider-owner-standby-v1", "run_id": self.run, "provider": "bybit",
            "credential_present": False, "preferred_repository": "reppiks490/Icarus-engine",
            "status": "STANDBY_PREFERRED_OWNER", "execution_authorized": False,
            "chatgpt_tokens_used": 0, "paid_model_calls": 0, "databento_excluded": True,
        }
        self.event.update(event_id=self.run + "-provider-standby", paths=[self.paths["cycle_receipt"]],
                          evidence=[{"classification": "FACT", "preferred_repository": "reppiks490/Icarus-engine", "credential_present": False}])
        self.write_inputs()
        self.write_json(self.paths["latest"], self.receipt, sort_keys=False)
        self.assertNotEqual((self.root / self.paths["cycle_receipt"]).read_bytes(), (self.root / self.paths["latest"]).read_bytes())
        checkpoint = self.root / self.paths["encrypted_checkpoint"]
        checkpoint.parent.mkdir(parents=True)
        checkpoint.write_bytes(b"old checkpoint bytes must never be promoted")
        manifest = self.prepare()
        self.assertEqual(len(manifest["files"]), 3)
        self.assertEqual(self.verify(), manifest)

    def test_checkpoint_is_only_included_with_current_encryption_receipt(self):
        self.receipt["checkpoint_status"] = "ENCRYPTED_AES256_GCM"
        self.write_inputs()
        checkpoint = self.root / self.paths["encrypted_checkpoint"]
        checkpoint.parent.mkdir(parents=True)
        checkpoint.write_bytes(bytes(range(64)))
        manifest = self.prepare()
        self.assertEqual(len(manifest["files"]), 4)
        self.assertEqual((self.output / "files" / self.paths["encrypted_checkpoint"]).read_bytes(), bytes(range(64)))
        self.assertEqual(self.verify(), manifest)

    def test_missing_attested_checkpoint_is_rejected(self):
        self.receipt["checkpoint_status"] = "ENCRYPTED_AES256_GCM"
        self.write_inputs()
        self.assert_rejected_without_output()

    def test_short_or_obvious_plaintext_checkpoint_is_rejected(self):
        self.receipt["checkpoint_status"] = "ENCRYPTED_AES256_GCM"
        self.write_inputs()
        checkpoint = self.root / self.paths["encrypted_checkpoint"]
        checkpoint.parent.mkdir(parents=True)
        for raw in (b"short", b"SQLite format 3\0" + b"x" * 40, b'{"sqlite":"plaintext database or provider key"}'):
            with self.subTest(size=len(raw)):
                checkpoint.write_bytes(raw)
                self.assert_rejected_without_output()

    def test_unrelated_raw_archives_logs_keys_and_stale_receipts_are_excluded(self):
        for relative in (".env", "provider.log", ".provider_collection_archives/raw.enc", f"{COLLECTION}/cycles/old/receipt.json"):
            target = self.root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("private content that must not be copied")
        manifest = self.prepare()
        self.assertEqual(len(manifest["files"]), 3)
        for path in self.output.rglob("*"):
            if path.is_file():
                self.assertNotIn(b"private content", path.read_bytes())

    def test_sensitive_json_fields_and_public_raw_payload_claims_are_rejected(self):
        for field, value in (("api_key", "must-not-be-printed"), ("raw_payloads_public", True), ("execution_authorized", True)):
            with self.subTest(field=field):
                original = copy.deepcopy(self.receipt)
                self.receipt[field] = value
                self.write_inputs()
                self.assert_rejected_without_output()
                self.receipt = original

    def test_duplicate_keys_and_nonfinite_json_are_rejected(self):
        for raw in ('{"run_id":"one","run_id":"two"}', '{"value":NaN}'):
            with self.subTest(raw=raw):
                (self.root / self.paths["latest"]).write_text(raw)
                self.assert_rejected_without_output()

    def test_symbolic_links_are_not_publication_inputs(self):
        target = self.root / self.paths["mcp_event"]
        outside = Path(self.temp.name) / "outside.json"
        outside.write_bytes(target.read_bytes())
        target.unlink()
        try:
            target.symlink_to(outside)
        except OSError:
            self.skipTest("This platform cannot create the symbolic-link fixture")
        self.assert_rejected_without_output()

    def test_invalid_source_identity_or_checkout_drift_is_rejected(self):
        for overrides in ({"provider": "../intrinio"}, {"run_id": True}, {"run_id": 0},
                          {"attempt": 0}, {"head_sha": "bad"}, {"repository": "other/repo"}):
            with self.subTest(overrides=overrides):
                self.assert_rejected_without_output(**overrides)
        with patch.object(self.module, "checkout_head", return_value="b" * 40):
            self.assert_rejected_without_output()

    def test_existing_output_is_not_overwritten(self):
        self.output.mkdir()
        marker = self.output / "keep"
        marker.write_text("existing review")
        with self.assertRaises(ValueError):
            self.prepare()
        self.assertEqual(marker.read_text(), "existing review")

    def test_verifier_rejects_tampering_extra_members_and_wrong_source(self):
        self.prepare()
        latest = self.output / "files" / self.paths["latest"]
        original = latest.read_bytes()
        latest.write_bytes(original + b" ")
        with self.assertRaises(ValueError):
            self.verify()
        latest.write_bytes(original)
        extra = self.output / "unexpected.txt"
        extra.write_text("out of scope")
        with self.assertRaises(ValueError):
            self.verify()
        extra.unlink()
        with self.assertRaises(ValueError):
            self.verify(attempt=2)
        with self.assertRaises(ValueError):
            self.verify(head_sha="b" * 40)


if __name__ == "__main__":
    unittest.main()
