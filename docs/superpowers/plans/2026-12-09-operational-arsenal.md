# Operational Arsenal Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver operational capabilities that alter selected application state, repair a broken adapter, qualify a reusable workflow, and provide a user-bound browser command transport.

**Architecture:** Extend Icarus additively: scoped mission runner + durable SQLite journal + versioned HTTP adapter + owned fixture application + browser queue and native-messaging companion. Do not modify canonical dashboard, gateway, broker or shared engine paths in this isolated slice.

**Tech Stack:** Python stdlib 3.10+, SQLite, Manifest V3 browser extension JavaScript, pytest and Playwright Chromium for tests.

**Spec:** `docs/superpowers/specs/2026-12-09-operational-arsenal-design.md`

## Global Constraints

- Icarus main source inspected at `85a069f6c45273c8a6c2ce350b23a9129d80eb76`; refresh base and owner-actions claim before integration.
- Preserve `execution_authorized=false` and `production_decision_authorized=false` for Icarus trading/research authority.
- No actual user Plant restart, live broker arming, provider spend, deployment, plaintext credentials or shared-file overwrite.
- A mission succeeds only after its selected application or code result is verified, not because a task was delivered.

## Review Focus

1. A dropped browser connection after a click leaves outcome unknown; no automatic repeat.
2. An interrupted read-only call can be replayed; a possibly completed mutation requires durable reconciliation.
3. An ungranted operation later in a workflow blocks execution *before* the first mutation.
4. An HTTP adapter cannot redirect to another origin or inject a dynamically supplied host/path.
5. A tool qualified on a local fixture is not automatically qualified for a real account/provider.

## Task 1: Operation permissions and durable journal

**Files:** `icarus_operational_arsenal/contracts.py`, `journal.py`, `tests_operational_arsenal/test_arsenal.py`.

**Interfaces:** `Grant.authorize(capability, resource, mutation)`, `normalize_workflow(workflow)`, `OperationJournal.start_mission(...)`, `.start_step(...)`, `.finish_step(...)`.

- [x] Write denial, duplicate step, bad reference and journal replay tests.
- [x] Confirm red when package/methods are absent.
- [x] Implement scoped grants, JSON-only workflow grammar and SQLite step journal.
- [x] Run the focused suite and verify permission tests pass.

## Task 2: Owned application and versioned HTTP adapter

**Files:** `fixture_app.py`, `adapters.py`, `runner.py`, `skills.py` and integration tests.

**Interfaces:** `make_fixture_server(db_path, api_key)`, `HttpApplicationAdapter(base_url, api_key, manifest).invoke(...)`, `WorkflowRunner.run(mission_id,workflow,inputs)`, `SkillRegistry.qualify(...)`.

- [x] Test real project creation, content upload, job execution, output retrieval, idempotent rerun, broken route and two-input skill qualification.
- [x] Confirm the missing implementation is red.
- [x] Implement owned fixture and deterministic runner with readback and versioned adapters.
- [x] Confirm green; add a failing read-only-resume test, then fix and verify red-to-green.

## Task 3: Browser command queue and companion extension

**Files:** `browser_queue.py`, `native_host.py`, `browser_extension/manifest.json`, `worker.js`, `dom-actions.js`, `popup.html`, `popup.js`; browser/transport tests.

**Interfaces:** `BrowserJobQueue.enqueue/claim/complete/interrupt`, native messaging `read_frame/write_frame/serve`, DOM commands `dom.read/fill/click/verify`.

- [x] Test exact-origin grants, idempotent jobs, scope refusal and unknown interrupted actions.
- [x] Confirm missing browser queue is red.
- [x] Implement SQLite transport, native-message framing and selected-tab extension handlers.
- [x] Run native framing tests, Node syntax checks, and real Chromium DOM action tests.

## Task 4: Runnable demonstration and handoff

**Files:** `__main__.py`, `README.md`, `tests_operational_arsenal/test_cli_demo.py`, this plan and the handoff.

- [x] Test CLI creating/repairing a broken adapter and qualifying two distinct outputs; confirm failure before CLI exists.
- [x] Implement `python -m icarus_operational_arsenal demo --state-dir <directory>`.
- [x] Run offline verification and record exact output; package branch for independent review.
- [ ] Integration with live authenticated Icarus development gateway, actual installed native host, configured model worker, and real provider adapters: **future work**.

## Verification evidence (local isolated package)

- `python3 -m pytest -q tests_operational_arsenal` — **43 passed**, new full-suite run (December 9, 2026).
- `node --check` for each packaged extension JavaScript — exit 0.
- `python3 -m compileall -q icarus_operational_arsenal` — exit 0.
- `python3 -m icarus_operational_arsenal demo --state-dir /mnt/data/icarus-arsenal-demo` — exit 0; stale adapter fails as expected, repaired adapter returns `ICARUS ALPHA` and `ICARUS BRAVO`, registered skill state qualified.
- One local author self-review; **no independent code-review agent**, canonical full-suite test or installed owner-browser test is claimed.

## Task 5: Bounded decision protocol, gateway binding and adapter compiler

**Files:** `icarus_operational_arsenal/agent_loop.py`, `model_client.py`, `gateway_bridge.py`, `toolsmith.py`, updated `__main__.py` and tests `test_agent_loop.py`, `test_agent_demo.py`, `test_gateway_bridge.py`, `test_toolsmith.py`, `test_security_regressions.py`, `test_model_adapter.py`.

**Interfaces:** `OperationalAgent(runner).run(mission_id, objective, model)`, `CommandGatewayClient(base_url, token)`, `OperationalWorkBridge(author, worker, runner).run(...)`, `compile_openapi_adapter(document, adapter_id)`, `publish_candidate_manifest(manifest, path)`.

- [x] Test permission refusals, impossible completion, bounded decision rounds and executed fixture application; verify missing-module failures before implementation.
- [x] Implement a tool-calling agent decision protocol with a deterministic test backend; no provider calls or arbitrary shell.
- [x] Test canonical work-creation/transition shape against a local authenticated mock gateway; implement a loopback-only client and bridge without extending existing Icarus research authority.
- [x] Test restricted OpenAPI adapter generation, duplicate operation rejection and immutable candidate publication; implement a declarative compiler and execute its output on a real owned fixture app.
- [x] Run full isolated suite and security regressions (ambient-proxy removal and conflicting idempotency keys): **43 passed**.
- [ ] Connect the gateway adapter and a real model provider (transport mock is tested) on a qualified Icarus development checkout; review and verify independently before merge.

## Next engineering implementation order

1. Authenticated operation issuer and persisted grants; non-forgeable worker identity and resource scope.
2. Exercise the existing command-gateway binding on a real qualified development gateway with a private development DB (currently tested only against a contract mock).
3. Connect a model provider to the existing bounded decision loop; extend the OpenAPI compiler with reviewed code-worker adapter generation.
4. Production-grade browser resource lease fencing, native host registration, manifest/extension identity verification and Chromium end-to-end run.
5. Target-specific live application adapter qualification; CI wiring and owner-approved rollout, no implicit production authorization.

## Task 6: Explicit CLI entry points for the new agent and adapter builder

**Files:** Modify `icarus_operational_arsenal/__main__.py`, `README.md`; test `tests_operational_arsenal/test_cli_extended.py`.

**Interfaces:** `main(["agent-demo","--state-dir",...])`, `main(["compile-adapter","--spec",...,"--adapter-id",...,"--output",...])`.

- [x] Write tests demonstrating CLI agent execution and materialized OpenAPI candidate; observe argparse missing-command failure before implementing.
- [x] Expose both commands without altering the existing deterministic `demo` path.
- [x] Verify both CLI tests, then all 43 isolated tests and Python/JS syntax checks.
- [ ] Wire an actual permissioned Icarus development worker and a real model or application connection; no live deployment implied by the scripted demo.
