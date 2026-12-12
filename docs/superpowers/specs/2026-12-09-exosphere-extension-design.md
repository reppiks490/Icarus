# ICARUS EXOSPHERE — Isolated Browser Observer Design

Status: author-chosen implementation spec, 2026-12-09. Owner explicitly requested execution without further approval rounds.

## Intent
Make ICARUS observable from a first-class, locally installable Chromium Manifest V3 extension. This is the first executable EXOSPHERE vertical slice, an extension platform built on the existing protected ICARUS mobile gateway rather than a second engine or new privileged backend. A dark, high-contrast HUD reports authenticated gateway snapshots and clear freshness / provenance. The user can also explore an unmistakably synthetic demo.

## Current authority and constraints
- Canonical runtime: `reppiks490/Icarus`. Current gateway source `icarus_mobile_gateway/server.py` provides `/healthz`, `/v1/observe/pair`, `/v1/session`, `/v1/snapshot`, `/v1/revoke`.
- `/v1/observe/pair` gives observer scope; its `_session_device` permits only snapshot, events and revoke for that scope. `/v1/backtest` is forbidden to observers. This release must not add a gateway route or bypass this boundary.
- Owner coordination bus `reppiks490/icarus-owner-actions` must be consulted. Runtime restart, production merge, broker arming, provider-spend and mobile pairing are held. Isolated source and draft PR only.
- Other agent's `icarus_operational_arsenal` and UI paths are off limits. This deliverable touches only `exosphere/`, two exact spec/plan files, and one dedicated CI workflow.

## Approaches
1. Modify existing native dashboard/mobile gateway immediately: full integration, but collides with live UI and owner hold. Rejected.
2. New public remote control service: high privilege and independent credential authority, unnecessary risk. Rejected.
3. **Chosen (builder call):** independent MV3 popup + narrowly scoped, no-dependency JS SDK; reuse native read-only gateway and prove behavior against an offline fixture + existing Python gateway integration contract. No runtime changes. This preserves a safe cross-platform seam for future modules.

## Scope / user experience
- Install unpacked from `exosphere/` (no external build step). Clearly visible EXOSPHERE popup with dark HUD, connection state, freshness/asset metrics and sanitized asset rows.
- Initial state offers explicit gateway origin entry, pairing secret and CONNECT button; supports `http://127.0.0.1:8792`, `http://localhost:8792`, or an HTTPS gateway origin only. No URL credentials/path/query/fragment; no arbitrary remote HTTP.
- Request per-origin optional host permission only on CONNECT, then verify unauthenticated `/healthz` is API v1 `icarus-mobile`, with `execution_mutations === false`, then `POST /v1/observe/pair` with the ephemeral secret. Do not request `/v1/pair` and do not expose order or backtest controls.
- Store session/refresh credentials only in `chrome.storage.session` (in-memory browser session), never local or sync storage, no query-string auth. Handle refresh rotation; observer sessions expire and revocation stops them.
- On disconnect, attempt authenticated `/v1/revoke`, clear local browser session regardless, and visibly distinguish confirmed revocation from unconfirmed server revocation.
- Poll `/v1/snapshot` every 10s while popup exists. On stale, future, malformed or error payload, withhold financial/asset telemetry, mark unavailable; no stale display masquerading as live. Render using `textContent`, never `innerHTML` on untrusted data. Synthetic demo is tagged clearly and never sent to the gateway.
- SDK exports pure `validateOrigin`, `projectSnapshot`, `validateHealth`, `normalizeSession`, `GatewayClient`, `MemorySessionStore`, and read-only adapter registry. No arbitrary network plugin paths.

## Security and non-goals
No content scripts, webRequest interception, tabs API, website scraping, broad auto-granted hosts, wallet/broker mutation, injected code, eval/remote scripts, credential log, automatic pairing, automated trading, or live execution. All network paths fixed allowlist, request timeouts, `credentials: omit`, `redirect: error`, JSON response size ceiling. Manifest retains proprietary ownership notice in docs.

## Verification
Node 22 built-in test runner (no dependencies) covers URL validation and injection vectors, health fail-closed, session rotation/revocation, request paths, gateway errors, stale/future/incomplete snapshots, renderer safety, adapter isolation, manifest permission audit. Dedicated GitHub Actions workflow runs tests and syntax checks. Browser static screenshot and/or headless smoke run when available. Python integration test exercises actual gateway server routes against a fake upstream in CI, with `unittest`, no owner PC engine. Evidence must name what was run and what was not; no claims of extension-store release, production pairing, or owner-device installation without receipts.

## Completion boundaries
Source/fixture completion is independent of owner gateway HTTPS hostname, pairing secret, physical-device installation, live engine availability and a reviewed production merge. All those remain external gates. The branch stays a draft PR; no main merge or restart.
