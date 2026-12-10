# AURA native research implementation plan

Spec: `docs/superpowers/specs/2026-12-09-aura-native-research-design.md`.
Baseline: `6c70b7d17f6066a14d5b12bf48e8affbdd0954c8`.

## Global constraints

Preserve evaluator gates, exact provenance, budgets, retry semantics, causal data
availability, and research-only authority. No broker execution, PC restart, provider
spending, protected-holdout use, or automatic scheduling. Execute a bound declarative
mechanism rather than supplied predictions. Statistical independence and market
performance remain unestablished by fixture or ancestry tests. Maintain existing
public intelligence contracts and comparability boundaries. Respect path reservations.

## Task 1: Correct structural ancestry in the native intelligence path

Own `icarus_engine/unified_intelligence.py`, `tests_engine/test_unified_intelligence.py`,
`tests_engine/test_intelligence_feed.py`, and `docs/icarus/UNIFIED_INTELLIGENCE_SPINE.md`.
Use connected components after causal filtering, stable representative selection,
explicit unknown ancestry, retained all-claim disagreement, strict lineage container
validation, and additive structural diagnostics. Preserve existing signatures, schema,
valid claim hashes and false authority flags. Add a bounded independent graph oracle
and exercise real ledger -> authenticated HTTP integration. Run affected existing
tests. Commit only owned files; report observed results and open concerns.

## Task 2: Add the temporal gate used by the scientific worker

Own `icarus_engine/ascendancy/aura_temporal.py` and `tests_engine/test_aura_temporal.py`.
Provide `validate_observation_rows(rows, *, evaluation_as_of, embargo_seconds=0)`.
Freeze exact row keys and witness shape with Task 3. Enforce declared feature/event/
receipt and label/event/receipt chronology, duplicate identities, finite values,
integer timestamps, causal cutoff, and non-overlapping label intervals between
decision groups plus embargo. Preserve same-time cross-sectional observations.
The returned JSON-safe witness binds validated rows and rules but does not attest
source authenticity. Test chronology boundaries, future receipts, malformed clocks,
overlap, embargo, duplicates, stable ordering and non-mutation. Commit owned files.

## Task 3: Execute and retain native SMOKE_NULLS evidence

Own `icarus_engine/ascendancy/aura_worker_adapter.py`,
`icarus_engine/ascendancy/aura_worker.py`, `tests_engine/test_aura_worker_adapter.py`,
and `tests_engine/fixtures/aura/worker/` if needed.
Implement a bounded allowlisted weighted-sum mechanism over observed features.
Compute actual scores, per-time IC/rank-IC and deterministic label-permutation nulls.
Invoke Task 2's validator. Bind code/data/parameter/implementation identities into
immutable run artifacts. Persist exact receipts before evaluator submission and
recover only after integrity validation. Existing evaluator owns stage ordering,
budget and idempotency. Unsupported mechanisms and bad evidence cannot advance.
Test real fixture calculations, independent expected values, null negatives, malformed
data, path/size bounds, altered inputs/artifacts, interruption and retries, and wrong
stage. Commit only owned files and report precise APIs for root CLI integration.

## Task 4: Integrate the operator entry point and verification routing

Root owns `icarus_engine/ascendancy/aura_cli.py`, `tests_engine/test_aura_cli.py`,
`icarus_engine/verify.py`, `docs/icarus/AURA_RESEARCH.md`, and these plan/spec files.
Implement runnable demonstration and registered-candidate evaluation via existing
foundry, contract validator, evaluator and worker. Preserve exact native receipt
format. Add useful machine-readable outputs and documented commands. Include all
new tests in required verify routing. Test complete registration -> contract validation
-> scientific run -> next gate, crash recovery and non-advancing invalid data.

## Task 5: Review and publish the tested source

Collect independent task reviews and a whole-branch review. Resolve concrete defects,
rerun affected tests, run coverage audit and relevant native checks. Publish source
branch/PR with actual observed evidence; monitor required hosted verification. Record
exact remaining external/runtime blockers and a durable continuation map. Do not
label an archive or a proposed API as implemented or claim all sources integrated.

## Work allocation ruling

Three independent implementers use separate git worktrees and disjoint files; root
integrates commits sequentially. This follows the user's explicit several-worker
request and the active parallel-delegation instruction. One central session reserves
all listed paths, and root owns shared interface decisions and review sequencing.

## Task 6: Require actual compatible bars before native replay

This evidence-backed extension was published in central UPDATE c4555061 and owns
`icarus_engine/backtest.py`, `icarus_engine/replay_readiness.py` if a helper is needed,
and `tests_engine/test_backtest_readiness.py`. Baseline run_backtest treats allocated
chain names as proof that requested HTFs exist. A 20-minute-only cached tape must
not satisfy 2-minute/5-minute requirements merely because chains were allocated.
Inspect actual subbar/deep row shapes and replay construction. Reject unsupported
requested timeframes before building an isolated runner, using only granularities
the real replay path consumes and can aggregate losslessly. Direct deep rows also
need compatible row granularity; do not blindly transplant the satellite helper.
Keep frozen-source replay, existing valid caches, preset/override resolution and
window semantics compatible. Test coarse-only rejection, compatible fine tape,
invalid direct deep rows, allocated empty chains, and native callsite integration.
Run affected existing backtest/frozen-replay tests. Commit only owned files, record
precise remaining limitations; no provider fetch, source mutation or execution grant.

## Platform verification extension

Central UPDATE b798c85 reserves `.github/workflows/aura-windows-contract.yml` for
root. The existing required verifier runs Linux, and the existing Windows test list
does not include the new AURA worker. Add an explicit, read-only Windows Python
3.10/3.11 contract lane for AURA, native validation and replay readiness so the new
native file-handle path receives actual platform execution before qualification.
No credentials, provider workflows or deployment permissions are added.
