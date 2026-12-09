# EXOSPHERE — Durable Engineering Handoff (2026-12-09)

## Canonical facts and decisions
- This branch implements a new isolated `exosphere/` module in `reppiks490/Icarus`; no original runtime engine, dashboard, gateway source, provider integrations, trade execution, scheduler, or remote deployment was changed.
- Existing `icarus_mobile_gateway/server.py` admits observer clients through `POST /v1/observe/pair`; authenticated observer scope permits only `GET /v1/snapshot`, `GET /v1/events`, `POST /v1/revoke`. The extension deliberately uses snapshot only, and `POST /v1/session` to rotate refresh credentials, as exposed by the gateway.
- The standalone browser adapter verifies `GET /healthz` API v1 identity and `execution_mutations=false` before issuing a pairing call.
- The extension is deliberately **not** part of the independently claimed `icarus_operational_arsenal/`; that session owns a separate browser companion integration and may choose to consume this module through an explicit cooperation handoff.
- The owner has placed main/runtime restart and new subsystem adoption on hold while working mobile pairing. This code is draft-only and must not be merged, deployed, or used to change broker authority without separate gates.

## Implementation inventory
`manifest.json`, `popup.html`, `popup.css`, `popup.mjs`, `src/contracts.mjs`, `src/gateway.mjs`, `src/telemetry.mjs`, `src/sdk.mjs`, `package.json`, Node tests, Python integration tests, `README.md`, this handoff, exact design and implementation plan, dedicated GitHub Action.

## Verification ledger
- TDD RED logs: new module imports failed before implementation (`contracts`, `gateway`, `telemetry`, `popup`); a stalled-body timeout test also failed before fix.
- Run `npm run verify --prefix exosphere` and record fresh counts and exit code; this tests contract, lifecycle, HTTP fixture, stale-data denial and DOM text-only behavior.
- Run `python -m unittest exosphere.tests.test_real_gateway_contract -v` from the full canonical checkout; this imports the *real* gateway server and uses a fake upstream without network/provider/broker access. Never treat a mocked standalone Node fixture as this Python integration test.
- GitHub exact-head checks, chromium install/screenshot and owner gateway pairing are independent evidence gates. Do not state them as complete without run IDs or receipts.

## Security invariant and operational caveats
Only five fixed gateway endpoints, no arbitrary fetch route. Browser session credentials live only in `chrome.storage.session` and not in durable storage. A revoked device cannot use still-unexpired tokens per existing gateway code; extension handles denial. If server revocation fails, UI reports UNCONFIRMED and drops local credentials; operator must revoke the abandoned device from gateway administration.

All observed assets are sourced from the cached `/v1/snapshot`. The synthetic demo is separately labeled and has no evidentiary value. The adapter registry is in-process and read-only, not an approved third-party code sandbox. A full EXOSPHERE federation, live authenticated browser-install verification, and physical owner-device testing are **not** implied by this feature PR.

## Non-overlap / agent takeover procedure
Read `reppiks490/icarus-owner-actions/coordination/START_HERE.md`, `ACTIVE.md`, `collisions.json`, owner status and applicable directives. Keep this session's EXOSPHERE paths distinct from the active Operational Arsenal, Horizon dashboard, and provider recovery reservations. Publish a `PLAN` / `CLAIM` before changing these paths and a `HANDOFF` / `COMPLETE` with exact tests/CI/PR evidence. Coordinate explicitly before integrating other modules; never silently merge into held main.

## Verified implementation checkpoint (2026-12-09)
- Initial GitHub implementation commit: `f521260e3bedb769618b813ec346ed25b03bdc5e` on `chatgpt/exosphere-extension-20261209-2144`; draft PR `#618`.
- An independent source compare confirmed 21 additions, 0 changes to pre-existing files, 1245 added lines at initial commit.
- Fresh **local** command `npm run verify --prefix exosphere` completed with exit 0: 30 Node tests passed, 0 failed, 0 skipped; package JS syntax checks passed. `python -m compileall -q exosphere/tests` exit 0. Offline Node HTTP fixture tested health/pair/snapshot/rotate/revoke and unauthorized route deny.
- TDD red/green findings: stalled response body initially escaped request deadline, corrected `GatewayClient._request` to keep deadline active during body read; restored sessions initially failed to recheck read-only gateway health, corrected before using token; an in-flight refresh from a previously revoked device initially overwrote new session credentials, corrected by checking expected session identity, gateway client and revision before storing rotated credentials. The cross-session race regression was first observed failing `obs-1 !== obs-2`, then passed after fix.
- **Not yet verified**: Python real-server integration against checkout, GitHub Actions exact-head and Chromium end-to-end installation/visual smoke. Local headless Chromium screenshot commands stalled and produced no screenshot, so no browser-visual claim. Owner gateway pairing and native runtime remain out of scope and unobserved. Avoid describing local Node fixture as real deployed gateway compatibility.
- Operational hold: DO NOT merge or restart on owner's PC; pending review and CI. No credentials or live-trading access used.

## Late restore vs. synthetic demo TDD regression (2026-12-09)
- A delayed authenticated gateway health response could overwrite a deliberate user's synthetic-demo selection while restoring a previous session. Reproduced via a deferred health promise: expected `DEMO / SYNTHETIC`, observed `RESTORING`. This was a real UI state race; it did not authorize trading, but corrupted provenance representation.
- The restore lifecycle now captures the expected `revision` and verifies it after each asynchronous boundary (session read, permission check, health), including the catch path, before changing active state or clearing credentials. The regression is green.
- Latest **local** verification: `npm run verify --prefix exosphere` **31/31 tests passed**, `python -m compileall -q exosphere/tests` passed. These are *local* receipts only; browser visual/installed extension, real Python gateway integration and owner-device pairing remain unverified until separate evidence is available.
