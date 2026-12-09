# Horizon evidence admission implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Provide read-only source-aware observation-to-research relation gating without inventing links or touching reserved Horizon assets.

**Architecture:** A pure Python admission evaluator consumes a bounded observation, a relation claim, and an independently trusted whole-claim digest. A separate browser-only display projection accepts the backend verdict but cannot create authority. Independent Python and Node test suites protect the schema and fail-closed cases.

**Tech Stack:** Python standard library, JavaScript WebCrypto, Node `node:test`, pytest for tests.

**Spec:** `docs/superpowers/specs/2026-12-09-horizon-evidence-admission-design.md`

## Global Constraints

- Never edit reserved dashboard, Blackbox, server, trace, or PR #609 files.
- Read-only, no network, no broker or provider operations, no secrets or screenshots.
- Numeric clocks are nonnegative integer milliseconds <= `2**53 - 1`.
- No implication of production execution authority or independent research validation from display status.

## Review Focus

1. A changed workspace/engine/config/session/cursor must not be linked: Python context tests and JS digest mismatch tests.
2. Claim receipt id correct but claim modified: Python trusted whole-claim digest tamper test.
3. User-provided provenance without independent trusted digest: Python unverified test.
4. Future-issued or expired claim: Python temporal edge tests.
5. JavaScript with unavailable crypto or malformed verdict: JS fail-closed tests.

---

### Task 1: Pure Python admission evaluator

**Files:**
- Create: `tests_engine/test_research_evidence_admission.py`
- Create: `icarus_engine/research_evidence_admission.py`

**Interfaces:**
- Produces `canonical_sha256(value) -> str`, `evaluate(observation, claim=None, *, trusted_claim_sha256=None, now_ms=None) -> dict`.

- [x] Step 1: Write tests for hash identity, unlinked default, valid trusted synthetic claim and all Review Focus 1-4 cases. Include bounded parsing, bool clock and no authority.
- [x] Step 2: Run `python -m pytest -q tests_engine/test_research_evidence_admission.py` and observe ImportError/expected test failure (RED).
- [x] Step 3: Implement minimal bounded schema parsing, same-context relation, temporal policy and separately provided trusted digest, with explicit nonexecution flags.
- [x] Step 4: Re-run focused suite (38 passed; includes Node adapter suite when available); full upstream repository suite not mounted and not verified (GREEN for focused test only).
- [x] Step 5: Commit tested source and tests to isolated branch.

### Task 2: Browser presentation adapter

**Files:**
- Create: `tests_engine/test_evidence_admission_js.cjs`
- Create: `icarus_engine/evidence-admission.js`

**Interfaces:**
- Produces `globalThis.IcarusEvidenceAdmission.projectEvidenceAdmission(observation, serverVerdict)` as a Promise; Node CommonJS export mirrors it.

- [x] Step 1: Write async tests for unlinked, matching trusted backend verdict, stale observation digest, unsupported values and missing crypto; observe missing-module RED.
- [x] Step 2: Implement local schema/sha of observation and strictly read-only verdict projection; it does not mint or verify an upstream receipt.
- [x] Step 3: Run `node --test tests_engine/test_evidence_admission_js.cjs` (12 passed), then `node --check icarus_engine/evidence-admission.js` (exit 0).
- [x] Step 4: Commit tested source and tests to isolated branch.

### Task 3: Agent handoff and publication

**Files:**
- Create: `docs/agent-handoffs/HORIZON_EVIDENCE_ADMISSION_20261209.md`
- Create: this plan and linked design spec.

- [x] Step 1: Document contracts, exact current base and PR relationships, threat/trust model, how to run tests, deliberate non-integration, next implementation/test gates and blockers.
- [x] Step 2: Recheck the collision bus and exact GitHub base, stage only scoped text files and publish code-only branch.
- [x] Step 3: Open draft PR #614, verify published source blob SHA against local test tree, inspect exact GitHub head/CI (still pending), and publish central coordination HANDOFF/WAITING events. No full hosted suite pass claimed.
- [x] Step 4: Leave branch for review without merge/deployment, provider spend or owner-PC actions.

### Task 4: Session-safe asynchronous evidence projection hardening

**Files:**
- Modify: `icarus_engine/evidence-admission.js`
- Modify: `tests_engine/test_evidence_admission_js.cjs`

**Interfaces:**
- Produces `createEvidenceAdmissionSession(loadVerdict, onChange)` with `select(observation)`, `invalidate()`, `close()` methods.

- [x] Step 1: Write tests for out-of-order completion, explicit context invalidation, error fail-closed, close/logout, and caller mutation during a pending request.
- [x] Step 2: Remove the controller and run `node --test tests_engine/test_evidence_admission_js.cjs` to prove RED (7 passed / 5 failed).
- [x] Step 3: Restore and verify the minimal generation-token controller and frozen observation snapshot (12 passed / 0 failed).
- [x] Step 4: Run `python -m pytest -q tests_engine/test_research_evidence_admission.py` (38 passed); `node --check` and Python compile checks exit 0.
- [x] Step 5: Publish to draft PR #614; JS source blob and JS test blob confirmed equal to locally tested file identities.

**Remaining integration gates:** full ICARUS hosted suites, independently trusted source receipt producer, native auth route, and coordinated dashboard UI acceptance are NOT complete. Reference [issue #617](https://github.com/reppiks490/Icarus/issues/617).
