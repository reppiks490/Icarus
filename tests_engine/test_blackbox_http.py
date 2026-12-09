"""Native HTTP and browser controls for the read-only Blackbox observatory."""
import json
import os
import re
import shutil
import pytest
from tests_engine.test_workspace_api import workspace_http  # noqa: F401

API = "/api/blackbox-research"

def test_owner_read_only_research_route(workspace_http):
    _, _, request = workspace_http
    assert request(API, token=None)[0] == 401
    code, viewer, _ = request("/admin/access/add", body={"label":"Blackbox test viewer"})
    assert code == 201
    assert request(API, token=viewer["user"]["token"])[0] == 403
    code, payload, _ = request(API)
    assert code == 200
    assert payload["status"] == "AVAILABLE"
    assert payload["research_active"] is False
    assert payload["execution_authorized"] is False
    assert payload["production_decision_authorized"] is False
    assert payload["experiment"]["evidence_grade"] == "SYNTHETIC_FIXTURE"
    assert request(API+"?path=private")[0] == 400
    assert request(API, body={"activate":True})[0] == 405
    assert request(API)[1] == payload

def test_native_dashboard_navigation_and_resources(workspace_http):
    _, _, request = workspace_http
    for path in ("/", "/dashboards/cc1", "/dashboards/cc4"):
        code, body, _ = request(path, raw=True)
        assert code == 200 and 'href="/blackbox"' in body
    code, page, headers = request("/blackbox", raw=True)
    assert code == 200 and "Blackbox" in page and "/blackbox-ui.js" in page
    assert headers["X-Content-Type-Options"] == "nosniff"
    code, js, _ = request("/blackbox-ui.js", raw=True)
    assert code == 200 and API in js

def test_browser_blackbox_real_receipt_and_mobile(workspace_http):
    pw = pytest.importorskip("playwright.sync_api")
    server, _, _ = workspace_http
    base = f"http://127.0.0.1:{server.server_port}"
    with pw.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, executable_path=os.environ.get("ICARUS_BROWSER_BINARY") or shutil.which("chromium"))
        try:
            page = browser.new_page(viewport={"width":390,"height":844})
            errors, writes = [], []
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.on("request",lambda r:writes.append(r.method) if r.method!="GET" else None)
            page.route("**/*",lambda route:route.continue_() if route.request.url.startswith(base+"/") else route.abort())
            page.add_init_script("localStorage.setItem('icarus-engine-token','api-owner')")
            page.goto(base+"/blackbox",wait_until="domcontentloaded")
            pw.expect(page.locator("#bb-status")).to_have_text(re.compile(r"^AVAILABLE\b"),timeout=10000)
            assert "Synthetic fixture" in page.locator("#bb-grade").inner_text()
            assert "167" in page.locator("#bb-rios").inner_text()
            assert "0 / 15" in page.locator("#bb-oracle").inner_text()
            assert page.locator("#bb-domains tr").count() == 3
            assert page.locator("#bb-geometry tr").count() == 3
            assert "AMBIGUOUS" in page.locator("#bb-geometry").inner_text()
            assert "REVIEW_REQUIRED" in page.locator("#bb-proposal").inner_text()
            assert "REJECTED" in page.locator("#bb-rios-audit").inner_text()
            assert "AMBIGUOUS" in page.locator("#bb-horizon-paired").inner_text()
            assert "UNKNOWN_WORLD" in page.locator("#bb-horizon-veto").inner_text()
            assert "3 scored / 5 issued" in page.locator("#bb-horizon-calibration").inner_text()
            assert "0 to 1/5" in page.locator("#bb-horizon-coverage").inner_text()
            assert page.locator("#bb-horizon-forecasts tr").count()==5
            assert "12 nominal cases / 5 structural families" in page.locator("#bb-horizon-families").inner_text()
            assert "latent bounds 0 to 2/5" in page.locator("#bb-horizon-advantage").inner_text()
            assert "RESEARCH_ONLY" in page.locator("#bb-horizon-adoption").inner_text()
            assert page.locator("#bb-horizon-family-members p").count()==5
            assert "QUALIFIED" in page.locator("#bb-science-anchor").inner_text()
            assert "CONFLICT" in page.locator("#bb-science-conflict").inner_text()
            assert "4 claims / 4 root families / 2 overlap groups" in page.locator("#bb-science-independence").inner_text()
            assert page.locator("#bb-science-paths tr").count()==3
            assert "Unknown" in page.locator("#bb-science-paths").inner_text()
            assert page.evaluate("() => document.documentElement.scrollWidth<=innerWidth")
            assert not errors and not writes
            page.evaluate("() => localStorage.removeItem('icarus-engine-token')")
            page.locator("#bb-refresh").click()
            pw.expect(page.locator("#bb-status")).to_have_text(re.compile(r"^UNAVAILABLE\b"),timeout=10000)
            assert not page.locator("#bb-domains tr").count()
            assert not page.locator("#bb-science-paths tr").count()
            assert "Unavailable" in page.locator("#bb-science-receipt").inner_text()
        finally:
            browser.close()
