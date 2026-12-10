"""Focused receipt and command tests for the offline Atlas handoff."""

from copy import deepcopy
from pathlib import Path
import hashlib
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from icarus_engine import atlas_handoff as handoff
from icarus_engine.blackbox import snapshot


CASE = "provider_latency:2"


class AtlasHandoffTests(unittest.TestCase):
    def setUp(self):
        self.current = snapshot()
        self.document = handoff.export_handoff(CASE, current=self.current)

    def test_real_pins_and_historical_rejection_round_trip(self):
        self.assertEqual(self.document, handoff.export_handoff(CASE))
        same = handoff.reopen_handoff(self.document)
        self.assertEqual(handoff.reopen_handoff(self.document.replace(b"\n", b"\r\n")), same)
        self.assertEqual(same["case"]["id"], CASE)
        transfer = self.current["horizon"]["receipt"]["source_transfer"]
        family = next(group for group in transfer["groups"] if CASE in group["members"])
        self.assertEqual(same["case"]["family_signature"], family["family"])
        self.assertEqual(same["case"]["parent_id"], transfer["parent_receipt_id"])
        self.assertEqual(same["paired_outcomes"], {"candidate": "correct", "rival": "incorrect"})
        self.assertEqual(same["rios"]["verdict"], "REJECTED")
        for source in same["sources"]:
            raw = (Path(__file__).resolve().parents[1] / source["path"]).read_bytes()
            self.assertEqual(hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest(), source["sha256"])

    def test_unknown_case_is_distinct_from_parent_drift(self):
        with self.assertRaisesRegex(handoff.HandoffError, "Case absent"):
            handoff.export_handoff("missing:9", current=self.current)
        self.current["experiment"]["receipt_id"] = "a" * 64
        with self.assertRaisesRegex(handoff.HandoffError, "Blackbox parent receipt changed"):
            handoff.reopen_handoff(self.document, current=self.current)

    def test_changed_horizon_identity_and_family_are_reported(self):
        changed = deepcopy(self.current)
        changed["horizon"]["receipt"]["receipt_id"] = "b" * 64
        with self.assertRaisesRegex(handoff.HandoffError, "Horizon receipt changed"):
            handoff.reopen_handoff(self.document, current=changed)
        changed = deepcopy(self.current)
        transfer = changed["horizon"]["receipt"]["source_transfer"]
        family = next(group for group in transfer["groups"] if CASE in group["members"])
        family["family"] = "c" * 64
        with self.assertRaisesRegex(handoff.HandoffError, "Horizon family signature changed"):
            handoff.reopen_handoff(self.document, current=changed)
        transfer["groups"].remove(family)
        with self.assertRaisesRegex(handoff.HandoffError, "Horizon family absent"):
            handoff.reopen_handoff(self.document, current=changed)

    def test_missing_audit_is_explicit_and_does_not_replace_archived_verdict(self):
        self.current.update(rios_audit_status="UNAVAILABLE", rios_audit=None)
        self.assertIn(b"Archived RIOS parent verdict: Unavailable", handoff.export_handoff(CASE, current=self.current))
        with self.assertRaisesRegex(handoff.HandoffError, "Archived RIOS audit unavailable"):
            handoff.reopen_handoff(self.document, current=self.current)

    def test_extra_snapshot_fields_cannot_escape(self):
        fixture_value = "unique-field-outside-checkpoint"
        self.current["runtime_token"] = fixture_value
        self.current["experiment"]["raw_market_rows"] = [{"unreviewed": fixture_value}]
        self.current["rios_audit"]["result"]["session_id"] = fixture_value
        result = self.current["experiment"]["domains"][0]["candidate"]["results"][0]
        result["extra_metadata"] = fixture_value
        self.assertEqual(handoff.export_handoff(CASE, current=self.current), self.document)
        self.assertNotIn(fixture_value.encode(), self.document)

    def test_rejects_mutated_markdown_payload_and_oversized_input(self):
        with self.assertRaisesRegex(handoff.HandoffError, "differs"):
            handoff.reopen_handoff(self.document.replace(b"Candidate outcome:", b"Changed outcome:"))
        with self.assertRaisesRegex(handoff.HandoffError, "Archived RIOS audit changed"):
            handoff.reopen_handoff(self.document.replace(b'"REJECTED"', b'"ACCEPTED"'))
        with self.assertRaisesRegex(handoff.HandoffError, "byte limit"):
            handoff.reopen_handoff(b"x" * (handoff.MAX_BYTES + 1))

    def test_export_fresh_process_reopen_and_no_overwrite(self):
        command = [sys.executable, "-m", "icarus_engine.atlas_handoff"]
        with TemporaryDirectory() as scratch:
            path = Path(scratch) / "case.md"
            subprocess.run([*command, "export", CASE, "--output", str(path)], check=True)
            self.assertEqual(path.read_bytes(), self.document)
            result = subprocess.run([*command, "reopen", str(path)], check=True, capture_output=True)
            self.assertIn(b"Verified provider_latency:2", result.stdout)
            result = subprocess.run([*command, "export", CASE, "--output", str(path)], capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(path.read_bytes(), self.document)


if __name__ == "__main__":
    unittest.main()
