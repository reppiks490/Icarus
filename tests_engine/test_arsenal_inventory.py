import unittest

from tools.arsenal_inventory import audit


INVENTORY = """ORIGINAL MASTER LIST — ALL CATEGORIES
- REA (Reverse Engineer Anything)
- GitHub
PLUGINS — HISTORICAL PC SNAPSHOT
"display_name","historical_installed","historical_enabled"
"GitHub","True","True"
CONNECTORS — REGISTERED NAMESPACES
"namespace","declared_operation_count"
"Remote_Desktop_Commander","8"
REGISTERED SKILLS — INDIVIDUAL NAMES
research-suite (1)
  - peer-review
WINDOWS SKILL ROOTS
""".encode()


class ArsenalInventoryTests(unittest.TestCase):
    def test_catalog_presence_does_not_grant_a_current_route(self):
        result = audit(INVENTORY, ["GitHub", "REA", "Remote Desktop Commander"], [])
        self.assertEqual(result["counts"], {"master": 2, "plugins": 1, "connectors": 1,
                                           "skills": 1, "declared_connector_operations": 8})
        github, rea, desktop = result["selected_routes"]
        self.assertEqual(github["historical_matches"]["plugins"][0]["historical_enabled"], "True")
        self.assertEqual(len(rea["historical_matches"]["master"]), 1)
        self.assertEqual(len(desktop["historical_matches"]["connectors"]), 1)
        self.assertTrue(all(row["current_observation"] is None for row in (github, rea, desktop)))

    def test_observation_is_attached_with_its_explicit_scope(self):
        desktop = {"name": "Remote_Desktop_Commander", "state": "blocked", "route": "list_devices",
                   "scope": "devices", "result": "No connected devices"}
        result = audit(INVENTORY, ["Remote Desktop Commander"], [desktop])
        self.assertEqual(result["selected_routes"][0]["current_observation"], desktop)
        with self.assertRaisesRegex(ValueError, "repeated observation"):
            audit(INVENTORY, ["Remote Desktop Commander"], [desktop, desktop])

    def test_incomplete_inventory_and_unsubstantiated_observation_fail(self):
        with self.assertRaisesRegex(ValueError, "missing inventory section"):
            audit(INVENTORY.split(b"WINDOWS")[0], [], [])
        with self.assertRaisesRegex(ValueError, "requires name, state, route, scope and result"):
            audit(INVENTORY, ["REA"], [{"name": "REA", "state": "used"}])


if __name__ == "__main__":
    unittest.main()
