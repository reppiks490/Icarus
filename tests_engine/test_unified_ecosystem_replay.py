"""Check the immutable offline handoff and rerun it where donors are available."""
import json
from pathlib import Path
import unittest

from icarus_engine.blackbox_horizon import digest
from tools.unified_ecosystem_replay import ARTIFACT, COHORT, MODULES, receipt_bytes, run_replay


SIBLINGS = Path(__file__).resolve().parents[2]


class UnifiedReplayTests(unittest.TestCase):
    def test_packaged_receipt_keeps_every_opportunity_and_censor(self):
        artifact = json.loads(ARTIFACT.read_bytes())
        receipt_id = artifact.pop("receipt_id")
        self.assertEqual(receipt_id, digest(artifact))
        self.assertEqual(artifact["evidence_grade"], "SYNTHETIC_REPLAY")
        self.assertIs(artifact["execution_authorized"], False)
        self.assertIs(artifact["production_decision_authorized"], False)
        self.assertEqual([row["bar"] for row in artifact["timeline"]], list(COHORT))
        self.assertEqual(artifact["counts"]["opportunities"], 48)
        self.assertEqual(artifact["counts"]["pending_labels"], 2)
        self.assertEqual(artifact["counts"]["feature_unavailable"], 5)
        self.assertEqual(artifact["counts"]["complete_pairs"], 10)
        self.assertEqual(artifact["horizon"]["population"], 48)
        self.assertEqual(artifact["horizon_operational"]["upper"], "-13/48")
        self.assertEqual(artifact["timely_control"]["paired"]["population"], 48)
        cells = {(cell["schedule"], cell["threshold"]): cell for cell in artifact["sensitivity"]}
        self.assertEqual(len(cells), 9)
        for cell in cells.values():
            self.assertEqual(cell["latent"]["population"], 48)
            self.assertEqual(cell["operational"]["population"], 48)
            self.assertEqual(cell["pending"], 2)
            self.assertEqual(cell["features_missing"] + cell["selected"] + cell["abstained"], 48)
        original = cells["original", "0.20"]
        self.assertEqual(original["operational"], artifact["horizon_operational"])
        self.assertEqual(original["latent"], artifact["horizon"])
        self.assertEqual(cells["timely", "0.00"]["selected"], 48)
        self.assertEqual(cells["stress", "0.00"]["features_missing"], 10)
        self.assertEqual(cells["timely", "0.20"]["selected"], 0)
        timing = {(row["development"], row["holdout"]): row for row in artifact["timing_decomposition"]}
        self.assertEqual({key: row["selected"] for key, row in timing.items()},
                         {("original", "original"): 11, ("original", "timely"): 12,
                          ("timely", "original"): 0, ("timely", "timely"): 0})
        self.assertEqual({row["operational"]["population"] for row in timing.values()}, {48})
        self.assertEqual({row["pending"] for row in timing.values()}, {2})



        for row in artifact["timeline"]:
            with self.subTest(bar=row["bar"]):
                if not row["label_available_at_cutoff"]:
                    self.assertIsNone(row["candidate_correct"])
                    self.assertIsNone(row["rival_correct"])
                    self.assertIsNone(row["timely_control_rival_correct"])
                if row["state"] == "FEATURE_UNAVAILABLE":
                    self.assertIsNone(row["feature_available_at"])
                    self.assertIsNone(row["selected"])
                else:
                    self.assertLessEqual(row["feature_available_at"], row["decision_at"])
        self.assertTrue(all(row["heldout_updates"] == 0 for row in artifact["folds"]))

    @unittest.skipUnless(all((SIBLINGS / donor / ".git").exists() for donor, *_ in MODULES),
                         "local sibling checkouts are required for native replay")
    def test_exact_replay_exposes_a_pure_availability_ablation(self):
        receipt = run_replay(SIBLINGS)
        self.assertEqual(receipt_bytes(receipt), ARTIFACT.read_bytes().replace(b"\r\n", b"\n"))
        self.assertNotEqual(receipt["aion_head"], receipt["timely_control"]["aion_head"])
        self.assertEqual(receipt["timely_control"]["feature_unavailable"], 0)
        self.assertEqual(receipt["counts"]["timely_control_extra_scored"], 4)
        for row in receipt["timeline"]:
            if row["rival_correct"] is not None:
                self.assertEqual(row["rival_correct"], row["timely_control_rival_correct"])
