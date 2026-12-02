"""Real Chromium check: the companion renders and reacts to fabric events."""
from __future__ import annotations

import os
import shutil
from datetime import datetime, timezone

import pytest

from icarus_engine.intelligence_fabric import IntelligenceEvent, IntelligenceFabric
from tests_engine.test_workspace_api import workspace_http  # noqa: F401


def _fabric_event(**overrides):
    stamp = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    values = dict(
        event_type="anomaly",
        source="agent:browser-check",
        source_kind="agent",
        channel="pepe-test",
        thread_key="pepe:browser",
        title="browser anomaly",
        body="browser anomaly body",
        observed_at=stamp,
        received_at=stamp,
    )
    values.update(overrides)
    return IntelligenceEvent(**values)


def test_companion_renders_pixels_and_links_to_the_fabric(workspace_http, tmp_path, monkeypatch):
    playwright = pytest.importorskip("playwright.sync_api")
    database = tmp_path / "fabric.db"
    with IntelligenceFabric(str(database)) as fabric:
        fabric.publish(_fabric_event())
    monkeypatch.setenv("ICARUS_FABRIC_DB", str(database))

    server, _, _ = workspace_http
    base = "http://127.0.0.1:%d" % server.server_port
    with playwright.sync_playwright() as runtime:
        try:
            browser = runtime.chromium.launch(
                headless=True,
                executable_path=os.environ.get("ICARUS_BROWSER_BINARY") or shutil.which("chromium"),
            )
        except playwright.Error as error:
            if os.environ.get("ICARUS_REQUIRE_WORKSPACE_BROWSER") == "1":
                raise
            pytest.skip("optional Chromium unavailable: " + str(error).splitlines()[0])
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.add_init_script(
                "localStorage.setItem('icarus-engine-token','api-owner');"
                "localStorage.setItem('icarus-pepe-linked','0');"
                "sessionStorage.setItem('icarus-intro-seen','1');"
            )
            page.goto(base + "/", wait_until="load")
            page.evaluate("async()=>{await dashboardReady}")

            panel = page.locator(".icarus-pepe")
            assert panel.count() == 1, "companion panel did not mount on the main dashboard"
            assert panel.get_attribute("data-dormant") == "1", "companion must start dormant"

            # Dormant by default: no companion traffic before the owner links it.
            requests = []
            page.on("request", lambda request: requests.append(request.url))
            page.wait_for_timeout(300)
            assert not [url for url in requests if "pepe-ascension" in url], requests

            page.wait_for_timeout(250)
            colours = page.evaluate(
                """() => { const canvas = document.querySelector('.icarus-pepe canvas');
                     const ctx = canvas.getContext('2d');
                     const data = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
                     const seen = new Set();
                     for (let i = 0; i < data.length; i += 4) {
                       if (data[i + 3] > 0) seen.add(data[i] + ',' + data[i + 1] + ',' + data[i + 2]);
                     }
                     return seen.size; }"""
            )
            assert colours > 6, "sprite produced too few distinct colours: %r" % colours

            page.get_by_role("button", name="Link PEPE to the intelligence fabric").click()
            replies = []
            page.on("response", lambda response: replies.append((response.status, response.url))
                    if "pepe-ascension" in response.url else None)
            try:
                page.wait_for_function(
                    "() => /Debugging/.test(document.querySelector('.icarus-pepe .status')?.textContent || '')",
                    timeout=15000,
                )
            except Exception:
                diagnostics = page.evaluate(
                    """() => ({status: document.querySelector('.icarus-pepe .status')?.textContent,
                              dormant: document.querySelector('.icarus-pepe')?.dataset.dormant,
                              api: typeof IcarusPepe, renderer: typeof IcarusPepeRenderer}) """
                )
                pytest.fail("companion did not reach the fabric behaviour: %r; replies=%r; page_errors=%r"
                            % (diagnostics, replies, errors))
            assert panel.get_attribute("data-dormant") == "0"
            assert "Hatchling" in panel.locator(".rank").inner_text()
            assert not errors, errors

            # A real append while linked must reach the panel without being
            # mistaken for a replaced fabric.
            before_append = page.evaluate("() => IcarusPepe.instance.diagnostics().transport")
            with IntelligenceFabric(str(database)) as fabric:
                fabric.publish(_fabric_event(event_type="system", title="browser system",
                                             body="browser system body"))
            try:
                page.wait_for_function(
                    "() => /Terminal execution/.test(document.querySelector('.icarus-pepe .status')?.textContent || '')",
                    timeout=15000,
                )
            except Exception:
                pytest.fail("live append never reached the companion: %r"
                            % page.evaluate("() => document.querySelector('.icarus-pepe .status')?.textContent"))
            assert "2 events" in panel.locator(".status").inner_text()
            after_append = page.evaluate("() => IcarusPepe.instance.diagnostics().transport")
            assert after_append["restarts"] == before_append["restarts"], (
                "a live append must not restart the companion: %r -> %r"
                % (before_append, after_append)
            )
            assert after_append["cursor"] > before_append["cursor"], (
                "the append did not advance the transport cursor: %r -> %r"
                % (before_append, after_append)
            )

            # Hidden tabs stop the loop; becoming visible while still linked
            # starts it again. The page is created with reduced motion, so the
            # loop is enabled explicitly for this lifecycle check.
            page.evaluate("() => IcarusPepe.instance.renderer.setReducedMotion(false)")
            assert page.evaluate("() => IcarusPepe.instance.diagnostics().renderer.running") is True
            page.evaluate(
                """() => { Object.defineProperty(document, 'hidden', {configurable: true, get: () => true});
                     document.dispatchEvent(new Event('visibilitychange')); }"""
            )
            page.wait_for_timeout(100)
            assert page.evaluate("() => IcarusPepe.instance.diagnostics().renderer.running") is False
            page.evaluate(
                """() => { Object.defineProperty(document, 'hidden', {configurable: true, get: () => false});
                     document.dispatchEvent(new Event('visibilitychange')); }"""
            )
            page.wait_for_timeout(100)
            assert page.evaluate("() => IcarusPepe.instance.diagnostics().renderer.running") is True
            page.evaluate("() => IcarusPepe.instance.renderer.setReducedMotion(true)")
            assert not errors, errors

            page.get_by_role("button", name="Unlink PEPE from the intelligence fabric").click()
            assert panel.get_attribute("data-dormant") == "1"

            # The narrow layout caps the panel; the fixed-size canvas must
            # shrink with it instead of spilling out of the card.
            page.set_viewport_size({"width": 400, "height": 800})
            page.wait_for_timeout(150)
            geometry = page.evaluate(
                """() => { const node = document.querySelector('.icarus-pepe');
                     const style = getComputedStyle(node);
                     const panel = node.getBoundingClientRect();
                     const canvas = node.querySelector('canvas').getBoundingClientRect();
                     const content = panel.width - parseFloat(style.paddingLeft)
                       - parseFloat(style.paddingRight) - parseFloat(style.borderLeftWidth)
                       - parseFloat(style.borderRightWidth);
                     return {panel: panel.width, content: content, panelRight: panel.right,
                             width: canvas.width, height: canvas.height, right: canvas.right}; }"""
            )
            assert geometry["width"] <= geometry["content"] + 0.5, geometry
            assert abs(geometry["width"] - geometry["height"]) <= 1.5, geometry
            assert geometry["right"] <= geometry["panelRight"] + 0.5, geometry
            assert not errors, errors
        finally:
            browser.close()


def test_unreadable_fabric_keeps_the_last_rank(workspace_http, tmp_path, monkeypatch):
    playwright = pytest.importorskip("playwright.sync_api")
    database = tmp_path / "fabric.db"
    with IntelligenceFabric(str(database)) as fabric:
        for index in range(2):
            fabric.publish(_fabric_event(
                event_type="research", title="verified %d" % index,
                body="verified body %d" % index,
                payload={"transition": "completed"},
                evidence_ids=("evidence-%d" % index,),
            ))
    monkeypatch.setenv("ICARUS_FABRIC_DB", str(database))

    server, _, _ = workspace_http
    base = "http://127.0.0.1:%d" % server.server_port
    with playwright.sync_playwright() as runtime:
        try:
            browser = runtime.chromium.launch(
                headless=True,
                executable_path=os.environ.get("ICARUS_BROWSER_BINARY") or shutil.which("chromium"),
            )
        except playwright.Error as error:
            if os.environ.get("ICARUS_REQUIRE_WORKSPACE_BROWSER") == "1":
                raise
            pytest.skip("optional Chromium unavailable: " + str(error).splitlines()[0])
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 1000}, reduced_motion="reduce")
            page.add_init_script(
                "localStorage.setItem('icarus-engine-token','api-owner');"
                "localStorage.setItem('icarus-pepe-linked','0');"
                "sessionStorage.setItem('icarus-intro-seen','1');"
            )
            page.goto(base + "/", wait_until="load")
            page.evaluate("async()=>{await dashboardReady}")
            page.get_by_role("button", name="Link PEPE to the intelligence fabric").click()
            page.wait_for_function(
                "() => /Verified breakthrough/.test(document.querySelector('.icarus-pepe .status')?.textContent || '')",
                timeout=15000,
            )
            panel = page.locator(".icarus-pepe")
            assert "Scout" in panel.locator(".rank").inner_text()

            away = tmp_path / "fabric.away"
            database.rename(away)
            try:
                page.wait_for_function(
                    "() => /fabric unlinked/.test(document.querySelector('.icarus-pepe .status')?.textContent || '')",
                    timeout=15000,
                )
                assert "Scout" in panel.locator(".rank").inner_text(), (
                    "an unreadable fabric must not rewind the earned rank chip"
                )
            finally:
                away.rename(database)
            page.wait_for_function(
                "() => /Verified breakthrough/.test(document.querySelector('.icarus-pepe .status')?.textContent || '')",
                timeout=15000,
            )
            assert "Scout" in panel.locator(".rank").inner_text()
        finally:
            browser.close()
