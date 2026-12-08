"""Exercise the pinned Oracle export and the composed Blackbox/Horizon dashboard."""

import os
import re
import shutil

import pytest

from icarus_engine.oracle_benchmark_receipt import DIGEST, PACKAGED, oracle_benchmark_snapshot
from tests_engine.test_workspace_api import workspace_http  # noqa: F401


def test_oracle_export_pin_and_windows_checkout(tmp_path):
    artifact = tmp_path / "aggregate.json"
    artifact.write_bytes(PACKAGED.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    result = oracle_benchmark_snapshot(artifact)
    assert result["sha256"] == DIGEST
    assert result["receipt"]["policies"]["ON"]["combined"]["mae"] == 107.46875
    assert len(result["receipt"]["target_dates"]) == 8
    assert result["receipt"]["missing_dates"] == []
    artifact.write_bytes(artifact.read_bytes().replace(b"107.46875", b"107.46876"))
    assert oracle_benchmark_snapshot(artifact) == {"status": "UNAVAILABLE", "receipt": None}
    assert oracle_benchmark_snapshot(tmp_path / "absent")["receipt"] is None


def test_atlas_resources_and_owner_snapshot(workspace_http):
    _, _, request = workspace_http
    assert request("/api/blackbox-research")[1]["oracle_benchmark"] == oracle_benchmark_snapshot()
    for path, mime in [("/blackbox-atlas.css", "text/css"), ("/blackbox-atlas.js", "text/javascript")]:
        status, _, headers = request(path, raw=True)
        assert status == 200 and mime in headers["Content-Type"]
        assert request(path + "?path=x")[0] == 400
    for path in ["/", *[f"/dashboards/cc{i}" for i in range(1, 5)]]:
        assert 'href="/blackbox#oracle-benchmark"' in request(path, raw=True)[1]


def test_atlas_case_family_oracle_and_session_boundary(workspace_http):
    pw = pytest.importorskip("playwright.sync_api")
    server, _, request = workspace_http
    base = f"http://127.0.0.1:{server.server_port}"
    payload = request("/api/blackbox-research")[1]
    with pw.sync_playwright() as runtime:
        browser = runtime.chromium.launch(
            executable_path=os.environ.get("ICARUS_BROWSER_BINARY") or shutil.which("chromium"),
            headless=True,
        )
        try:
            context = browser.new_context(viewport={"width": 1440, "height": 1000})
            page = context.new_page()
            errors, writes = [], []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda req: writes.append(req.method) if req.method != "GET" else None)
            page.route("**/*", lambda route: route.continue_()
                       if route.request.url.startswith(base + "/") else route.abort())
            page.add_init_script("localStorage.setItem('icarus-engine-token','api-owner');"
                                 "sessionStorage.setItem('icarus-intro-seen','1')")
            page.goto(base + "/dashboards/cc2", wait_until="domcontentloaded")
            menu = page.locator(".research-directory summary")
            menu.click()
            menu.press("Escape")
            assert not page.locator(".research-directory").evaluate("el => el.open")
            menu.click()
            page.get_by_role("link", name="Compare transfer cases").click()
            assert page.url.endswith("/blackbox#transfer")
            pw.expect(page.locator("#atlas-workspace")).to_have_attribute("href", "/dashboards/cc2")
            pw.expect(page.locator("#bb-status")).to_have_text(re.compile("^AVAILABLE"))
            writes.clear()
            expect = pw.expect
            expect(page.locator("#atlas-case-count")).to_have_text("12")
            expect(page.locator("#atlas-family-count")).to_have_text("5")
            expect(page.locator("#atlas-bench-count")).to_have_text("8 / 8")
            expect(page.locator("#atlas-oracle-count")).to_have_text("0 / 15")
            expect(page.locator("#atlas-balance")).to_contain_text("9 correct · 2 incorrect · 1 abstained")
            page.select_option("#atlas-weight", "family")
            expect(page.locator("#atlas-balance")).to_contain_text("3 correct · 1 incorrect · 1 abstained")
            expect(page.locator("#atlas-balance")).to_contain_text("2 correct · 2 incorrect · 1 abstained")

            page.select_option("#atlas-subsystem", "Adaptive Brain")
            expect(page.locator("#atlas-methods li")).to_have_count(2)
            expect(page.locator("#atlas-methods .destination")).to_have_attribute("href", "/#brain")
            page.select_option("#atlas-subsystem", "RIOS")
            expect(page.locator("#atlas-methods li")).to_have_text("Scenario regret")
            expect(page.locator("#atlas-methods .destination")).to_have_attribute("href", "#rios")

            # Join on case identity, even if the rival rows arrive in another order.
            for domain in payload["experiment"]["domains"]:
                domain["rival"]["results"].reverse()
            page.route("**/api/blackbox-research", lambda route: route.fulfill(json=payload))
            page.locator("#bb-refresh").click()
            expect(page.locator("#atlas-case-count")).to_have_text("12")
            page.select_option("#atlas-domain", "provider_latency")
            page.select_option("#atlas-filter", "disagree")
            expect(page.locator("#atlas-matches")).to_have_text("1 of 12 cases")
            expect(page.locator("#atlas-detail h3")).to_have_text("provider_latency:2")
            expect(page.locator("#atlas-detail .method").last).to_contain_text("incorrect")
            page.get_by_role("button", name="worker_resource:2", exact=True).click()
            expect(page.locator("#atlas-detail h3")).to_have_text("worker_resource:2")
            expect(page.locator("#atlas-matches")).to_have_text("12 of 12 cases")

            page.locator(".case-permalink").click()
            assert page.url.endswith("#case=worker_resource%3A2")
            page.reload()
            expect(page.locator("#atlas-detail h3")).to_have_text("worker_resource:2")
            page.select_option("#atlas-filter", "abstained")
            page.select_option("#atlas-domain", "provider_latency")
            expect(page.locator("#atlas-detail")).to_contain_text("No matching cases")
            expect(page.locator("#atlas-balance")).to_contain_text("No cases match")
            expect(page.locator("#atlas-bars .policy-row")).to_have_count(4)
            page.select_option("#atlas-side", "low")
            expected = payload["oracle_benchmark"]["receipt"]["policies"]["ON"]["low"]
            row = page.locator(".policy-row").filter(has=page.get_by_text("ON", exact=True))
            expect(row).to_contain_text(str(expected["mae"]) + " pts")
            expect(row).to_contain_text("0 / 8 within 4 pts")

            for width in (320, 390, 768, 1440):
                page.set_viewport_size({"width": width, "height": 850})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            payload["horizon"]["receipt"]["source_transfer"]["parent_receipt_id"] = "other"
            payload["oracle_benchmark"] = {"status": "UNAVAILABLE", "receipt": None}
            page.locator("#bb-refresh").click()
            expect(page.locator("#bb-horizon-status")).to_contain_text("UNAVAILABLE")
            expect(page.locator("#atlas-detail")).to_contain_text("Structural family unavailable")
            expect(page.locator("#atlas-family-count")).to_have_text("—")
            expect(page.locator("#atlas-subsystem")).to_be_disabled()
            expect(page.locator("#atlas-methods a")).to_have_count(0)
            expect(page.locator("#atlas-side")).to_be_disabled()
            expect(page.locator("#atlas-bars")).to_be_empty()
            expect(page.locator("#atlas-case-count")).to_have_text("12")

            # A storage clear from another same-origin tab must erase every cached view.
            peer = page.context.new_page()
            peer.goto(base + "/blackbox")
            peer.evaluate("localStorage.clear()")
            expect(page.locator("#bb-status")).to_contain_text("UNAVAILABLE")
            expect(page.locator("#atlas-list")).to_be_empty()
            expect(page.locator("#atlas-case-count")).to_have_text("—")
            expect(page.locator("#atlas-weight")).to_be_disabled()
            assert not writes and not errors
        finally:
            browser.close()
