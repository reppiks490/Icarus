# AURA native replay recovery design

## Purpose
Advance an already contract- and null-screened Icarus candidate through genuine bounded LOW_FIDELITY_REPLAY using a frozen synthetic bar tape; produce native evaluator evidence and reliable exact retry. This restores a crucial unfinished element of the AURA expansion while preserving protected real-data boundaries.

## Scope and constraints
- Source: reppiks490/Icarus, existing ASCENDANCY EvaluatorCascade stages and AURA weighted_sum mechanism.
- Only explicit, registered, SHA-256-matched `synthetic_fixture` execution tapes. Historical data stays blocked pending enrollment, interval-boundary and receiver-mapping reviews.
- Decision uses prior completed bar features after local receipt; entry uses following bar open and exit its close; no same-bar fill or broker access.
- Deterministic sorted execution with explicit quantity, slippage, commission, adverse prices, actual cost and drawdown arithmetic. Compare candidate to identically costed always-long baseline.
- Every positive, failing, inconclusive and refused result must retain its scope. A synthetic PASS advances a stage, not market qualification.
- Crash/retry: store a self-verifying immutable report and evaluator receipt before submission; exact retry after source deletion must not remeasure or double charge. Conflicting replay inputs refuse.
- No auto-scheduler, upstream data collection, live trading, protected holdout use or owner-PC changes.

## Approach choices
1. Adapt the existing backtester directly: larger surface and PulseStrategy coupling; avoid until source semantics and stage evidence are explicit.
2. Add a tightly scoped pure replay and native receipt adapter: selected to ensure faithfulness, deterministic tests, and bounded integration with existing EvaluatorCascade.
3. Store only a replay narrative: rejected because it cannot demonstrate actual fills or costs.

## Interfaces
- `measure_replay(tape, mechanism, request)` returns a frozen candidate/baseline fill trace, dollar outcomes, counterfactual stress and PASS/FAIL with research-only authority.
- `run_candidate(base_dir, evaluator, data_root, dataset_allowlist, candidate_id)` consumes a pinned tape, verifies an operator enrollment, persists a SQLite receipt, and submits exactly the existing LOW_FIDELITY_REPLAY stage to EvaluatorCascade.
- `python -m icarus_engine.ascendancy.aura_replay_stage run ...` for explicit operator invocation.

## Acceptance
- No future bar or later feature changes an earlier decision; every fill occurs on the next bar.
- Fee, slippage and opening-cost arithmetic are independently recomputable; negative equity and drawdown are retained.
- Missing next bars, incomplete/crossed bars, late feature receipt, nonfinite values and unverified real data refuse.
- Exact retry after removing tape returns immutable report/receipt and preserves evaluation charge.
- Native evaluator transition only on signed PASS; failure halts; no execution authority.
- Python 3.10+ standard library, bounded input/report sizes, tests in `tests_engine/`.