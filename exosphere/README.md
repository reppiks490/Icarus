# ICARUS EXOSPHERE — Private Browser Observatory

> **PROPRIETARY — ALL RIGHTS RESERVED.** Copyright (c) 2026 reppiks490. This extension is part of the owner-controlled ICARUS ecosystem; public repository visibility is not a license to copy, redistribute, resell or run outside granted authorization.

A functional **Chromium Manifest V3 extension** that observes the ICARUS canonical runtime through its existing, narrowly scoped mobile gateway. It does **not** expose broker, order, backtest, engine admin, provider credential, or browsing/page-inspection capabilities. The computational engine remains authoritative and private. No privileged server, new account service or external analytics is installed.

## Install unpacked

1. In Chrome or Edge, navigate to `chrome://extensions` (Edge: `edge://extensions`). Enable Developer mode.
2. Select **Load unpacked** and choose this **`exosphere/` folder** (the folder containing `manifest.json`). No build, NPM install, signing or network download is necessary.
3. Open the **ICARUS EXOSPHERE** toolbar popup. **EXPLORE DEMO** displays local synthetic fixture data and never contacts a gateway.
4. To connect, enter your already-running ICARUS Mobile Gateway root URL: local `http://127.0.0.1:8792`, local `http://localhost:8792`, or a privately controlled HTTPS gateway origin. No path, userinfo, query, fragment or unencrypted remote HTTP URL is accepted.
5. Enter the **existing gateway pairing secret**, then press **ESTABLISH LINK**. Chrome will ask for origin-specific host permission. Only after permission does the extension validate `/healthz` and call `/v1/observe/pair`, which admits *observer* scope rather than native/mobile scope. The pairing secret is cleared from the input immediately and never saved.
6. The popup shows only recent, source-qualified snapshots. Close the popup to stop polling. **DISCONNECT & REVOKE** revokes the browser device, clears the browser-session credentials, and requests removal of that optional host permission. If the gateway cannot confirm revocation, the UI clearly warns that gateway-admin revocation is still necessary.

**Gateway setup remains governed by ICARUS's original documentation:** `mobile/README.md`, `docs/icarus/MOBILE_SECURITY.md`, `docs/icarus/MOBILE_APP.md`. This extension never attempts to start, restart or reconfigure the engine or gateway. The gateway's `8791` engine admin port must remain loopback-only. Remote gateway access requires HTTPS/private overlay; never put an engine admin credential into the extension.

## What it shows

- Explicit session state: disconnected, observing, stale/error, or synthetic demo.
- Asset count, warm asset count, and reported feed issues from gateway cached `/v1/snapshot` only.
- A bounded asset list with plain-text symbol labels, warmup status and generic feed-issue flags. Raw error strings are never displayed.
- Source identity, age and audit label; snapshots older than 30 seconds or future-dated by more than 30 seconds are withheld.
- Browser session persistence via `chrome.storage.session` only. Session refresh rotates the per-device credential. A browser restart discards client credentials; abandoned browser devices may need revocation in gateway administration.

## Security model

The popup has no content scripts, service worker, tabs access, cookies access, page scraping, arbitrary upstream routes or remotely hosted scripts. `manifest.json` requests **only** `storage` at install and defines optional host access for local loopback or HTTPS. Actual host permission is requested for one specific origin after user interaction, never automatically. The gateway client hard-codes `/healthz`, `/v1/observe/pair`, `/v1/session`, `/v1/snapshot` and `/v1/revoke`; methods are fixed. Fetch uses no cookies, no referrer, no redirects, no cache, 4 MiB response ceiling and an 8-second deadline covering body reads. No telemetry/credential contents are logged or sent to third parties.

Read-only adapters in `src/sdk.mjs` receive an immutable copy of an already sanitized snapshot projection. They cannot request arbitrary gateway routes via this SDK. Adding untrusted third-party JavaScript modules would require a separate reviewed threat model; no remote plugin loading exists.

## Developer commands

Requires Node 22+ for tests, no install/download:

```bash
cd exosphere
npm run verify
```

The built-in test runner exercises strict URL admission, health fail-closed behavior, session lifecycle, API allowlist, HTTP fixture, freshness provenance, adapter isolation and DOM rendering. In **a full canonical ICARUS checkout**, also run the real (non-live, loopback) gateway contract:

```bash
python -m unittest exosphere.tests.test_real_gateway_contract -v
```

This test starts the actual `icarus_mobile_gateway.server.make_server` with a simulated upstream and temp device registry; it never talks to an owner's PC or broker. CI runs both suites. Browser installation and hardware pairing require separately recorded owner-environment evidence.

## Files and extension points

| File | Responsibility |
| --- | --- |
| `manifest.json` | MV3 and browser permission boundary |
| `popup.html` / `popup.css` | Visual HUD, no remote assets |
| `popup.mjs` | User gesture, permission, pairing, polling, render/revoke lifecycle |
| `src/contracts.mjs` | URL, API v1 health and session contracts |
| `src/gateway.mjs` | Strict fixed-route gateway client and session-memory store |
| `src/telemetry.mjs` | Sanitized, freshness-gated observation projections |
| `src/sdk.mjs` | Local, read-only telemetry adapter registry |
| `tests/*.test.mjs` | Node behavior/fixture/security tests |
| `tests/test_real_gateway_contract.py` | Real Python gateway admission/regression tests |

**Scope boundary:** This is a complete first vertical slice, not proof that every proposed EXOSPHERE research/provider/Horizon integration is installed or qualified. Its observed source remains ICARUS Mobile Gateway API v1. Future agent integrations must take narrow coordination claims and present separate tests, security reviews and owner adoption evidence.
