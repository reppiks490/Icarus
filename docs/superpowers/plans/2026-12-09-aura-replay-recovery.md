# AURA Replay Recovery Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Execute and retain a bounded, cost-aware native LOW_FIDELITY_REPLAY stage after AURA scientific null tests.

**Architecture:** Pure, chronological deterministic replay isolated from I/O; small SQLite ledger binds reports to candidate and replay input; an explicit adapter submits the existing native evaluator receipt. Historical enrollment fails closed.

**Tech Stack:** Python >=3.10 standard library, pytest, existing `icarus_engine.ascendancy` evaluator and AURA source-reader.

**Spec:** `docs/superpowers/specs/2026-12-09-aura-replay-recovery-design.md`

## Global Constraints
- Paper/research only. No live or broker authority.
- Source input max 2,097,152 bytes and 4,096 bars. Receipt and report max 262,144 bytes.
- Only signed `synthetic_fixture` source; real-data authority stays blocked.
- No source-free reexecution, double charge, or silent null/invalid evidence promotion.

## Review Focus
- Changes to a future close must not alter earlier scores/trades (Task 1).
- Fees and slippage on both sides, including opening drawdown (Task 1).
- A late-arriving bar must refuse a missed next-bar opportunity (Task 1).
- Database missing/tampered/mismatched source must refuse without duplicate submission (Task 2).
- Unsupported historical data must refuse even when registration contains misleading `development` (Task 2).

### Task 1: Deterministic, research-only replay model
**Files:** Create `icarus_engine/ascendancy/aura_replay_stage.py`; Test `tests_engine/test_aura_replay_stage.py`.
**Interfaces:** `measure_replay(tape:dict, mechanism:dict, request:dict)->dict`.
- [ ] Write positive, negative and timing/cost tests before implementation.
- [ ] Run red tests and inspect missing import or behavior.
- [ ] Implement strict parsing, next-bar model, baseline/cost-stress and scoped verdict.
- [ ] Run green tests; check future mutation and adverse-price controls.
- [ ] Commit tested task.

### Task 2: Crash-safe receipt and native evaluator transition
**Files:** Modify `icarus_engine/ascendancy/aura_replay_stage.py`; Test `tests_engine/test_aura_replay_stage.py`.
**Interfaces:** `run_candidate(base_dir, *, evaluator, data_root, dataset_allowlist, candidate_id)->dict`.
- [ ] Write red tests for source removal retry, tampered report, invalid stage, real-data refusal.
- [ ] Implement registered safe tape read through AURA's existing descriptor-relative reader, immutable SQLite artifact, native `EvaluatorCascade.record` submission and verified idempotent readback.
- [ ] Run focused and integration tests on the actual Icarus checkout/CI.
- [ ] Commit tested task.

### Task 3: Operator CLI and documentation
**Files:** Modify `icarus_engine/ascendancy/aura_replay_stage.py`; Create `docs/icarus/AURA_REPLAY_RECOVERY.md`.
- [ ] Add CLI help and structured output/refusal test.
- [ ] Implement explicit command and bounded JSON output; no scheduler.
- [ ] Run help, focused and applicable `tests_engine` suites.
- [ ] Commit final code/docs and create a PR for current main after review.