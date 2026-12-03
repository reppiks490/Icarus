# ICARUS Next Connection Sequence

This is the preferred integration order for future agents. Do not skip a gate because a later subsystem is more interesting.

## 0. Preserve current verified baselines
Pin:
- ICARUS main `007e70189945b8e112904cf92b2b1a12e43792d6`
- PR #18 head `76569e1962e721b0f4dc973df21358f40c31ce81`
- PR #19 head `e05c122f7a8e5501d98251c7449cbe7ce3ec6dda`
- OMNIVISION current planning head `9f3c792d44fd9142e0b98676224dfe50d740db3b`
- AION `12a7cb8ef99e84ce50b766db0aea1592b3906f80`
- DAEDALUS `74ad94149b02ddd3f69d535ee5fdc00c1fdbe096`

## 1. Preserve the repaired plant public CLI contract
Status: **REPAIRED / VERIFIED_LOCAL** (2026-12-03).
`icarus_plant/cli.py` supports `--root` both before and after the subcommand.
Verified locally:
- `tests_engine/test_plant.py::test_plant_cli_setup_accepts_root_after_subcommand`
- `tests_engine/test_plant.py::test_plant_cli_setup_writes_next_txt` (global form)

Remaining: run the reserved Windows/CI plant lane when H1 is released; keep the doctor smoke gate. Do not restore the workaround-only path or duplicate the parser.

## 2. Complete OMNIVISION Stage 1 audit and CI after the plan/code reconciliation
Reconciled plan:
`docs/superpowers/plans/2026-09-24-omnivision-v2-stage1-trust-substrate.md`

The older `docs/superpowers/plans/2026-09-24-omnivision-v2-stage1-control-plane.md` is superseded; do not execute it.

Status: **PARTIAL / PLAN_RECONCILED** (2026-12-03). The capability registry, provenance DAG, trial ledger and admission evaluator are implemented; 101 focused tests and 148 total OMNIVISION tests pass. The plan now points to the reconciled counterpart, `docs/superpowers/plans/2026-09-24-omnivision-v2-stage1-trust-substrate.md`, which names the implemented `capability_id`/`valid_from` contract. The older `control_store.py`, `gateway.py`, `test_omnivision_gateway.py`, `version_id` and `available_at` plan is superseded; those surfaces are **explicitly deferred**, not silently reimplemented.

Next order:
1. run Stage-1 integration + Python matrix + native CI
2. audit/checkpoint
3. only then, with an owner decision, revisit the governed store/gateway against the reconciled contract

No real provider adapter in Stage 1. No Stage 1 artifact grants live execution.

## 3. Strengthen market-data vintage provenance
Status: **LOCAL SLICE COMPLETE** on `freebuff/icarus-reliability-audit-and-claim` at `7ef8a423a9dfdf28db14b41627d96484db3460e5`; PR #19 remains the stacked baseline.
Completed locally:
- authenticated SHA-256 chain and persisted head verification
- tamper, truncation, erasure, schema, and malformed-data regressions
- deterministic `as_of` reconstruction with cutoff-scoped view digest
- canonical-history protection against replay output overwrite
- future-bar rejection and explicit first-captured-vs-original-publication limits

Remaining before automatic use:
- external signature/venue attestation decision
- owner-approved wiring into strategy/backtest replay with frozen-input semantics
- Windows CI coverage when the reserved workflow is released

Reference: `docs/handoffs/ICARUS_VINTAGE_CHAIN_CODEX_HANDOFF_20261203.md`.

## 4. Fix AION integrity in owning repo
- failing tamper test first
- authenticate gap-history transitions
- verify replay failure closes on mutation/deletion/reordering

## 5. Fix DAEDALUS lineage in owning repo
- stable source lineage ID
- snapshot ancestry relation
- append-only descendant regression
- mutated/reordered descendant fail-closed mapping
- no holdout recycling

## 6. Recover missing subsystem ownership
Search/recover canonical:
- ARGUS
- ATHENA
- NEXUS
- ORACLE

Do not create replacements until owner/canonical absence is proven and an explicit design decision authorizes replacement.

## 7. Connect providers only after Stage 1
Each adapter must satisfy SourceCapability + relevance + timing + revision + provenance + negative-control tests.

Initial preference:
- sources with strong point-in-time semantics,
- sources with unique information value,
- sources whose upstream identity is known,
- sources with reproducible historical access.

Avoid connector-count maximization.

## 8. Rebuild empirical qualification
Before performance promotion:
- clean calibration split
- untouched evaluation/holdout
- strict chronology
- purging/embargo where needed
- costs/slippage/latency
- search-space accounting
- multiple-testing controls
- walk-forward stability
- ablations
- reproducible artifact hashes

## 9. Then connect supervisory/research systems
Only after canonical contracts exist:
- AION time/replay evidence
- DAEDALUS research evidence
- ARGUS microstructure
- ATHENA uncertainty/advisory
- NEXUS/ORACLE roles once verified
- OMNIVISION governed research graph

## Stop rule
If the next action cannot improve correctness, observability, reproducibility, recoverability, research quality, token/compute efficiency, or reduce failure/manual work, stop with `NO_CHANGE_JUSTIFIED`.
