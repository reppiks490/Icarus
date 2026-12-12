# ICARUS EXOSPHERE Browser Companion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build an isolated MV3 browser observer and read-only extension SDK against ICARUS's existing mobile gateway, with fail-closed tests and reproducible verification.

**Architecture:** Browser popup asks for a single optional host origin and pairs only as observer. A pure JS client mediates five fixed API paths and rotates session-scoped credentials; a telemetry projector renders a freshness-qualified view. No existing engine/gateway/dashboard mutations.

**Tech Stack:** Manifest V3, ES modules, HTML/CSS, Node 22 built-in `node:test`, optional Chromium headless smoke, Python 3 standard-library integration tests.

**Spec:** `docs/superpowers/specs/2026-12-09-exosphere-extension-design.md`

## Global Constraints
- Zero runtime/dashboard/broker code changes; no live execution.
- No dependency downloads; no network requests except explicit user-approved gateway.
- Require origin-scoped permission at connect, use `chrome.storage.session` only.
- Never reveal or persist pairing secret; redact credentials from error and logs.
- Status changes must reflect actual gateway data and fail closed.
- Owner's full restart is HELD, no direct deployment.

## Review Focus
- Gateway returns valid session tokens but `execution_mutations: true`: reject before pairing (Task 2).
- HTTPS origin with embedded credentials or path: reject before permission request (Task 1).
- Refresh returns missing/invalid credentials: clear session and fail closed (Task 2).
- Snapshot from future clock or status missing: withhold counts (Task 3).
- Unsafe strings in asset IDs: no HTML execution (Task 4).

---
### Task 1: Origin and manifest security contract
**Files:** Create `exosphere/manifest.json`, `exosphere/src/contracts.mjs`, `exosphere/tests/contracts.test.mjs`.
**Interfaces:** `validateOrigin(input: string): string`, `validateHealth(data: unknown): boolean`, `normalizeSession(data,now): object`.
- [ ] Write tests rejecting paths, credentials, remote HTTP, malformed health, and dangerous permissions.
- [ ] Run `node --test exosphere/tests/contracts.test.mjs` and observe expected missing-module RED.
- [ ] Implement origin and health predicates, session shape validation and restrictive manifest.
- [ ] Run focused tests GREEN.
- [ ] Commit local task result.

### Task 2: Gateway client and storage
**Files:** Create `exosphere/src/gateway.mjs`, `exosphere/tests/gateway.test.mjs`.
**Interfaces:** `GatewayClient({origin, fetchImpl, clock, timeoutMs}).health(), .pair(secret), .snapshot(token), .refresh(device_id,refresh_token), .revoke(token)`; `MemorySessionStore`.
- [ ] Write tests for exact paths/verbs, signature/options, hostile health, session rotation, HTTP failure and oversized JSON.
- [ ] Run focused tests RED (module absent).
- [ ] Implement request allowlist and timeouts with no credential logging or persistent state.
- [ ] Run focused tests GREEN.
- [ ] Commit local task result.

### Task 3: Telemetry and adapter SDK
**Files:** Create `exosphere/src/telemetry.mjs`, `exosphere/src/sdk.mjs`, `exosphere/tests/telemetry.test.mjs`.
**Interfaces:** `projectSnapshot(raw, nowMs)` returns `{ok,reason,metrics,assets,source}`; `createAdapterRegistry()` can register read-only projected-snapshot transforms.
- [ ] Write tests for stale/future/error/partial snapshots, bounded fields and adapter data isolation.
- [ ] Run focused tests RED.
- [ ] Implement bounded projector and pure adapter registry.
- [ ] Run focused tests GREEN.
- [ ] Commit local task result.

### Task 4: MV3 popup and manual demo
**Files:** Create `exosphere/popup.html`, `exosphere/popup.css`, `exosphere/popup.mjs`, `exosphere/tests/popup-static.test.mjs`.
**Interfaces:** Chrome optional permission request; session-scoped connection state; manual connect/disconnect; safe DOM rendering; clearly labeled synthetic demo.
- [ ] Write static contract tests for no unsafe DOM sinks and required UI controls.
- [ ] Run focused tests RED.
- [ ] Implement popup rendering, permission-first connect, session restore, poll/refresh/revoke and demo state.
- [ ] Run focused tests GREEN; run JS syntax checks and Chromium smoke if available.
- [ ] Commit local task result.

### Task 5: Real gateway contract, CI and handoff
**Files:** Create `exosphere/tests/test_real_gateway_contract.py`, `.github/workflows/exosphere-verify.yml`, `exosphere/README.md`, `exosphere/AGENT_HANDOFF.md`.
**Interfaces:** Python `unittest` exercise actual gateway endpoints with fixture upstream; Node suite and smoke via `npm test`.
- [ ] Write Python gateway contract tests and run against available real source (or document exact unavailability).
- [ ] Run full local tests and static checks; capture exit codes and counts.
- [ ] Publish branch and draft PR, read back files and verify GitHub Actions exact-head if available.
- [ ] Publish coordination HANDOFF with exact PR/head, test evidence, deferred external gates; do not claim CI green without check output.
