# Horizon Native Frozen Evidence Origin Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make original research-origin verification visible and operable within the existing native Main and CC1–CC4 Horizon dashboard without inventing historical decision relationships.

**Architecture:** Reuse the existing owner-only `GET /api/blackbox-research` route and immutable server-pinned Blackbox/Horizon receipt ancestry; extend the native shared transport allowlist and append a research-only source inspector to the end of `experience-ui.js` with independent reset/race logic. Keep a byte-identical standalone module for Node TDD and source parity, plus a Python-wrapped native test.

**Tech Stack:** Vanilla JavaScript, WebCrypto, native `node:test`, Python standard library/pytest, existing ICARUS CSS.

**Spec:** `docs/superpowers/specs/2026-12-09-horizon-native-source-origin-design.md`

## Global constraints

- No code changes to reserved `server.py`, `dashboard.html`, Blackbox graphics/trace, `blackbox.py`, `blackbox_horizon.py` or live broker/provider paths.
- Never synthesize a decision-to-equity link, expose credentials or change order/trading authority.
- Use only the existing owner-authenticated read-only `GET /api/blackbox-research`; require explicit user click.
- Preserve native UI’s existing Main/CC behavior, selection reference and historical epoch invalidation.

## Review focus

1. Real Python `3.0` serialization cannot be rehashed as `3` in browser: real-source native parity test.
2. Client must not accept a self-rehashed forged parent or unrelated receipt: Node tamper tests + fixed fixture pin.
3. One invalid/outdated response must not paint an old selection: Node delayed/invalidate/reset tests.
4. Owner token change must revoke a previously visible verification immediately: Node token-save/cross-tab tests.
5. CC1–CC4 must not be rewritten to Main, silently retry a parent, or issue POST: actual shared routing Node test for all five workspaces.

---

### Task 1 — Original fixture origin validator and controller
**Files:** `icarus_engine/horizon-evidence-origin-ui.js`, `tests_engine/test_horizon_evidence_origin_ui.cjs`.

**Interfaces:** `validateResearchSnapshot(snapshot, host)`, `makeController({load,cryptoHost,onChange})`, `install(host)`.

- [x] Write failing tests for existing source lineage, fixed fixture identifiers, damaged/unauthorized response, unknown parent, no-crypto, selection race, source click and token change.
- [x] Run Node test and inspect expected missing-module / changed-credential failure.
- [x] Implement source-auth-bound result (`FROZEN_RECEIPT_VERIFIED`, `UNLINKED_OBSERVATION`) and race/selection/credential invalidation.
- [x] Confirm focused Node suite green for available isolated modules; native-client test needs full GitHub checkout for execution.
- [ ] Run full native Node suite at exact published branch head and commit.

### Task 2 — Native transport and Horizon UI adoption
**Files:** `icarus_engine/workspace-client.js`, `icarus_engine/experience-ui.js`, `icarus_engine/experience-ui.css`.

**Interfaces:** `IcarusClient.shared('/api/blackbox-research')`; installed Horizon source panel appended to existing `#hzObservationPanel`.

- [x] Read native owner-only route semantics, owner auth, script order and selected-workspace request rewrite rules.
- [x] Write Node tests expecting the exact shared GET route in Main and CC1–CC4.
- [ ] Add `/api/blackbox-research` to shared allowlist (GET only; no fallback).
- [ ] Append exactly tested module into existing `experience-ui.js` after `IcarusHorizon`; keep module copy equal.
- [ ] Append CSS responsive `.hz-origin-*` theme namespace.
- [ ] Verify test, syntax, no CSP/external dependency/regression and commit.

### Task 3 — Exact-native receipt parity, CI and handoff
**Files:** `tests_engine/test_research_horizon_evidence_origin.py`, this design/plan and `docs/agent-handoffs/HORIZON_NATIVE_EVIDENCE_ORIGIN_20261209.md`.

- [x] Write pytest wrapper invoking real Node behavioral suite and a native `blackbox.snapshot()` → JavaScript verification path on exact source releases.
- [ ] Verify Python/Node focused suites, full CI and actual source readback; report any missing hosted checks.
- [ ] Publish draft PR with exact head, existing related PR #614, issue #617, collision record and non-deployment boundary.
- [ ] Invite independent review. Do not force-merge or deploy working owner PC.
