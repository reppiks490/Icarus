"""Loopback acceptance for the workbench on the native engine server."""
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from icarus_engine.icarus_ii import load_catalog
from icarus_engine.runtime import Journal, Portfolio
from icarus_engine.server import serve


class WorkbenchHttpTest(unittest.TestCase):
    def setUp(self):
        storage = tempfile.TemporaryDirectory()
        self.addCleanup(storage.cleanup)
        self.report = Path(storage.name) / "operator.json"
        env = patch.dict(os.environ, {"ICARUS_II_OPERATOR_REPORT": str(self.report), "ICARUS_FEED": "file"})
        env.start()
        self.addCleanup(env.stop)
        journal = Journal(":memory:")
        self.addCleanup(journal.close)
        self.server = serve(Portfolio(journal, storage.name), 0, token="workbench-test-owner", start=False)
        self.addCleanup(self.server.server_close)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: thread.join(timeout=10))
        self.addCleanup(self.server.shutdown)

    def request(self, path, *, token=None, method="GET", body=None):
        headers = {}
        if token:
            headers["Authorization"] = "Bearer " + token
        if body is not None:
            headers["Content-Type"] = "application/json"
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=20)
        try:
            connection.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers)
            response = connection.getresponse()
            return response.status, response.read().decode("utf-8"), dict(response.getheaders())
        finally:
            connection.close()

    def test_shared_page_serves_complete_catalog_and_uses_existing_subsystems_navigation(self):
        code, page, headers = self.request("/icarus-ii?from=cc4")
        self.assertEqual(code, 200)
        self.assertEqual(headers["Cache-Control"], "no-store")
        raw = page.split('type="application/json">', 1)[1].split("</script>", 1)[0]
        catalog = json.loads(raw)
        self.assertEqual((len(catalog["builds"]), len(catalog["integrations"])), (20, 50))
        self.assertFalse(any("check_observation" in build for build in catalog["builds"]))
        self.assertIn("/icarus-ii?from=", self.request("/subsystem-connections-ui.js")[1])
        self.assertEqual(self.request("/dashboards/cc4")[0], 200)

    def test_archived_checks_require_owner_and_match_revision_without_leaking_report(self):
        catalog = load_catalog()
        row = next(build for build in catalog["builds"] if build["id"] == "B03")
        ref = row["verification_ref"]
        report = {
            "observed_through": "2026-12-09T05:00:00Z",
            "repositories": {
                ref["repository"]: {
                    "coverage": "observed",
                    "open_prs": [{"number": ref["number"], "head": ref["head"], "status": "Checks passed",
                                  "private_note": "private-fixture-value"}],
                },
            },
        }
        self.report.write_text(json.dumps(report), encoding="utf-8")
        path = "/icarus-ii/operator-checks"
        self.assertEqual(self.request(path)[0], 401)
        code, viewer, _ = self.request("/admin/access/add", token="workbench-test-owner",
                                       method="POST", body={"label": "workbench-viewer"})
        self.assertEqual(code, 201)
        self.assertEqual(self.request(path, token=json.loads(viewer)["user"]["token"])[0], 403)
        code, payload, _ = self.request(path, token="workbench-test-owner")
        self.assertEqual(code, 200)
        self.assertNotIn("private-fixture-value", payload)
        self.assertIn({"build": "B03", "reference": ref, "result": "Checks passed",
                       "observed_through": "2026-12-09T05:00:00Z"}, json.loads(payload)["checks"])
        self.assertEqual(self.request(path + "?path=ignored", token="workbench-test-owner")[0], 400)
        self.assertEqual(json.loads(self.report.read_text(encoding="utf-8")), report)

    @unittest.skipUnless(os.environ.get("ICARUS_REQUIRE_WORKSPACE_BROWSER") == "1",
                         "required Chromium CI lane")
    def test_chromium_workbench_scope_controls_and_layout(self):
        from playwright.sync_api import expect, sync_playwright

        catalog = load_catalog()
        ref = next(row["verification_ref"] for row in catalog["builds"] if row["id"] == "B03")
        def write_report(head):
            self.report.write_text(json.dumps({
                "observed_through": "2026-12-09T05:00:00Z",
                "repositories": {ref["repository"]: {"coverage": "observed", "open_prs": [
                    {"number": ref["number"], "head": head, "status": "Checks passed"}
                ]}},
            }), encoding="utf-8")

        write_report(ref["head"])
        viewer_status, viewer, _ = self.request(
            "/admin/access/add", token="workbench-test-owner",
            method="POST", body={"label": "browser-viewer"},
        )
        self.assertEqual(viewer_status, 201)
        viewer_token = json.loads(viewer)["user"]["token"]
        origin = f"http://127.0.0.1:{self.server.server_port}"
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=os.environ["ICARUS_BROWSER_BINARY"])
            try:
                page = browser.new_page(viewport={"width": 390, "height": 844})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(origin + "/icarus-ii?from=cc4#B03")
                expect(page.get_by_role("heading", name="Arsenal Capability Directory")).to_be_visible()
                back = page.get_by_role("link", name="Dashboard")
                expect(back).to_have_attribute("href", "/dashboards/cc4#subsystems")
                button = page.get_by_role("button", name="Load archived checks")
                button.click()
                expect(page.get_by_text("Owner access required.")).to_be_visible()
                page.evaluate("(token) => localStorage.setItem('icarus-engine-token', token)", viewer_token)
                with page.expect_response(lambda response: response.url.endswith("/operator-checks")) as denied:
                    button.click()
                self.assertEqual(denied.value.status, 403)
                expect(page.get_by_text("Owner access required.")).to_be_visible()

                page.evaluate("localStorage.setItem('icarus-engine-token', 'workbench-test-owner')")
                button.click()
                passed = page.get_by_text("Checks passed", exact=False)
                expect(passed).to_be_visible()

                write_report("0" * 40)
                button.click()
                expect(page.get_by_text("Report references a different PR head", exact=False)).to_be_visible()
                expect(passed).to_have_count(0)

                for broken_report in (None, "{"):
                    if broken_report is None:
                        self.report.unlink()
                    else:
                        self.report.write_text(broken_report, encoding="utf-8")
                    button.click()
                    expect(page.get_by_text("Archived checks unavailable.")).to_be_visible()
                    expect(page.get_by_role("heading", name="Arsenal Capability Directory")).to_be_visible()
                    expect(passed).to_have_count(0)
                    expect(button).to_be_enabled()

                write_report(ref["head"])
                button.click()
                expect(passed).to_be_visible()
                for width in (320, 390, 1280):
                    page.set_viewport_size({"width": width, "height": 844})
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.evaluate("""() => {
                    localStorage.removeItem('icarus-engine-token');
                    window.dispatchEvent(new StorageEvent('storage', {key: 'icarus-engine-token'}));
                }""")
                expect(page.get_by_text("Checks passed", exact=False)).to_have_count(0)
                page.get_by_role("searchbox").fill("I50")
                expect(page.get_by_role("heading", name="Paper-runtime recovery rehearsal")).to_be_visible()
                self.assertEqual(errors, [])
            finally:
                browser.close()

    def test_broken_archive_keeps_catalog_available(self):
        path = "/icarus-ii/operator-checks"
        self.assertEqual(self.request(path, token="workbench-test-owner")[0], 503)
        self.report.write_text("{", encoding="utf-8")
        self.assertEqual(self.request(path, token="workbench-test-owner")[0], 503)
        self.assertEqual(self.request("/icarus-ii")[0], 200)


if __name__ == "__main__":
    unittest.main()
