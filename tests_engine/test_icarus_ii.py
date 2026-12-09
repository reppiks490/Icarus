import copy
import json
import tempfile
import unittest
from pathlib import Path

from icarus_engine.icarus_ii import attach_operator_evidence, load_catalog, render_workbench, validate_catalog


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.catalog = load_catalog()

    def test_packaged_catalog_has_twenty_builds_and_fifty_integration_contracts(self):
        self.assertEqual(len(self.catalog["builds"]), 20)
        self.assertEqual(len(self.catalog["integrations"]), 50)
        self.assertEqual(self.catalog["builds"][0]["stage"], "prototype")

    def test_unknown_and_circular_dependencies_are_refused(self):
        for predecessor, message in (("B21", "unknown prerequisite"), ("B02", "cycle")):
            with self.subTest(predecessor=predecessor):
                catalog = copy.deepcopy(self.catalog)
                catalog["builds"][0]["requires"] = [predecessor]
                with self.assertRaisesRegex(ValueError, message):
                    validate_catalog(catalog)

    def test_wrong_build_identity_and_duplicate_integration_are_refused(self):
        self.catalog["integrations"][0]["build"] = "B00"
        with self.assertRaisesRegex(ValueError, "unknown build"):
            validate_catalog(self.catalog)
        self.catalog["integrations"][0] = self.catalog["integrations"][1]
        with self.assertRaisesRegex(ValueError, "repeated catalog ID"):
            validate_catalog(self.catalog)

    def test_verified_requires_evidence_and_invalid_stage_type_is_refused(self):
        self.catalog["builds"][0]["stage"] = "verified"
        with self.assertRaisesRegex(ValueError, "evidence must contain text"):
            validate_catalog(self.catalog)
        self.catalog["builds"][0]["stage"] = []
        with self.assertRaisesRegex(ValueError, "stage must contain text"):
            validate_catalog(self.catalog)

    def test_duplicate_members_in_json_are_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "catalog.json"
            path.write_text(json.dumps(self.catalog).replace('"schema": 1', '"schema": 1, "schema": 1'))
            with self.assertRaisesRegex(ValueError, "duplicate catalog key schema"):
                load_catalog(path)

    def test_export_embeds_catalog_as_data(self):
        self.catalog["builds"][0]["title"] += " </script>"
        html = render_workbench(self.catalog)
        serialized = html.split('type="application/json">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(serialized), self.catalog)

    def test_operator_checks_bind_to_exact_head_and_never_advance_stage(self):
        build = self.catalog["builds"][1]
        build["verification_ref"] = {"repository": "reppiks490/Icarus", "number": 10, "head": "a" * 40}
        row = {"number": 10, "head": "a" * 40, "status": "Checks passed"}
        repository = {"coverage": "observed", "open_prs": [row]}
        report = {"observed_through": "2026-12-09T06:00:00Z", "repositories": {"reppiks490/Icarus": repository}}
        for state, expected in (("exact", "Checks passed"), ("changed", "Report references a different PR head"),
                                ("duplicate", "PR not uniquely observed"), ("missing", "Repository coverage unavailable")):
            with self.subTest(state=state):
                if state == "changed":
                    row["head"] = "b" * 40
                if state == "duplicate":
                    repository["open_prs"].append(row)
                if state == "missing":
                    repository["coverage"] = "unknown"
                output = attach_operator_evidence(self.catalog, report)["builds"][1]
                self.assertEqual(output["check_observation"]["result"], expected)
                self.assertEqual(output["stage"], "planned")
        self.assertNotIn("check_observation", build)


if __name__ == "__main__":
    unittest.main()
