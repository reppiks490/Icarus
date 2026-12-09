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

### Added operational building blocks (second phase)

`model_client.py` provides a loopback-only OpenAI-compatible model-decision transport (tested against a local scripted HTTP mock, not live inference). `agent_loop.py` provides a bounded typed decision loop with only `run_workflow` and verified `finish` actions. A deterministic model substitute drives a real owned application; the target model provider is **not connected**. `gateway_bridge.py` implements requester/worker identities and the canonical `/v1/work` delegation/transition shape using loopback authenticated HTTP; tests use a **mock of the gateway's protocol**, not a running owner or development Icarus gateway. `toolsmith.py` compiles restricted OpenAPI operations into versioned, non-overwritable manifest files, then a generated manifest runs successfully as an executable fixture adapter. No arbitrary code generation or external installation is implied.

Additional regression tests reject ambient HTTP proxies on both the application and gateway clients and prevent an idempotency key from silently creating a different effect when request material changes.

## Fresh verification record

- `python3 -m pytest -q tests_operational_arsenal`: **43 passed** on isolated Python 3.13 environment (second-phase complete isolated suite).
- `python3 -m compileall -q icarus_operational_arsenal`: exit 0.
- `node --check icarus_operational_arsenal/browser_extension/*.js` (iterated): exit 0.
- CLI demonstration (synthetic owned local app): output shows `first_attempt=expected_failure`, `first_output=ICARUS ALPHA`, `second_output=ICARUS BRAVO`, `qualification_state=qualified`; no network beyond localhost.
- TDD evidence: initial import failures when modules absent; deliberately failing GET recovery test prior to implementation correction; all tests rerun green.

## Explicitly NOT implemented or claimed

- Live native canonical Icarus gateway worker integration or live owner machine state. An authenticated command-gateway **client and protocol fixture** exist, but live integration is unverified.
- Real browser extension OS registration, full end-to-end installed native host qualification or mobile deployment.
- A *connected* LLM/model provider, unrestricted code-writing agent, external application/tool provider, or production account access. A bounded agent **protocol** is implemented and tested with a scripted backend. A declarative OpenAPI adapter **compiler** is implemented and tested against a local fixture; synthesis of unrestricted application integrations remains planned.
- A trusted network-facing grant issuer, identity attestation, signed operation receipts, cross-process lease fencing, concurrent browser session isolation, or recovery of orphaned native-host leases.
- Real provider recovery, broker authorization, order execution, license/entitlement changes, or production deployment.
- Running the entire canonical Icarus test suite, since this workspace did not have the full repository checkout; only the isolated new package was tested.

## Security and operational decisions

The fixture and gateway adapters only permit loopback HTTP, disable ambient proxies and refuse redirects. Fixture mutation receipts bind their idempotency keys to the request material. The native extension uses `activeTab` and an explicit tab-binding gesture; it dispatches only packaged fixed verbs, no runtime `eval`. The native queue must stay in owner-controlled filesystem storage, not a network-exposed shared directory. Grant objects are trusted local development inputs; do not expose their constructor or SQLite queue through an untrusted API. A new server-side grant issuer is a hard prerequisite for third-party or unattended use. Recorded work never changes execution authority for trading: `execution_authorized=false`, `production_decision_authorized=false`.

This branch is draft-only. Do not merge or deploy merely because the isolated tests pass. Use owner-actions live reservation/claim before touching `icarus_engine/server.py`, `dashboard.html` or any other shared surface; those paths have active concurrent work. No owner PC restart or broker arming was performed.

## First actions for the next agent

1. Inspect `coordination/START_HERE.md`, `coordination/ACTIVE.md`, `coordination/collisions.json`, and this handoff. Record new or cooperative session/claim if continuing another chat.
2. Fetch the exact PR head and inspect all package files; rerun the 43 isolated tests and the CLI demo. Check GitHub Actions on the exact head rather than extrapolating local results.
3. Add a trusted operation grant issuer attached to authenticated work items. Make a real development-gateway work item invoke the fixture workflow and return the result under the same work ID.
4. Connect a permitted model provider to the bounded decision backend; expand the existing OpenAPI toolsmith into a reviewed adapter builder using isolated source worktrees. Require valid results and independent review before registration.
5. Implement per-resource browser leases, safe reconnect and pending-action reconciliation. Register the native-messaging host on an authorized development machine and validate the Chrome extension through real native messages, not only injected DOM tests.
6. Implement the first account-independent real application integration in a development context, then measure verified task completion end-to-end. Never infer real provider access from an Arsenal catalogue record.

## Independent review focus

Scope forgery through an untrusted grant constructor; simultaneous native hosts targeting one SQLite queue; unintended application retries after worker death; DOM selector handling on dynamic pages/iframes; native host extension-ID registration; workflow/adapter manifest revision compatibility; trust of two unsigned local success receipts; and whether the named work-kind in Icarus gateway can carry an operational child without corrupting research-only semantics.

## Retained evidence

The controlling source architecture is `intelligence_gateway.py`, `intelligence_coordination.py`, `intelligence_delivery.py`, `intelligence_orchestration.py`, `intelligence_collaboration.py`, and ASCENDANCY's capability orchestrator documentation in `reppiks490/Icarus`. The owner's historical Arsenal invocation list describes candidate tools and connectors; it does not give this runtime access by name alone.

**Handoff state:** isolated operational prototype verified; GitHub review and full-system integration are separate qualification gates. Await owner-authorized integration scope and independent review before any production use.

## Latest additive phase — CLI operation and qualification (December 9, 2026)

- `python -m icarus_operational_arsenal agent-demo --state-dir <dir>` executes a scripted agent decision through the actual local fixture and returns a verified `AGENT BUILT` result. This is not an external AI provider call.
- `python -m icarus_operational_arsenal compile-adapter --spec <local OpenAPI JSON> --adapter-id <id> --output <manifest.json>` compiles strict `GET`/`POST` operation definitions into a *candidate* tool. The command deliberately does not contact the declared service, grant authority, or qualify the resulting adapter. It rejects undeclared servers and unsupported methods.
- The separate `LocalChatCompletionsBackend` transport has been exercised against an owned local HTTP mock implementing the chat-completions response contract; no live model installation has been verified.
- Local verification for this phase: `python3 -m pytest -q tests_operational_arsenal` passed **43** tests, including Chrome DOM action behavior and authenticated gateway contract fixture. `python3 -m compileall -q icarus_operational_arsenal` and JavaScript syntax checks passed.

These tasks are complete **only in the owned development test environment**; owner runtime adoption, browser native host installation, trusted grant issuance and real provider/model account binding remain unverified.
