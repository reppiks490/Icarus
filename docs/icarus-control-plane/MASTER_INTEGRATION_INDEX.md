# ICARUS Master Integration Index — 2026-09-24

This is the compact canonical handoff for the work completed across the ICARUS GitHub/control-plane, OMNIVISION, market-data provenance, subsystem-boundary, and provider-admission lanes on 2026-09-23/24.

The repository remains the source of truth. This document points to immutable revisions and verified evidence; it does not convert chat summaries into implementation authority.

## Authority split

- repository_write_authorized: true for this handoff/update
- live_trading_execution_authorized: false
- broker/order authority: false
- research promotion authority: fail-closed
- Pulse rewrite: prohibited
- synthetic bars as empirical evidence: prohibited
- invented trainer slots/features: prohibited

Engineering write permission MUST NOT be interpreted as live-trading permission.

## Canonical ICARUS baseline

Default branch:
- repo: `reppiks490/Icarus`
- branch: `main`
- immutable revision: `007e70189945b8e112904cf92b2b1a12e43792d6`

Main is intentionally not treated as equivalent to later stacked research/control branches.

## Current integration branches

### PR #17 — durable handoff/control-plane evidence
- branch: `chatgpt/icarus-control-plane-handoff-20260924`
- prior head: `c1c331a7a743bcad3dc1e7128eb5cb6f61ac8225`
- purpose: durable subsystem/control-plane handoff
- state: documentation/evidence package
- base: `main`

### PR #18 — repo-verifiable S1->S5 receipt chain
- branch: `chatgpt/icarus-control-plane-runtime-20260924`
- head: `76569e1962e721b0f4dc973df21358f40c31ce81`
- purpose: deterministic control-receipt verification and fail-closed policy-chain validation
- state: implemented on stacked branch; final-head CI evidence outstanding
- IMPORTANT: CI on this PR head was made green by moving global `--root` before the plant subcommand. That historical workaround is superseded in the local worktree by a repaired subcommand-local `--root` option, with regressions for both invocation orders (`tests_engine/test_plant.py`; 2 passed 2026-12-03). The PR head itself is unchanged.

### PR #19 — point-in-time market-data vintage preservation
- branch: `chatgpt/icarus-data-vintage-20260924`
- head: `e05c122f7a8e5501d98251c7449cbe7ce3ec6dda`
- verified Actions run: `36065964176` = success
- purpose: preserve observations/revisions before canonical CSV history mutation
- state: implemented + green on stacked branch
- residual hardening: append-only SQLite semantics were not a cryptographic verification chain at the PR #19 head; deterministic head verification and an explicit as-of reconstruction are now implemented on the separate local branch `freebuff/icarus-reliability-audit-and-claim` at `7ef8a423a9dfdf28db14b41627d96484db3460e5`.
- local continuation: **VERIFIED_LOCAL**; see `docs/handoffs/ICARUS_VINTAGE_CHAIN_CODEX_HANDOFF_20261203.md`. External signature/venue attestation and automatic strategy/backtest consumption remain open.

### OMNIVISION v2
- branch: `codex/exotic-research-loop`
- current head observed: `9f3c792d44fd9142e0b98676224dfe50d740db3b`
- head message: `Codex: plan OMNIVISION v2 Stage 1 control plane`
- Stage-0 verified commit/run evidence:
  - Actions `36071102061` — OMNIVISION Stage 0 — success
  - Actions `36071102460` — native tests — success
  - both ran at `511814e1d4f4a2527abaa3b6e3472a66df666281`
- Stage 0 status: VERIFIED GO on its stated temporal/boundary scope
- Stage 1 status: PARTIAL — capability registry, provenance DAG, trial ledger and admission evaluator are implemented and pass 101 focused tests; the plan/code reconciliation is complete (implemented `capability_id`/`valid_from`), and the governed `control_store.py`/`gateway.py` path is explicitly deferred
- Stage 1 plan: `docs/superpowers/plans/2026-09-24-omnivision-v2-stage1-trust-substrate.md` (reconciled counterpart; `2026-09-24-omnivision-v2-stage1-control-plane.md` is superseded)
- Stage 1 scope: source capability registry + provenance DAG + search-aware trial ledger + governed admission; the ledger-writing evidence gateway is deferred
- Stage 1 boundary: no provider adapters, no live execution; see `EVIDENCE_FINDINGS_LEDGER.md` F-005 and `GAP_AND_GOAL_REGISTRY.md` OMN-1

## Sibling repositories

### AION
- repo: `reppiks490/aion-parallax-research`
- pinned evidence head: `12a7cb8ef99e84ce50b766db0aea1592b3906f80`; observed head `60954aa2c241612f464fcd5e8dc3d636d2e3e3dd` on 2026-12-03
- open proof obligation: replay-significant `source_gap_history` is not authenticated by the main integrity chain. Revalidated at `60954aa2`: immutable triggers exist, but gap history is still outside `verify_chain`; defect persists.

### DAEDALUS
- repo: `reppiks490/daedalus-research-os`
- pinned evidence head: `74ad94149b02ddd3f69d535ee5fdc00c1fdbe096`; observed head `b40ac86cfac985aaeb641ce845f2c24aefcbda6b` on 2026-12-03
- open proof obligation: protected-holdout exposure identity is snapshot-SHA keyed without a proven stable logical-source lineage across append-only descendants. Revalidated at `b40ac86c`: still `source_sha256`-keyed, no lineage module; defect persists.

### ARGUS / ATHENA / NEXUS / ORACLE
**NEXUS is present in this repository** at `icarus_engine/native_subsystems/_divine/nexus/` (contracts, source-health tracking, tests, and `subsystem_connections` wiring). Focused run 2026-12-03: **20 passed, 1 skipped, 21 collected**. Its contract/version and admission semantics still need verification; presence is not authority.

No canonical code tree was found for ARGUS, ATHENA or ORACLE during the 2026-12-03 discovery pass; only code-atlas and MCP evidence events were observed. They remain fail-closed until canonical repository + immutable revision + ownership/contracts are established.

## Highest-value verified findings

1. **CLI contract repaired locally**
   - The PR #18 CI workaround used `icarus-plant --root DIR setup`.
   - The local worktree now accepts the documented `icarus-plant setup --root DIR` form while retaining the global form.
   - Verified 2026-12-03: `test_plant_cli_setup_accepts_root_after_subcommand` and `test_plant_cli_setup_writes_next_txt` both pass.
   - Classification: VERIFIED_LOCAL; Windows run `47069337858` passed at `3f2ee16a`, while the workflow itself remains reserved under H1.

2. **Disconnected multi-automation control plane**
   - independent S1..S5 automations did not have guaranteed authoritative same-cycle handoff transport.
   - durable design: one sequential S1->S5 cycle with one policy epoch, one pinned snapshot, one evidence chain.

3. **Point-in-time market-data provenance**
   - PR #19 now records observations/revisions before canonical-history merge.
   - first captured observation is not falsely labelled vendor-original publication.
   - provenance failure blocks canonical overwrite.

4. **OMNIVISION temporal integrity**
   - Stage 0 now carries executable tests for non-reused walk-forward folds and decision-time availability boundaries.
   - Stage 1 must build source capability/version state, explicit provenance DAG, and complete search/trial accounting before provider breadth expands.

5. **Provider capability is state, not installation**
   - installed connector != reachable connector != entitled data != authoritative evidence.
   - provider availability must be represented explicitly and historically.

6. **Evidence independence**
   - two vendors relaying the same upstream source are derived/duplicate evidence, not independent confirmation.

7. **Research authority**
   - descriptive correlation != strategy.
   - backtest != proof.
   - holdout/calibration contamination blocks promotion.
   - uncertainty may never increase authority.

## Reported prior-loop work not yet reconciled as canonical merged implementation

The overnight conversations also reported AEGIS hardening batches, isolated integrity tests, and broader subsystem research. Those reports are useful evidence leads but MUST NOT be called merged/current until their canonical repository locations and revisions are pinned and revalidated.

## Read next

1. `GAP_AND_GOAL_REGISTRY.md` / `.json` — consolidated status and next actions
2. `INTEGRATION_MANIFEST.json`
3. `CONNECTION_CONTRACTS.md`
4. `EVIDENCE_FINDINGS_LEDGER.md`
5. `PROVIDER_CAPABILITY_SNAPSHOT.json`
6. `NEXT_CONNECTION_SEQUENCE.md`
7. `HANDOFF_STATE.json`
8. `UNIFIED_CYCLE_RUNBOOK.md`
9. `SUBSYSTEM_ROTATION_FINDINGS.md`
10. `../handoffs/ICARUS_VINTAGE_CHAIN_CODEX_HANDOFF_20261203.md` — current local vintage/as-of continuation

## Integration rule

A component may connect only when:
- canonical implementation location is known,
- immutable revision is pinned,
- owned inputs/outputs are explicit,
- timing and provenance semantics are explicit,
- uncertainty/failure semantics are explicit,
- deterministic replay expectations are stated where applicable,
- required tests pass,
- no open load-bearing conflict invalidates the boundary,
- live trading authority remains false unless separately and explicitly changed.
