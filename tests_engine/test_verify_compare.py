"""Regression coverage for the offline Verify receipt comparison."""

from pathlib import Path
import tempfile
import unittest

from icarus_engine.verify import SCHEMA, _executed_from_junit, digest_of
from icarus_engine.verify_compare import compare, coverage


ROUTES = ["tests_engine/test_alpha.py", "tests_engine/test_beta.py"]


def receipt(cases, **overrides):
    with tempfile.TemporaryDirectory() as folder:
        xml = Path(folder) / "junit.xml"
        xml.write_text(f"<testsuite>{cases}</testsuite>", encoding="utf-8")
        result = {
            "schema": SCHEMA,
            "chunk": "engine",
            "platform": "Linux-aarch64",
            "python": "3.11.9",
            "commit": "a" * 40,
            "dirty": False,
            "status": "passed",
            "files": ROUTES,
            "executed": _executed_from_junit(xml, ROUTES),
            **overrides,
        }
    result["digest"] = digest_of(result)
    return result


ALPHA = '<testcase classname="tests_engine.test_alpha" name="test_a"/>'
BETA = '<testcase classname="tests_engine.test_beta" name="test_b"/>'


class VerifyComparisonTests(unittest.TestCase):
    def test_missing_file_is_visible_even_with_passed_status(self):
        result = compare(receipt(ALPHA + BETA), receipt(ALPHA, commit="b" * 40))
        self.assertTrue(result["baseline"]["coverage"]["complete"])
        self.assertFalse(result["candidate"]["coverage"]["complete"])
        self.assertEqual(result["candidate"]["coverage"]["missing"], ROUTES[1:])
        self.assertEqual(result["delta"]["no_longer_covered"], ROUTES[1:])
        self.assertEqual(result["candidate"]["source"]["commit"], "b" * 40)

    def test_skipped_only_and_failed_execution_have_different_coverage(self):
        skipped = '<testcase classname="tests_engine.test_beta"><skipped/></testcase>'
        failed = '<testcase classname="tests_engine.test_beta"><failure/></testcase>'
        self.assertEqual(coverage(receipt(ALPHA + skipped))["coverage"]["skipped_only"], ROUTES[1:])
        row = coverage(receipt(ALPHA + failed, status="failed"))
        self.assertTrue(row["coverage"]["complete"])
        self.assertEqual(row["source"]["status"], "failed")

    def test_platform_python_and_dirty_tree_do_not_produce_cross_cohort_delta(self):
        result = compare(receipt(ALPHA), receipt(ALPHA + BETA, platform="Windows-AMD64",
                                                 python="3.12.3", dirty=True))
        self.assertEqual(result["cohort_differences"], ["platform", "python", "dirty_working_tree"])
        self.assertIsNone(result["delta"])

    def test_missing_junit_cannot_be_full_coverage(self):
        row = coverage(receipt("", executed=None))["coverage"]
        self.assertEqual(row["missing"], ROUTES)
        self.assertFalse(row["complete"])
        self.assertFalse(row["junit_available"])

    def test_failed_command_without_junit_retains_only_the_routing_delta(self):
        prior = receipt(ALPHA + BETA)
        failed = receipt("", files=ROUTES[:1], status="timeout", executed=None)
        result = compare(prior, failed)
        self.assertEqual(result["delta"]["no_longer_routed"], ROUTES[1:])
        self.assertIsNone(result["delta"]["newly_covered"])
        self.assertIsNone(result["delta"]["no_longer_covered"])
        self.assertFalse(result["candidate"]["coverage"]["junit_available"])
        self.assertEqual(result["candidate"]["source"]["status"], "timeout")

    def test_uncorrelated_modified_and_internally_wrong_receipts_are_rejected(self):
        evidence = receipt(ALPHA)
        evidence["platform"] = "Windows-AMD64"
        with self.assertRaisesRegex(ValueError, "digest"):
            coverage(evidence)
        evidence["executed"]["passed"] = 2
        evidence["digest"] = digest_of(evidence)
        with self.assertRaisesRegex(ValueError, "counts"):
            coverage(evidence)


if __name__ == "__main__":
    unittest.main()
