"""Offline workspace inheritance against the actual strategy-input resolver."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from icarus_engine.workspace_config import WorkspaceRevisionConflict
from icarus_engine.workspace_preview import compare_inputs


class WorkspacePreviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.base = {"id": "destination", "assets": ["NQ"], "chart": {}, "inputs": {},
                     "config_revision": 4}
        self.candidate = dict(self.base, id="proposal")
        self.current = dict(self.base, config_revision=5)
        (self.root / "inputs.json").write_text('{"use_cycle": false, "conf_min_votes": 0}',
                                               encoding="utf-8")

    def compare(self, **kw):
        result = compare_inputs(self.base, self.candidate, self.current, symbol="NQ",
                                context=self.root, expected_revision=kw.get("expected_revision", 5))
        return result, {r["input"]: r for r in result["fields"]}

    def test_explicit_false_and_zero_survive_even_when_equal_to_inherited_values(self):
        self.candidate["asset_overrides"] = {"NQ": {"inputs": {"use_cycle": False, "conf_min_votes": 0}}}
        snapshots = copy.deepcopy((self.base, self.candidate, self.current))
        before = {p.name: p.read_bytes() for p in self.root.iterdir()}
        result, rows = self.compare()
        for key, value in (("use_cycle", False), ("conf_min_votes", 0)):
            with self.subTest(key=key):
                self.assertEqual(rows[key]["base"], {"value": value, "origin": "inherited"})
                self.assertEqual(rows[key]["candidate"], {"value": value, "origin": "asset"})
                self.assertIs(type(rows[key]["candidate"]["value"]), type(value))
                self.assertEqual(rows[key]["status"], "candidate_only")
        self.assertEqual(result["conflicts"], [])
        self.assertEqual((self.base, self.candidate, self.current), snapshots)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.root.iterdir()})
        self.assertEqual(result, self.compare()[0])

    def test_workspace_and_asset_precedence_and_independent_changes(self):
        self.candidate["inputs"] = {"conf_min_votes": 1}
        self.candidate["asset_overrides"] = {"NQ": {"inputs": {"conf_min_votes": 2}}}
        self.current["inputs"] = {"conf_min_votes": 3, "use_cycle": True}
        result, rows = self.compare()
        self.assertEqual(result["conflicts"], ["conf_min_votes"])
        self.assertEqual(rows["conf_min_votes"]["candidate"], {"value": 2, "origin": "asset"})
        self.assertEqual(rows["conf_min_votes"]["destination"], {"value": 3, "origin": "workspace"})
        self.assertEqual(rows["use_cycle"]["status"], "destination_only")
        self.current["asset_overrides"] = copy.deepcopy(self.candidate["asset_overrides"])
        self.assertEqual(self.compare()[1]["conf_min_votes"]["status"], "converged")

    def test_revision_mismatch_and_divergent_content_at_same_revision(self):
        with self.assertRaisesRegex(WorkspaceRevisionConflict, "stale"):
            self.compare(expected_revision=4)
        self.current.update(config_revision=4, inputs={"conf_min_votes": 2})
        with self.assertRaisesRegex(WorkspaceRevisionConflict, "conflicting snapshots"):
            self.compare(expected_revision=4)

    def test_invalid_typed_value_and_missing_explicit_preset_are_rejected(self):
        self.candidate["inputs"] = {"use_cycle": 0}
        with self.assertRaisesRegex(ValueError, "expected true/false"):
            self.compare()
        self.candidate["inputs"] = {}
        self.candidate["asset_overrides"] = {"NQ": {"preset": "missing"}}
        with self.assertRaisesRegex(ValueError, "not found"):
            self.compare()

    def test_named_preset_from_detached_context_supplies_inherited_value(self):
        (self.root / "presets").mkdir()
        (self.root / "presets" / "paper.json").write_text(json.dumps({"arm_bars": 0}), encoding="utf-8")
        self.candidate["asset_overrides"] = {"NQ": {"preset": "paper"}}
        result, rows = self.compare()
        self.assertEqual(rows["arm_bars"]["candidate"], {"value": 0, "origin": "inherited"})
        self.assertIn("preset:paper (1)", result["snapshots"]["candidate"]["resolution_trace"])
