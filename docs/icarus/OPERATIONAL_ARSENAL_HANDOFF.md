# ICARUS Operational Arsenal — agent handoff (2026-12-09)

## Mission and owner intent

The owner rejected an evidence collector as too weak. This project must give Icarus operational abilities: manipulate supported applications, create and repair integrations, build software, run tests/experiments, coordinate workers, and compile successful procedures into reusable tools. Do **not** reduce the target to a dashboard, scraping tool or research collector.

## Current artifact and location

- Canonical repository: `reppiks490/Icarus`.
- Source baseline consulted: `main` commit `85a069f6c45273c8a6c2ce350b23a9129d80eb76` (moving base, not a runtime qualification).
- New branch: `chatgpt/operational-arsenal-20261209`.
- Project spec: `docs/superpowers/specs/2026-12-09-operational-arsenal-design.md`.
- Work plan: `docs/superpowers/plans/2026-12-09-operational-arsenal.md`.
- Implementation: additive `icarus_operational_arsenal/`, `tests_operational_arsenal/`.
- Coordination: `reppiks490/icarus-owner-actions`, session `chatgpt-20261209-operational-arsenal-1534`.
- No changes to existing dashboard/server, broker, research receipts, engine state, provider credentials, mobile gateway or workflows.

## What actually works in the isolated test environment

The stdlib fixture is a running loopback HTTP application backed by SQLite. With a strict local scoped grant, an adapter creates a persisted project, uploads content, executes a deterministic job, and retrieves the output. The runner journal makes completed steps idempotent on rerun. A missing step capability rejects the entire mission before mutations. Interrupted mutations reconcile through fixture receipts or remain `outcome_unknown`; interrupted GET steps can retry. An intentionally incorrect adapter endpoint fails; the corrected version succeeds twice with different inputs, permitting the workflow to be qualified as a reusable local skill.

A separate browser queue enforces explicit origins, verbs, grants and idempotency. Its native host implements Chrome's little-endian length-prefixed messaging protocol. A Manifest V3 extension contains a popup to explicitly bind the current tab, a background service worker, and fixed DOM commands. The DOM actions are exercised by a real Chromium Playwright browser test; the native transport is tested using framed messages and SQLite; **a real installed Chrome native host was not exercised**.

## Fresh verification record

- `python3 -m pytest -q tests_operational_arsenal`: **20 passed** on isolated Python 3.13 environment.
- `python3 -m compileall -q icarus_operational_arsenal`: exit 0.
- `node --check icarus_operational_arsenal/browser_extension/*.js` (iterated): exit 0.
- CLI demonstration (synthetic owned local app): output shows `first_attempt=expected_failure`, `first_output=ICARUS ALPHA`, `second_output=ICARUS BRAVO`, `qualification_state=qualified`; no network beyond localhost.
- TDD evidence: initial import failures when modules absent; deliberately failing GET recovery test prior to implementation correction; all tests rerun green.

## Explicitly NOT implemented or claimed

- Native canonical Icarus gateway worker integration or live owner machine state.
- Real browser extension OS registration, full end-to-end installed native host qualification or mobile deployment.
- Any LLM planner, adapter synthesis agent, automated code writer, external tool provider, or production account access. The programmable workflow implementation is deterministic; generated workflow qualification is demonstrated, but tool-code generation remains planned.
- A trusted network-facing grant issuer, identity attestation, signed operation receipts, cross-process lease fencing, concurrent browser session isolation, or recovery of orphaned native-host leases.
- Real provider recovery, broker authorization, order execution, license/entitlement changes, or production deployment.
- Running the entire canonical Icarus test suite, since this workspace did not have the full repository checkout; only the isolated new package was tested.

## Security and operational decisions

The fixture adapter only permits loopback HTTP and refuses redirects. The native extension uses `activeTab` and an explicit tab-binding gesture; it dispatches only packaged fixed verbs, no runtime `eval`. The native queue must stay in owner-controlled filesystem storage, not a network-exposed shared directory. Grant objects are trusted local development inputs; do not expose their constructor or SQLite queue through an untrusted API. A new server-side grant issuer is a hard prerequisite for third-party or unattended use. Recorded work never changes execution authority for trading: `execution_authorized=false`, `production_decision_authorized=false`.

This branch is draft-only. Do not merge or deploy merely because the isolated tests pass. Use owner-actions live reservation/claim before touching `icarus_engine/server.py`, `dashboard.html` or any other shared surface; those paths have active concurrent work. No owner PC restart or broker arming was performed.

## First actions for the next agent

1. Inspect `coordination/START_HERE.md`, `coordination/ACTIVE.md`, `coordination/collisions.json`, and this handoff. Record new or cooperative session/claim if continuing another chat.
2. Fetch the exact PR head and inspect all package files; rerun the 20 isolated tests and the CLI demo. Check GitHub Actions on the exact head rather than extrapolating local results.
3. Add a trusted operation grant issuer attached to authenticated work items. Make a real development-gateway work item invoke the fixture workflow and return the result under the same work ID.
4. Add a configured tool-calling model adapter and a builder worker that produces a candidate adapter under an isolated worktree, with tests/review before registration.
5. Implement per-resource browser leases, safe reconnect and pending-action reconciliation. Register the native-messaging host on an authorized development machine and validate the Chrome extension through real native messages, not only injected DOM tests.
6. Implement the first account-independent real application integration in a development context, then measure verified task completion end-to-end. Never infer real provider access from an Arsenal catalogue record.

## Independent review focus

Scope forgery through an untrusted grant constructor; simultaneous native hosts targeting one SQLite queue; unintended application retries after worker death; DOM selector handling on dynamic pages/iframes; native host extension-ID registration; workflow/adapter manifest revision compatibility; trust of two unsigned local success receipts; and whether the named work-kind in Icarus gateway can carry an operational child without corrupting research-only semantics.

## Retained evidence

The controlling source architecture is `intelligence_gateway.py`, `intelligence_coordination.py`, `intelligence_delivery.py`, `intelligence_orchestration.py`, `intelligence_collaboration.py`, and ASCENDANCY's capability orchestrator documentation in `reppiks490/Icarus`. The owner's historical Arsenal invocation list describes candidate tools and connectors; it does not give this runtime access by name alone.

**Handoff state:** isolated operational prototype verified; GitHub review and full-system integration are separate qualification gates. Await owner-authorized integration scope and independent review before any production use.
