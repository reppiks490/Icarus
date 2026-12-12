# ICARUS Synthesis R1 Instrumentation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Construct and verify an offline synthetic instrument-selection and evidence-receipt vertical slice without modifying established ICARUS subsystem authority.

**Architecture:** Add a small stdlib-only package `icarus_engine/synthesis` with a public finite-world experiment planner, typed instrument compatibility gate, isolated deterministic evaluator, evidence admission and immutable receipts. Integrations to APEX and research systems are documented as proposed contracts only, not runtime wiring.

**Tech Stack:** Python 3.10+ standard library, `unittest`/pytest-compatible tests, canonical JSON SHA-256.

**Spec:** `docs/superpowers/specs/2026-12-09-synthesis-instrumentation-design.md`.

## Global Constraints

- New spending ceiling USD 0; no paid API calls, subscriptions, cloud jobs, schedules, provider requests or PC workload admission.
- Synthetic data only; bounded CPU and serial deterministic execution; no dependency installation.
- Live broker arming, deployment, production promotion, existing owner/runtime edits and credentials are off limits.
- Do not claim empirical benefit, causal discovery, independent reviewer signoff, or deployment from synthetic fixtures.
- Immutable coordination PLAN published first; additive paths only, separate branch, draft PR and review/CI gates.
- Pin model vocabulary and source reference; duplicate ancestry, future evidence, malformed units, and unauthorized operations fail closed.

## Review Focus

1. A duplicate ancestry identifier hidden in a multi-record sequence must still trigger rejection (Task 2 tests).
2. An observation received after cutoff, even if observed before it, must fail (Task 2 tests).
3. Unknown count values or an unregistered probe must not be coerced into a meaningful outcome (Task 2 tests).
4. A cost budget below two must never claim the four alternatives are distinguished (Task 1 tests).
5. Receipt corruption or an attempt to overwrite a different valid receipt at the same path must fail (Task 3 tests).

## File map

- `icarus_engine/synthesis/__init__.py`: documented public entrypoints.
- `icarus_engine/synthesis/kernel.py`: public registered models, operation contracts, bounded search and posterior.
- `icarus_engine/synthesis/challenge.py`: private synthetic evaluator, evidence admission, counterexample minimization, frozen run and receipt I/O.
- `icarus_engine/synthesis/__main__.py`: offline command-line runner.
- `tests_engine/test_research_synthesis_slice.py`: unit and replay qualification tests.
- `docs/icarus/SYNTHESIS_HANDOFF.md`: reproducibility, integration matrix, limitations, status, agent assignments.
- `docs/icarus/SYNTHESIS_RESEARCH.md`: research lineage and falsifiable future work.

### Task 1: Typed vocabulary and bounded experiment planning

**Files:** `icarus_engine/synthesis/kernel.py`, `icarus_engine/synthesis/__init__.py`, `tests_engine/test_research_synthesis_slice.py`.

**Interfaces:** Produce `MODEL_PREDICTIONS`, `PROBE_OPERATIONS`, `adapter_operation()`, `compose_probe(probe, *, budget)`, `rank_probe_sets(*, budget, max_probes)`, `posterior_candidates(observations)` and `digest_payload(payload)`.

- [ ] Write failing tests asserting known probes, matching adapter, rejected authority/unit/visibility and no budget overflow; verify RED with `python -m unittest discover -s tests_engine -p test_research_synthesis_slice.py -v`.
- [ ] Implement minimal typed operation contracts and bounded deterministic subset scoring; rerun to verify GREEN.
- [ ] Add tests asserting `x,z` distinguishes all four registered hypotheses under cost 2 while `xz` remains two-way ambiguous and cost 1 cannot distinguish all; verify RED then GREEN.
- [ ] Commit this independent unit to the isolated branch and record readback SHA.

### Task 2: Isolated evaluator, observation admission and negative minimization

**Files:** `icarus_engine/synthesis/challenge.py`, `tests_engine/test_research_synthesis_slice.py`.

**Interfaces:** Produce `SyntheticEvaluator.observe(probe)`, `admit_observation(observation, *, cutoff, seen_ancestry)`, `minimize_duplicate_counterexample(records, *, cutoff)` and `run_challenge(*, hidden_world, cutoff, seed, source_ref)`.

- [ ] Write failing tests for separate hidden evaluator instances, strict calibrated count-to-binary conversion, missing evidence, future receipt, duplicated ancestry, unregistered measurement and unauthorized op; verify RED.
- [ ] Implement minimal admission and deterministic evaluator, then verify GREEN.
- [ ] Add a 3-record duplicate ancestry negative case and test reduction to two decisive records; verify RED then GREEN.
- [ ] Commit code/tests with observed command output.

### Task 3: Content-addressed immutable receipt and CLI

**Files:** `icarus_engine/synthesis/challenge.py`, `icarus_engine/synthesis/__main__.py`, `tests_engine/test_research_synthesis_slice.py`.

**Interfaces:** Produce `run_challenge(...) -> dict`, `verify_receipt(receipt) -> bool`, `write_receipt(path, receipt) -> bool`; CLI `python -m icarus_engine.synthesis --source-ref <pin> --output <path>`.

- [ ] Write failing tests for deterministic repeat, tampering, conflicting overwrite, idempotent writes, blocked resource cap, receipt no live authority, and equal-budget benchmark; verify RED.
- [ ] Implement receipt hashing, bounded JSON I/O and offline CLI; rerun to verify GREEN.
- [ ] Run complete focused test command and two CLI invocations; verify SHA-256 stability and file bytes.
- [ ] Commit implementation and tests with exact command and output evidence.

### Task 4: Research and durable agent handoff

**Files:** `docs/icarus/SYNTHESIS_HANDOFF.md`, `docs/icarus/SYNTHESIS_RESEARCH.md`, plan and design docs.

**Interfaces:** Documentation links to frozen artifact identity, actual measured test results, no unsupported integration claims, reviewer todo, next owned paths.

- [ ] Document status, decisions, known flaws, reproduction, benchmark limitations, exact source provenance and authority mapping.
- [ ] Check files against current reviewer and coordination state; publish source and docs on isolated branch.
- [ ] Read back GitHub file blobs and verify against local `git hash-object` identities; update status ledger and draft PR.
- [ ] Re-run focused tests after final changes; open independent-review handoff; leave PR draft and no merge.

## Workstream sequencing

Task 1 precedes Task 2, which precedes Task 3. Research literature inspection, authority checks, integration boundary documentation, and coordination/agent handoff are independent of tests and can proceed in parallel. No shared code file may have concurrent writers. The user explicitly chose immediate native execution with Superpowers; this plan records implementer judgments rather than further owner consent.
