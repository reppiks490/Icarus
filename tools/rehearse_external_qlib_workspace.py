"""Exercise recorded native Qlib evidence through an isolated ICARUS workspace.

This explicitly invoked acceptance check binds only to an ephemeral loopback
port, uses an in-memory journal and temporary state, and never starts background
workers. The optional browser runs the shipped dashboard against that server.
It establishes hosted workspace behavior, not owner-device adoption.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import threading
import urllib.error
import urllib.request

from icarus_engine.external_qlib_evidence import ENV_KEYS, read_qlib_execution_evidence
from icarus_engine.external_qlib_native import QLIB_REVISION, _check_checkout


SOURCE_ROOT = Path(__file__).resolve().parents[1]
SOURCE_PATHS = (
    "tools/rehearse_external_qlib_workspace.py",
    "icarus_engine/__init__.py",
    "icarus_engine/external_qlib_native.py",
    "icarus_engine/external_qlib_evidence.py",
    "icarus_engine/runtime.py",
    "icarus_engine/server.py",
    "icarus_engine/ascendancy/capabilities.py",
    "icarus_engine/ascendancy-ui.js",
    "icarus_engine/dashboard.html",
)


class WorkspaceRehearsalRejected(ValueError):
    """The real workspace did not satisfy the bounded acceptance contract."""

    def __init__(self, code: str, *, detail: str | None = None):
        super().__init__(code)
        self.detail = detail


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise WorkspaceRehearsalRejected(code)


@contextmanager
def evidence_environment(values: dict[str, str]):
    """Restore every affected environment setting, including after failure."""
    settings = {key: values[key] for key in ENV_KEYS}
    settings["ICARUS_FEED"] = "file"
    before = {key: os.environ.get(key) for key in settings}
    try:
        os.environ.update(settings)
        yield
    finally:
        for key, value in before.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def workspace_source_identity(producer_revision: str) -> dict:
    """Bind the exercised endpoint and UI to the producer's clean Git commit."""
    revision = _check_checkout(SOURCE_ROOT, producer_revision)
    files = []
    for relative in SOURCE_PATHS:
        path = SOURCE_ROOT / relative
        _require(path.is_file() and not path.is_symlink(), "WORKSPACE_SOURCE_MISSING")
        try:
            committed = subprocess.check_output(
                ["git", "-C", str(SOURCE_ROOT), "show", revision + ":" + relative],
                stderr=subprocess.PIPE, timeout=20,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise WorkspaceRehearsalRejected("WORKSPACE_SOURCE_UNTRACKED") from error
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        _require(digest == hashlib.sha256(committed).hexdigest(), "WORKSPACE_SOURCE_CHANGED")
        files.append({"path": relative, "sha256": digest})
    return {"consumer_source_revision": revision, "consumer_tracked_tree_clean": True,
            "consumer_source_bound_to_revision": True, "consumer_source_files": files}


def validate_projection(payload: object, producer_revision: str, receipt_sha256: str) -> dict:
    _require(isinstance(payload, dict), "CAPABILITY_PAYLOAD_INVALID")
    _require(payload.get("execution_authorized") is False
             and payload.get("production_decision_authorized") is False,
             "CAPABILITY_AUTHORITY_CHANGED")
    external = payload.get("external_research")
    _require(isinstance(external, dict), "CAPABILITY_PROJECTION_MISSING")
    result = external.get("qlib")
    _require(isinstance(result, dict), "QLIB_PROJECTION_MISSING")
    _require(result.get("status") == "PASS" and result.get("evidence_state") == "VERIFIED_RECEIPT",
             "QLIB_PROJECTION_NOT_VERIFIED")
    _require(result.get("freshness") == "FRESH", "QLIB_PROJECTION_NOT_FRESH")
    _require(result.get("dataset_kind") == "synthetic"
             and result.get("evidence_kind") == "SYNTHETIC_INTEROPERABILITY",
             "QLIB_SCOPE_CHANGED")
    _require(result.get("producer_revision") == producer_revision
             and result.get("receipt_sha256") == receipt_sha256
             and result.get("qlib_revision") == QLIB_REVISION,
             "QLIB_PROJECTION_IDENTITY_CHANGED")
    _require(result.get("native_runtime_executed") is True
             and result.get("model_trained") is True,
             "QLIB_NATIVE_EXECUTION_MISSING")
    for key in ("model_approved", "forecasting_validated", "market_validated",
                "execution_authorized", "production_decision_authorized"):
        _require(result.get(key) is False, "QLIB_AUTHORITY_CHANGED")
    _require(result.get("authority_granted") == "NONE", "QLIB_AUTHORITY_CHANGED")
    return result


def _request(base: str, token: str | None) -> tuple[int, dict]:
    headers = {} if token is None else {"Authorization": "Bearer " + token}
    request = urllib.request.Request(base + "/api/ascendancy/capabilities", headers=headers)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=20) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)


def browser_failure_diagnostic(stage: str, error: Exception, token: str,
                               page_errors: list[str]) -> dict:
    """Keep bounded failure evidence without publishing the temporary token."""
    def safe(value: object, limit: int) -> str:
        return str(value).replace(token, "[REDACTED]")[:limit]
    return {"status": "FAIL", "stage": stage, "error_type": type(error).__name__,
            "detail": safe(error, 4000),
            "page_errors": [safe(item, 1000) for item in page_errors[:10]],
            "execution_authorized": False, "owner_device_verified": False}


def _browser_acceptance(base: str, token: str, output: Path) -> dict:
    # Optional import has no effect on the default standard-library HTTP path.
    from playwright.sync_api import Error as PlaywrightError, sync_playwright

    observations = []
    page_errors = []
    page = None
    browser = None
    stage = "LAUNCH"
    with sync_playwright() as runtime:
        try:
            browser = runtime.chromium.launch(
                headless=True,
                executable_path=os.environ.get("ICARUS_BROWSER_BINARY") or None,
            )
            stage = "PAGE_SETUP"
            page = browser.new_page(viewport={"width": 1280, "height": 900}, reduced_motion="reduce")
            page.on("pageerror", lambda error: page_errors.append(str(error))
                    if len(page_errors) < 10 else None)
            page.add_init_script(
                "localStorage.setItem('icarus-engine-token'," + json.dumps(token) + ");"
                "sessionStorage.setItem('icarus-intro-seen','1');"
            )
            # The rehearsal never needs a public network request from the browser.
            page.route("**/*", lambda route: route.continue_()
                       if route.request.url.startswith(base + "/") else route.abort())
            stage = "NAVIGATION"
            page.goto(base + "/#ascendancy", wait_until="load")
            stage = "DASHBOARD_INITIALIZATION"
            page.evaluate("""() => Promise.race([
                (async () => { await dashboardReady; setView('ascendancy'); await loadAscendancy(); })(),
                new Promise((_, reject) => setTimeout(() => reject(new Error('WORKSPACE_UI_TIMEOUT')), 30000))
            ])""")
            panel = page.locator("#nativeQlibEvidence")
            stage = "EVIDENCE_PANEL"
            panel.wait_for(state="visible", timeout=20000)
            for width in (1280, 390):
                stage = "VIEWPORT_" + str(width) + "_RELOAD"
                page.set_viewport_size({"width": width, "height": 900})
                # The actual dashboard rebuilds this view on resize. Await that
                # event and a fresh native load instead of racing its old node.
                page.evaluate("""() => Promise.race([
                    (async () => {
                        await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
                        await loadAscendancy();
                    })(),
                    new Promise((_, reject) => setTimeout(() => reject(new Error('VIEWPORT_RELOAD_TIMEOUT')), 20000))
                ])""")
                for attempt in range(3):
                    stage = "VIEWPORT_" + str(width)
                    page.wait_for_function("""() => {
                        const panel = document.querySelector('#nativeQlibEvidence');
                        return panel && panel.innerText.includes('EXECUTED') && panel.innerText.includes('NOT APPROVED');
                    }""", timeout=20000)
                    try:
                        text = panel.inner_text()
                        _require("synthetic" in text.lower() and "EXECUTED" in text,
                                 "BROWSER_EVIDENCE_SCOPE_MISSING")
                        _require("forecast" in text.lower(), "BROWSER_LIMITATION_MISSING")
                        _require("NOT APPROVED" in text, "BROWSER_MODEL_APPROVAL_CHANGED")
                        bounds = panel.bounding_box()
                        _require(bounds is not None and bounds["x"] >= -1
                                 and bounds["x"] + bounds["width"] <= width + 1,
                                 "BROWSER_PANEL_EXCEEDS_VIEWPORT")
                        screenshot = output / ("workspace-" + str(width) + ".png")
                        stage = "SCREENSHOT_" + str(width)
                        panel.screenshot(path=str(screenshot), animations="disabled", timeout=10000)
                        break
                    except PlaywrightError as capture_error:
                        # Existing status polling can replace the element. Only
                        # that concrete transient failure permits reacquisition.
                        if attempt == 2 or "Element is not attached to the DOM" not in str(capture_error):
                            raise
                observations.append({
                    "viewport_width": width,
                    "visible": panel.is_visible(),
                    "panel_fits_viewport": True,
                    "panel_bounds": bounds,
                    "capture_attempts": attempt + 1,
                    "screenshot": screenshot.name,
                    "screenshot_sha256": hashlib.sha256(screenshot.read_bytes()).hexdigest(),
                })
            return {"requested": True, "executed": True, "engine": "chromium",
                    "version": browser.version, "device_kind": "emulated_viewport",
                    "views": observations}
        except Exception as error:
            diagnostic = browser_failure_diagnostic(stage, error, token, page_errors)
            if page is not None:
                try:
                    page.screenshot(path=str(output / "browser-failure.png"), timeout=5000)
                    diagnostic["screenshot"] = "browser-failure.png"
                except Exception as screenshot_error:
                    diagnostic["screenshot_error_type"] = type(screenshot_error).__name__
            (output / "browser_failure.json").write_text(
                json.dumps(diagnostic, sort_keys=True, indent=2) + "\n", encoding="utf-8")
            raise WorkspaceRehearsalRejected("BROWSER_" + stage + "_FAILED",
                                            detail=diagnostic["detail"]) from error
        finally:
            if browser is not None:
                browser.close()


def rehearse_workspace(artifact_root: Path, *, expected_receipt_sha256: str,
                       producer_revision: str, output: Path, browser: bool = False) -> dict:
    """Verify a real produced artifact and exercise the shipped HTTP boundary."""
    _require(type(browser) is bool, "BROWSER_OPTION_INVALID")
    artifact_root = Path(artifact_root).absolute()
    output = Path(output).absolute()
    _require(not output.exists() and not output.is_symlink(), "OUTPUT_ALREADY_EXISTS")
    _require(output.parent.is_dir(), "OUTPUT_PARENT_MISSING")
    _require(not output.resolve().is_relative_to(artifact_root.resolve()), "OUTPUT_INSIDE_ARTIFACT")
    for ancestor in (output.parent, *output.parent.parents):
        _require(not ancestor.is_symlink(), "OUTPUT_PARENT_SYMLINK")
    # Fail before creating a server or report directory if the evidence is invalid.
    projection = read_qlib_execution_evidence(
        artifact_root, expected_receipt_sha256=expected_receipt_sha256,
        expected_producer_revision=producer_revision, expected_qlib_revision=QLIB_REVISION,
    )
    _require(projection["freshness"] == "FRESH", "RECEIPT_NOT_FRESH")
    source_identity = workspace_source_identity(producer_revision)
    output.mkdir()
    config = dict(zip(ENV_KEYS, (str(artifact_root), expected_receipt_sha256,
                                 producer_revision, QLIB_REVISION)))
    from icarus_engine.runtime import Journal, Portfolio
    from icarus_engine.server import serve

    browser_result = {"requested": browser, "executed": False, "views": []}
    with evidence_environment(config), tempfile.TemporaryDirectory(prefix="icarus-qlib-workspace-") as state:
        portfolio = Portfolio(Journal(":memory:"), state)
        _require(portfolio.feed_mode == "file", "OFFLINE_FEEDS_NOT_SELECTED")
        token = secrets.token_urlsafe(32)
        server = serve(portfolio, 0, token=token, start=False)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            _require(server.server_address[0] == "127.0.0.1"
                     and server.background_workers_enabled is False, "SERVER_ISOLATION_FAILED")
            base = "http://127.0.0.1:" + str(server.server_address[1])
            anonymous_status, _ = _request(base, None)
            _require(anonymous_status == 401, "ANONYMOUS_ACCESS_ALLOWED")
            authenticated_status, body = _request(base, token)
            _require(authenticated_status == 200, "AUTHENTICATED_CAPABILITY_FAILED")
            accepted = validate_projection(body, producer_revision, expected_receipt_sha256)
            wrong_digest = ("1" if expected_receipt_sha256[0] == "0" else "0") + expected_receipt_sha256[1:]
            os.environ[ENV_KEYS[1]] = wrong_digest
            rejected_status, rejected = _request(base, token)
            _require(rejected_status == 200 and rejected.get("provider_count") == body.get("provider_count"),
                     "REJECTED_EVIDENCE_BROKE_CAPABILITIES")
            bad = rejected.get("external_research", {}).get("qlib", {})
            _require(bad.get("status") == "REJECTED"
                     and bad.get("error_code") == "RECEIPT_DIGEST_MISMATCH",
                     "MISMATCHED_RECEIPT_ACCEPTED")
            os.environ[ENV_KEYS[1]] = expected_receipt_sha256
            recovered_status, recovered = _request(base, token)
            _require(recovered_status == 200, "CAPABILITY_RECOVERY_FAILED")
            validate_projection(recovered, producer_revision, expected_receipt_sha256)
            if browser:
                browser_result = _browser_acceptance(base, token, output)
        finally:
            try:
                server.shutdown()
            finally:
                try:
                    server.server_close()
                finally:
                    worker.join(10)
                    portfolio.journal.con.close()
        _require(not worker.is_alive(), "SERVER_SHUTDOWN_FAILED")

    _require(workspace_source_identity(producer_revision) == source_identity, "WORKSPACE_SOURCE_CHANGED")
    report = {
        "schema_version": "icarus-qlib-workspace-rehearsal-v1", "status": "PASS",
        "created_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "scope": "ephemeral_loopback_workspace", "owner_device_verified": False,
        "producer_revision": producer_revision, "qlib_revision": QLIB_REVISION,
        **source_identity,
        "native_receipt_sha256": expected_receipt_sha256,
        "dataset_kind": "synthetic", "evidence_kind": "SYNTHETIC_INTEROPERABILITY",
        "http_checks": {"anonymous_denied": True, "authenticated_projection": True,
                        "wrong_digest_rejected": True, "unrelated_capabilities_healthy": True,
                        "configuration_recovery": True, "temporary_server_stopped": True,
                        "offline_feeds_selected": True, "direct_loopback_requests": True},
        "projection": accepted, "browser": browser_result,
        "execution_authorized": False, "production_decision_authorized": False,
    }
    (output / "workspace_rehearsal.json").write_text(
        json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact-root", type=Path, required=True)
    parser.add_argument("--expected-receipt-sha256", required=True)
    parser.add_argument("--producer-revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--browser", action="store_true")
    args = parser.parse_args(argv)
    try:
        report = rehearse_workspace(args.artifact_root,
            expected_receipt_sha256=args.expected_receipt_sha256,
            producer_revision=args.producer_revision, output=args.output, browser=args.browser)
    except Exception as error:
        code = str(error) if isinstance(error, WorkspaceRehearsalRejected) else type(error).__name__
        result = {"status": "FAIL", "error_code": code, "execution_authorized": False}
        if isinstance(error, WorkspaceRehearsalRejected) and error.detail is not None:
            result["detail"] = error.detail
        print(json.dumps(result))
        return 2
    print(json.dumps({"status": report["status"], "scope": report["scope"],
                      "browser_executed": report["browser"]["executed"],
                      "owner_device_verified": False, "execution_authorized": False}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
