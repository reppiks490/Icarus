"""Connections must retain readable records and usable controls on narrow screens."""
import json
import os
import shutil
from pathlib import Path

import pytest

from tests_engine.test_workspace_api import workspace_http  # noqa: F401


@pytest.mark.parametrize("width", [320, 390])
def test_connections_long_alias_and_controls_fit_narrow_viewport(workspace_http, width):
    playwright = pytest.importorskip("playwright.sync_api")
    server, _, _ = workspace_http
    alias = "Account_" + "A" * 192
    server.account_connections.upsert(dict(id="layout_account", alias=alias,
        platform="manual_inventory", environment="simulated", firm="independent",
        program="paper", credential_refs={}))
    base = f"http://127.0.0.1:{server.server_port}"
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True,
            executable_path=os.environ.get("ICARUS_BROWSER_BINARY") or shutil.which("chromium"))
        try:
            page = browser.new_page(viewport={"width": width, "height": 844})
            errors, writes = [], []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda request: writes.append(request.url) if request.method != "GET" else None)
            page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base + "/") else route.abort())
            page.goto(base + "/connections", wait_until="load")
            page.locator('[name="owner_token"]').fill("api-owner")
            page.get_by_role("button", name="Refresh account inventory", exact=True).click()
            heading = page.locator('[aria-label="Account connections"] h3')
            heading.wait_for()
            assert heading.text_content() == alias
            bounds = page.evaluate("""() => {
              const heading = document.querySelector('[aria-label="Account connections"] h3');
              const range = document.createRange(); range.selectNodeContents(heading);
              return {width:innerWidth,scrollWidth:document.documentElement.scrollWidth,
                aliasLines:[...range.getClientRects()].map(r=>({left:r.left,right:r.right})),
                controls:[...document.querySelectorAll('#connections input,#connections select,#connections button')]
                  .filter(el=>el.getClientRects().length>0)
                  .map(el=>({name:el.name||el.id||el.textContent,left:el.getBoundingClientRect().left,right:el.getBoundingClientRect().right}))};
            }""")
            assert bounds["scrollWidth"] <= width, bounds
            assert len(bounds["aliasLines"]) > 1, bounds
            assert all(0 <= line["left"] < line["right"] <= width for line in bounds["aliasLines"]), bounds
            assert all(0 <= control["left"] < control["right"] <= width for control in bounds["controls"]), bounds
            assert not errors and not writes, (errors, writes)
        finally:
            browser.close()


def test_mffu_defaults_require_exact_program_size_and_valid_variant(workspace_http):
    playwright = pytest.importorskip("playwright.sync_api")
    server, _, _ = workspace_http
    base = f"http://127.0.0.1:{server.server_port}"
    catalog = {"firms": [
        {"id": "apex", "name": "Apex", "account_types": []},
        {"id": "myfundedfutures", "name": "My Funded Futures", "account_types": [
            {"name": "Pro", "stages": ["Evaluation", "Sim Funded"],
             "documented_sizes_usd": [150000, 50000, 100000], "integration_route": "NINJATRADER_DESKTOP_SIMULATION"},
            {"name": "Pro 50K One Day", "stages": ["Evaluation", "Sim Funded"],
             "documented_sizes_usd": [50000], "integration_route": "NINJATRADER_DESKTOP_SIMULATION"},
            {"name": "Builder", "stages": ["Evaluation", "Sim Funded"],
             "documented_sizes_usd": [150000, 50000, 25000, 100000],
             "variants": ["Default MLL", "Alternate MLL add-on: exact agreement required"],
             "integration_route": "NINJATRADER_DESKTOP_SIMULATION"},
        ]},
        {"id": "goat", "name": "Goat", "account_types": []},
    ]}
    errors, writes = [], []
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True,
            executable_path=os.environ.get("ICARUS_BROWSER_BINARY") or shutil.which("chromium"))
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda request: writes.append((request.method, request.url)) if request.method != "GET" else None)
            page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base + "/") else route.abort())
            page.route(base + "/api/prop-firm-catalog", lambda route: route.fulfill(
                status=200, content_type="application/json", body=json.dumps(catalog)))
            page.goto(base + "/connections", wait_until="load")
            firm = page.locator('[name="firm_id"]')
            page.wait_for_function("() => document.querySelector('[name=\"firm_id\"]')?.value === 'myfundedfutures'")
            assert firm.input_value() == "myfundedfutures"
            assert firm.locator("option").nth(0).text_content() == "My Funded Futures"

            program = page.locator('[name="program"]')
            assert program.input_value() == ""
            assert program.locator("option").nth(0).text_content() == "Select exact MFFU program / account agreement"
            assert page.locator('[name="stage"]').input_value() == ""
            assert page.locator('[name="stage"] option').count() == 0
            size = page.locator('[name="size"]')
            assert size.input_value() == ""
            assert size.locator("option").count() == 1
            variant = page.locator('[name="variant"]')
            assert variant.input_value() == ""
            assert variant.locator("option").count() == 1
            pair_button = page.get_by_role("button", name="Create one-time NinjaTrader pairing code")
            assert pair_button.is_disabled()
            assert page.get_by_role("button", name="Save secure account configuration").is_disabled()

            # Pro One Day exposes only its documented 50K size, which still needs an explicit choice.
            program.select_option("1")
            assert page.locator('[name="stage"]').input_value() == "Evaluation"
            assert [option.text_content() for option in page.locator('[name="stage"] option').all()] == ["Evaluation"]
            assert size.input_value() == ""
            assert [option.get_attribute("value") for option in size.locator("option").all()] == ["", "50000"]

            # Builder options are sorted, but neither size nor risk variant is preselected.
            program.select_option("2")
            assert page.locator('[name="stage"]').input_value() == "Evaluation"
            assert [option.get_attribute("value") for option in size.locator("option").all()] == ["", "25000", "50000", "100000", "150000"]
            assert size.input_value() == ""
            assert variant.input_value() == ""
            assert [option.text_content() for option in variant.locator("option").all()] == ["Exact risk variant not assigned"]

            size.select_option("25000")
            assert variant.input_value() == ""
            assert [option.text_content() for option in variant.locator("option").all()] == ["Exact risk variant not assigned", "Default MLL"]
            assert variant.locator("option").filter(has_text="Alternate MLL add-on").count() == 0

            size.select_option("50000")
            assert variant.input_value() == ""
            assert [option.get_attribute("value") for option in variant.locator("option").all()] == ["", "0", "1"]
            variant.select_option("1")
            size.select_option("25000")
            assert variant.input_value() == ""
            assert variant.locator("option").filter(has_text="Alternate MLL add-on").count() == 0
            assert not errors and not writes, (errors, writes)
        finally:
            browser.close()


def test_tradeify_size_change_preserves_selected_variant(workspace_http):
    playwright = pytest.importorskip("playwright.sync_api")
    server, _, _ = workspace_http
    base = f"http://127.0.0.1:{server.server_port}"
    errors, writes = [], []
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True,
            executable_path=os.environ.get("ICARUS_BROWSER_BINARY") or shutil.which("chromium"))
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda request: writes.append((request.method, request.url)) if request.method != "GET" else None)
            page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base + "/") else route.abort())
            page.goto(base + "/connections", wait_until="load")
            firm = page.locator('[name="firm_id"]')
            page.wait_for_function("() => document.querySelector('[name=\"firm_id\"]')?.value === 'myfundedfutures'")
            firm.select_option("tradeify")
            program = page.locator('[name="program"]')
            program.select_option("0")
            assert program.locator("option").nth(0).text_content() == "Select"
            size = page.locator('[name="size"]')
            size.select_option("25000")
            variant = page.locator('[name="variant"]')
            variant.select_option("1")
            assert variant.locator("option:checked").text_content() == "50% consistency add-on"
            size.select_option("50000")
            assert variant.input_value() == "1"
            assert variant.locator("option:checked").text_content() == "50% consistency add-on"
            assert not errors and not writes, (errors, writes)
        finally:
            browser.close()


def test_mffu_pair_code_survives_rule_status_refresh(workspace_http):
    playwright = pytest.importorskip("playwright.sync_api")
    server, _, _ = workspace_http
    base = f"http://127.0.0.1:{server.server_port}"
    catalog = {"firms": [{
        "id": "myfundedfutures", "name": "My Funded Futures",
        "account_types": [{
            "name": "Builder", "stages": ["Evaluation", "Sim Funded"],
            "documented_sizes_usd": [50000], "variants": ["Default MLL"],
            "integration_route": "NINJATRADER_DESKTOP_SIMULATION",
        }],
    }]}
    account_state = {
        "schema_version": "icarus.account-connections/1",
        "credential_entry": {"encrypted_local_store_available": False},
        "connections": [], "dashboard_status": [], "rules": [],
    }
    bridge_state = {
        "schema_version": "icarus.mffu-bridge-status/1",
        "provider": "My Funded Futures", "platform": "NinjaTrader Desktop",
        "profile": {"program": "Builder", "stage": "Evaluation", "size_usd": 50000, "variant": "Default MLL"},
        "connection_status": "CONNECTED_SIMULATED", "account_identity_verified_by_firm": False,
        "freshness_seconds": 0.1,
        "account": {"account_type": "Simulation", "connection_mode": "Simulation", "execution_count": 0, "currency": "USD", "cash": 50000,
            "net_liquidation": 50125, "unrealized_pnl": 125, "realized_pnl": 90,
            "gross_realized_pnl": 95, "buying_power": 48000,
            "initial_margin": 500, "maintenance_margin": 350, "intraday_margin": 450,
            "excess_initial_margin": 47500, "positions": [], "open_orders": []},
        "account_usage_verification": {"status": "PARTIAL_READBACK_ONLY", "fresh_snapshot": True,
            "open_position_count": 0, "working_order_count": 0, "current_session_execution_count": 0,
            "execution_history_scope": "CURRENT_NINJATRADER_SESSION_ONLY", "simulation_connection_mode_verified": True,
            "reported_metrics": ["cash", "net_liquidation", "buying_power"],
            "full_account_usage_verified": False,
            "missing_for_full_verification": ["daily_realized_pnl", "high_water_equity"]},
        "execution_authorized": False, "armed": False, "blockers": ["ORDER_ROUTE_NOT_QUALIFIED"],
        "public_rule_preview": {"limits": {
            "program": "Builder", "stage": "Evaluation", "size_usd": 50000, "variant": "Default MLL",
            "max_loss_usd": 2000, "drawdown_type": "EOD_TRAILING", "daily_loss_usd": None,
            "daily_loss_behavior": "CONFLICTED", "daily_loss_rule_status": "CONFLICTED",
            "rule_conflicts": [{"rule": "daily_loss_limit", "status": "CONFLICTED"}],
            "max_minis": 4, "max_micros": 40,
            "max_combined_mini_equivalent": 4, "tier1_news_allowed": True,
            "all_news_flatten_minutes_before_after": 2, "publicly_tradeable_instruments": ["MNQ", "MES"], "restricted_instruments": ["HG", "NG", "PL", "QG", "SI"],
            "micro_metal_total_cap": 5, "session_start": "18:00", "session_end": "16:10",
            "session_timezone": "America/New_York",
            "conduct_rules": {"high_frequency_trading_allowed": False,
                "simulated_fill_exploitation_allowed": False, "same_price_order_manipulation_allowed": False,
                "hedging_allowed": False, "copy_trading_other_traders_allowed": False,
                "shared_device_allowed": False},
            "profit_target_usd": 3000, "consistency_percent": None, "minimum_trading_days": 1,
        }},
    }
    browser_errors = []
    pairing_requests = []
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True,
            executable_path=os.environ.get("ICARUS_BROWSER_BINARY") or shutil.which("chromium"))
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.add_init_script("window.__copiedText=''; Object.defineProperty(navigator,'clipboard',{value:{writeText:async value=>{window.__copiedText=value}}})")
            page.on("pageerror", lambda error: browser_errors.append(str(error)))
            page.route(base + "/api/prop-firm-catalog", lambda route: route.fulfill(
                status=200, content_type="application/json", body=json.dumps(catalog)))
            page.route(base + "/api/account-connections", lambda route: route.fulfill(
                status=200, content_type="application/json", body=json.dumps(account_state)))
            page.route(base + "/api/mffu-bridge", lambda route: route.fulfill(
                status=200, content_type="application/json", body=json.dumps(bridge_state)))
            def pair_route(route):
                pairing_requests.append(route.request.post_data)
                route.fulfill(status=200, content_type="application/json",
                    body=json.dumps({"pairing_code": "one-time-pair-code", "expires_in_seconds": 1}))
            page.route(base + "/admin/mffu-bridge/pair", pair_route)
            page.goto(base + "/connections", wait_until="load")
            page.get_by_text("Owner setup for NinjaTrader Desktop").click()
            official_guide = page.get_by_role("link", name="Official MFFU NinjaTrader login instructions")
            assert official_guide.get_attribute("href") == "https://help.myfundedfutures.com/en/articles/10082979-ninjatrader-login-instructions"
            owner_token_label = page.locator("label").filter(has=page.locator('[name="owner_token"]')).inner_text().lower()
            assert "local icarus owner/admin token" in owner_token_label
            assert "not an mffu or ninjatrader login" in owner_token_label
            ui = Path(__file__).resolve().parents[1] / "icarus_engine" / "connections-ui.js"
            source_base_line = next(line.strip() for line in ui.read_text(encoding="utf-8").splitlines()
                                    if "const sourceBase=" in line)
            download_base = source_base_line.split("'", 2)[1]
            addon_href = page.get_by_role("link", name="Download ICARUS MFFU NinjaTrader AddOn").get_attribute("href")
            installer_href = page.get_by_role("link", name="Download ICARUS MFFU pairing installer").get_attribute("href")
            assert addon_href.startswith(download_base)
            assert addon_href.endswith("/IcarusMffuBridge.cs")
            assert installer_href.startswith(download_base)
            assert installer_href.endswith("/Install-IcarusMffuBridge.ps1")
            preflight_href = page.get_by_role("link", name="Download NinjaTrader SDK preflight").get_attribute("href")
            assert preflight_href.startswith(download_base)
            assert preflight_href.endswith("/Test-IcarusMffuPrerequisites.ps1")
            guide_href = page.get_by_role("link", name="View complete owner setup instructions").get_attribute("href")
            assert guide_href.startswith(download_base)
            assert guide_href.endswith("/README.md")
            page.locator('[name="mffu_account_name"]').fill("Sim101")
            page.locator('[name="mffu_owner_attested"]').check()
            page.locator('[name="program"]').select_option("0")
            page.locator('[name="size"]').select_option("50000")
            page.locator('[name="variant"]').select_option("0")
            page.locator('[name="owner_token"]').fill("api-owner")
            pair_button = page.get_by_role("button", name="Create one-time NinjaTrader pairing code")
            assert pair_button.is_enabled(), f"Pair button disabled; stage={page.locator('[name=stage]').input_value()}, size={page.locator('[name=size]').input_value()}"
            pair_button.click()
            page.wait_for_timeout(250)
            pair_text = page.locator('[aria-label="My Funded Futures NinjaTrader connection"] p[role="status"]').inner_text()
            assert "one-time-pair-code" in pair_text, f"Pairing response not rendered: {pair_text!r}; requests={pairing_requests!r}; browser_errors={browser_errors!r}"
            copy_command = page.get_by_role("button", name="Copy PowerShell installer command")
            assert copy_command.count() == 1
            copy_command.click()
            copied = page.evaluate("window.__copiedText")
            assert "Install-IcarusMffuBridge.ps1" in copied and "-ServerUrl 'http://127.0.0.1:" in copied
            assert "-PairingCode 'one-time-pair-code'" in copied and "-AccountName 'Sim101'" in copied
            page.locator('[name="owner_token"]').fill("api-owner")
            page.get_by_role("button", name="Refresh account inventory", exact=True).click()
            page.get_by_text("Public limits preview only; inactive and not an account qualification.").wait_for()
            assert "one-time-pair-code" in page.locator('[aria-label="My Funded Futures NinjaTrader connection"]').inner_text()
            page.locator('[name="mffu_account_name"]').fill("Sim102")
            changed = page.locator('[aria-label="My Funded Futures NinjaTrader connection"]').inner_text()
            assert "Previous code is hidden" in changed and "remains valid until it expires or is used once" in changed
            status = page.locator('[aria-label="MFFU connection and rule status"]').inner_text()
            assert "DISARMED" in status
            assert "4 minis / 40 micros" in status
            assert "Currently restricted products: HG, NG, PL, QG, SI" in status
            assert "conflicting official MFFU sources" in status
            assert "Account usage readback: 0 open positions and 0 working orders; 0 current-session executions" in status
            assert "Simulation verified" in status
            assert "execution history: current NinjaTrader session only" in status
            assert "broker fills are not reconciled to the ICARUS strategy ledger" in status
            assert "NinjaTrader account telemetry (read-only)" in status
            assert "USD 50,000.00" in status
            assert "NinjaTrader-reported realized P&L: USD 90.00" in status
            assert "MFFU daily-P&L and session reset alignment are unverified" in status
            assert "Full account usage verification: NOT VERIFIED" in status
            assert "ORDER_ROUTE_NOT_QUALIFIED" in status
            page.wait_for_timeout(1100)
            assert "Pairing code expired" in page.locator('[aria-label="My Funded Futures NinjaTrader connection"]').inner_text()
            first_pair = json.loads(pairing_requests[0])
            page.reload(wait_until="load")
            page.locator('[name="mffu_account_name"]').fill("Sim101")
            page.locator('[name="mffu_owner_attested"]').check()
            page.locator('[name="program"]').select_option("0")
            page.locator('[name="size"]').select_option("50000")
            page.locator('[name="variant"]').select_option("0")
            page.locator('[name="owner_token"]').fill("api-owner")
            page.get_by_role("button", name="Create one-time NinjaTrader pairing code").click()
            page.wait_for_timeout(250)
            assert len(pairing_requests) == 2
            second_pair = json.loads(pairing_requests[1])
            assert first_pair["connection_id"] != second_pair["connection_id"]
            assert {key: value for key, value in first_pair.items() if key != "connection_id"} == {
                key: value for key, value in second_pair.items() if key != "connection_id"
            }
        finally:
            browser.close()


def test_mffu_comparison_panel_uses_real_readback_and_never_claims_reconciliation(workspace_http):
    playwright = pytest.importorskip("playwright.sync_api")
    from tests_engine.test_mffu_http import connect, EVENT
    from tests_engine.test_mffu_ninjatrader_bridge import account_event

    server, _, request = workspace_http
    base = f"http://127.0.0.1:{server.server_port}"
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True,
            executable_path=os.environ.get("ICARUS_BROWSER_BINARY") or shutil.which("chromium"))
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base+"/") else route.abort())
            page.goto(base + "/connections", wait_until="load")
            page.locator('[name="owner_token"]').fill("api-owner")
            page.locator('[name="firm_id"]').select_option("myfundedfutures")
            token=connect(request)
            assert request(EVENT,body=account_event(event_id="order-observed",filled=1),token=token)[0]==200
            assert request(EVENT,body=account_event("EXECUTION_UPDATE",event_id="fill-observed"),token=token)[0]==200
            page.get_by_role("button", name="Refresh account inventory", exact=True).click()
            page.get_by_text("Observed order/execution quantities · incomplete callback window",exact=True).wait_for()
            panel=page.locator('[aria-label="MFFU connection and rule status"]').inner_text()
            assert "Quantity matches: 1; mismatches: 0" in panel
            assert "Complete history and strategy reconciliation are NOT VERIFIED" in panel
            assert "DISARMED" in panel
            assert not errors
            # A malformed authenticated message clears the active window; the next
            # refresh must remove the old comparison instead of displaying it as live.
            assert request(EVENT,body={},token=token)[0]==400
            page.get_by_role("button", name="Refresh account inventory", exact=True).click()
            page.get_by_text("DISCONNECTED_OR_STALE · DISARMED",exact=True).wait_for()
            assert page.get_by_text("Observed order/execution quantities · incomplete callback window",exact=True).count()==0
            # Reconnect, then verify client-side expiry even with no new poll.
            from tests_engine.test_mffu_http import SNAPSHOT
            from tests_engine.test_mffu_ninjatrader_bridge import snapshot
            assert request(SNAPSHOT,body=snapshot(),token=token)[0]==200
            page.clock.install()
            page.get_by_role("button", name="Refresh account inventory", exact=True).click()
            page.get_by_text("CONNECTED_SIMULATED · DISARMED",exact=True).wait_for()
            page.clock.fast_forward(6000)
            page.get_by_text("Observation expired · DISARMED",exact=True).wait_for()
            assert page.get_by_text("Observed order/execution quantities · incomplete callback window",exact=True).count()==0
            # A changed token immediately removes private data; failed refreshes
            # cannot restore it.
            assert request(SNAPSHOT,body=snapshot(),token=token)[0]==200
            page.get_by_role("button", name="Refresh account inventory", exact=True).click()
            page.get_by_text("CONNECTED_SIMULATED · DISARMED",exact=True).wait_for()
            page.locator('[name="owner_token"]').fill("invalid-fixture-token")
            assert page.get_by_text("CONNECTED_SIMULATED · DISARMED",exact=True).count()==0
            page.get_by_role("button", name="Refresh account inventory", exact=True).click()
            page.get_by_text("Account status unavailable · DISARMED",exact=True).wait_for()
            assert page.get_by_text("Observed order/execution quantities · incomplete callback window",exact=True).count()==0
        finally:
            browser.close()
