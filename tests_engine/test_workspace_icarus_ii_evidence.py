"""Acceptance for immutable contract evidence in the native and offline workbench."""
import json
import shutil
import subprocess
import unittest

from icarus_engine.icarus_ii import load_catalog, render_workbench, validate_catalog


class ContractEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.catalog = load_catalog()
        self.contracts = {row["id"]: row for row in self.catalog["integrations"]}

    def test_every_contract_has_an_explicit_evidence_state(self):
        self.assertEqual(len(self.contracts), 50)
        self.assertTrue(all(row["delivery"] for row in self.contracts.values()))
        authority = self.contracts["I24"]
        self.assertEqual(authority["delivery"], {"status": "blueprint"})
        self.assertEqual(self.contracts["I27"]["delivery"]["status"], "merged")
        self.assertEqual(self.contracts["I27"]["stage"], "planned")

    def test_partial_delivery_manifest_is_rejected(self):
        del self.contracts["I50"]["delivery"]
        with self.assertRaisesRegex(ValueError, "I50: invalid delivery evidence"):
            validate_catalog(self.catalog)

    def test_entire_legacy_catalog_without_manifest_remains_readable(self):
        for row in self.contracts.values():
            del row["delivery"]
        validate_catalog(self.catalog)

    def test_merged_evidence_requires_a_commit_and_test_path(self):
        row = self.contracts["I27"]["delivery"]
        for field, invalid in (("landed", None), ("test", "../private.py"),
                               ("repository", "https://github.com/reppiks490/Icarus"),
                               ("validation", ["offline-fixture"]),
                               ("number", True)):
            with self.subTest(field=field):
                original = row[field]
                row[field] = invalid
                with self.assertRaisesRegex(ValueError, "I27:"):
                    validate_catalog(self.catalog)
                row[field] = original

    @unittest.skipUnless(shutil.which("node"), "Node is required for the offline DOM check")
    def test_offline_workbench_filters_and_links_revision_bound_evidence(self):
        html = render_workbench(self.catalog)
        code = html.split("<script>")[1].split("</script>")[0]
        row = self.contracts["I27"]["delivery"]
        expected = f'https://github.com/{row["repository"]}/blob/{row["head"]}/{row["test"]}'
        result = subprocess.run(
            ["node", "-e", r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const {catalog, script, expected} = JSON.parse(fs.readFileSync(0, "utf8"));
class Element {
  constructor() { this.children = []; this.events = {}; this.value = ""; }
  append(...children) { this.children.push(...children); }
  replaceChildren() { this.children.length = 0; }
  setAttribute() {}
  addEventListener(event, handler) { this.events[event] = handler; }
}
const nodes = new Map();
const document = {
  createElement: () => new Element(),
  getElementById(id) {
    if (!nodes.has(id)) nodes.set(id, new Element());
    return nodes.get(id);
  }
};
const get = document.getElementById;
get("delivery").value = "all";
get("catalog-data").textContent = JSON.stringify(catalog);
vm.runInNewContext(script, {document, location: {hash: "#B11", pathname: "/offline", protocol: "file:"}});
function flatten(node) { return [node, ...node.children.flatMap(flatten)]; }
function detailHas(predicate) { return flatten(get("detail")).some(predicate); }
assert(detailHas(node => node.href === expected));
assert(detailHas(node => node.textContent === "Merged evidence"));
get("delivery").value = "blueprint";
get("delivery").events.change();
assert(!detailHas(node => node.href === expected));
assert(detailHas(node => node.textContent === "Blueprint only"));
get("search").value = "I27";
get("search").events.input();
assert(detailHas(node => node.textContent === "No matching builds"));
get("delivery").value = "merged";
get("delivery").events.change();
assert(detailHas(node => node.href === expected));
"""], input=json.dumps({"catalog": self.catalog, "script": code, "expected": expected}),
            capture_output=True, text=True, check=False, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
