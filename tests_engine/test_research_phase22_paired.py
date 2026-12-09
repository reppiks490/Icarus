import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from icarus_engine import phase22_paired as paired


def exported(details, missing):
    return {"status": "retrospective_aggregate_falsification",
            "scored_dates": [row["date"] for row in details],
            "missing_dates": missing, "details": details}


class Phase22PairedTests(unittest.TestCase):
    def setUp(self):
        self.dates = list(paired.ROW_PINS)
        self.row = {"date": self.dates[0], "actual": [100, 90],
                    "predictions": {"ON": [104, 95], "PRIOR": [105, 94]}}
        self.partial = exported([self.row], self.dates[1:])

    def test_all_missing_has_full_population_and_unknown_error(self):
        result = paired.compare(exported([], self.dates))
        bounds = result["paired_correctness_advantage"]
        self.assertEqual((bounds["population"], bounds["paired"], bounds["incomplete"]), (16, 0, 16))
        self.assertEqual((bounds["lower"], bounds["upper"]), ("-1", "1"))
        self.assertEqual(result["observed_mae_points"], {"ON": None, "PRIOR": None})
        self.assertFalse(result["forecast_issue_time_authenticated"])

    def test_partial_cohort_keeps_missing_denominator_and_inclusive_threshold(self):
        with patch.dict(paired.ROW_PINS, {self.dates[0]: paired.digest(self.row)}):
            result = paired.compare(self.partial)
        outcomes = result["rows_id_candidate_rival"]
        self.assertEqual(outcomes[:2], [[self.dates[0]+"-high", 1, 0], [self.dates[0]+"-low", 0, 1]])
        self.assertTrue(all(row[1:] == [None, None] for row in outcomes[2:]))
        self.assertEqual(result["observed_mae_points"], {"ON": "9/2", "PRIOR": "9/2"})
        bounds = result["paired_correctness_advantage"]
        self.assertEqual((bounds["lower"], bounds["upper"]), ("-7/8", "7/8"))

    def test_modified_scored_row_rejected_even_with_consistent_coverage(self):
        with self.assertRaisesRegex(ValueError, "differs from the pinned"):
            paired.compare(self.partial)

    def test_duplicate_detail_cannot_replace_another_scored_date(self):
        report = exported([self.row, self.row], self.dates[2:])
        report["scored_dates"] = self.dates[:2]
        with patch.dict(paired.ROW_PINS, {self.dates[0]: paired.digest(self.row)}):
            with self.assertRaisesRegex(ValueError, "duplicate detail"):
                paired.compare(report)

    def test_coverage_partition_must_be_complete_and_unambiguous(self):
        for scored, missing in (([], []), ([self.dates[0]], self.dates),
                                ([], self.dates + [self.dates[0]]),
                                ([], self.dates + ["unregistered"])):
            with self.subTest(scored=scored, missing=missing):
                with self.assertRaises(ValueError):
                    paired.compare({"status": "retrospective_aggregate_falsification",
                                    "scored_dates": scored, "missing_dates": missing, "details": []})

    def test_cli_enforces_input_size_and_returns_valid_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "benchmark.json"
            argv = [sys.executable, "-m", "icarus_engine.phase22_paired", str(path)]
            path.write_text(json.dumps(exported([], self.dates)), encoding="utf-8")
            run = subprocess.run(argv, capture_output=True, check=True)
            self.assertEqual(json.loads(run.stdout)["missing_dates"], self.dates)
            path.write_bytes(b" " * 65_537)
            run = subprocess.run(argv, capture_output=True)
            self.assertEqual(run.returncode, 1)
            self.assertIn(b"64 KiB", run.stderr)
