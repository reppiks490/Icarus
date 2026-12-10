# AURA: executable native research and evidence integrity

## What is implemented

AURA adds a bounded scientific worker to the existing ASCENDANCY evaluator,
strict temporal admission for its observation datasets, and overlap-aware evidence
accounting in the existing intelligence projection. It also repairs native replay
admission so allocated timeframe slots cannot substitute for compatible cached bars.
The worker executes a declared
feature mechanism, measures its outputs, runs numerical null controls, retains
its evidence, and submits a native `SMOKE_NULLS` receipt. The evaluator still owns
stage progression and resources.

This is an initial executable integration slice of the complete source acquisition.
It does not claim to integrate every function in RD-Agent, Qlib, LEAN,
NautilusTrader, POPPER, REA, or Superpowers. The exact implementation and remaining
integration boundaries are listed below so subsequent workers can continue from
working code rather than interpreting a collection of source archives.

## Existing capabilities this builds on

At baseline `6c70b7d17f6066a14d5b12bf48e8affbdd0954c8`, Icarus already has
durable foundry and evaluator records, candidate identity checks, ordered evaluator
stages, resource budgets, retryable native contract validation, protected-holdout
consumption rules, prediction/outcome scoring, and a ledger-backed intelligence API.
Its trainer dataset code already provides embargo and purged time splits.

The earlier claim that the intelligence spine was wholly disconnected is incorrect
for this baseline. The actual path is `LearningFabric.intelligence_snapshot` ->
`intelligence_feed.forecast_spine` -> `UnifiedIntelligenceSpine.snapshot` -> the
authenticated `/api/ascendancy/intelligence` response. The lineage correction uses
that path and is tested through it. Cross-producer forecasts remain separated until
an explicit comparability contract establishes that they refer to the same target.

The specific missing execution boundary was a native scientific worker for
`SMOKE_NULLS`. The existing `NativeContractValidator` intentionally evaluates
candidate contracts rather than their scientific behavior. AURA preserves that
division and adds the actual computation after the contract gate.

## Run it

Use a source checkout of this revision and Python 3.10 or later. The worker and CLI
use Python's standard library; the test suite additionally uses pytest. The demo
expects the committed fixture under `tests_engine/fixtures/aura/worker/`.

```bash
python -m icarus_engine.ascendancy.aura_cli demo --base-dir /tmp/icarus-aura-demo
python -m icarus_engine.ascendancy.aura_cli status --base-dir /tmp/icarus-aura-demo
```

Use a new, empty directory for the first demo. Repeating the command against its
own unchanged demo state retries the same evidence without charging another
evaluation. A nonempty unrelated runtime directory is rejected. On Windows, use
a dedicated local directory instead of `/tmp/icarus-aura-demo`.

The demo runs two mechanisms through the real foundry, native contract worker,
and evaluator: a constructed positive feature and a constructed null feature.
The expected positive result advances to `LOW_FIDELITY_REPLAY`; the expected
negative result enters the evaluator's `HALTED_FAILED` state. Each candidate has
two receipts, one contract receipt and one scientific receipt. Neither is a market
performance result. The fixture has 64 invented observations, eight instruments
and eight decision times, and contains no market data.

For operator-selected development observations, use the explicit commands:

```bash
python -m icarus_engine.ascendancy.aura_cli register --base-dir ./research-state candidate.json
python -m icarus_engine.ascendancy.aura_cli validate-contracts --base-dir ./research-state --max-candidates 4
python -m icarus_engine.ascendancy.aura_cli run --base-dir ./research-state --data-root ./development-data --registry ./dataset_registry.json --candidate-id EXACT_CANDIDATE_ID
```

`register` writes the same normalized candidate to the native foundry and
evaluator. `validate-contracts` invokes the existing bounded contract service.
`run` executes one explicit candidate; it does not create a scheduler or call an
LLM, provider, broker, or arbitrary executable. Commands return JSON including
authority flags. A successful scientific FAIL is retained evidence; it is not an
operational command error. Missing or unusable evidence remains non-advancing.

## Mechanism and dataset admission

The initial mechanism is deliberately finite and inspectable:

```json
{
  "type": "aura_cross_sectional_signal_v1",
  "operator": "weighted_sum",
  "inputs": ["signal", "noise"],
  "weights": {"signal": 1.0, "noise": 0.0},
  "outputs": ["score"]
}
```

The worker calculates every score from the observed feature values. A candidate
cannot supply precomputed scores as proof that its mechanism executed. Unknown
operators, code strings, incompatible feature names, invalid numbers, and oversized
inputs are rejected. This boundary can be extended with separately reviewed
operators without granting arbitrary code execution.

The candidate's `metadata.aura_smoke_nulls` freezes a dataset ID and SHA-256,
seed, permutation count, minimum effect and embargo. A separate operator registry
admits a dataset's relative path, byte hash, development partition, data kind and
evaluation cutoff. Candidate metadata cannot enroll a dataset or relabel a
protected partition. The fixture registry is a complete example of this contract.
Historical observations require their own source-qualified enrollment; provider
summaries alone do not establish row-level availability.

Every row has `sample_id`, `instrument`, finite `features` and `label`, plus these
seven integer UTC epoch-second clocks:

| Clock | Meaning |
|---|---|
| `observed_at` | Completed observation boundary; the close of an interval observation |
| `available_at` | Declared publication/availability of all row features |
| `local_received_at` | Declared local feature receipt |
| `decision_at` | When the mechanism is allowed to use those features |
| `label_end_at` | End of the future evaluation outcome interval |
| `label_available_at` | Declared publication/availability of the outcome |
| `label_received_at` | Declared local outcome receipt |

Feature clocks must satisfy `observed <= available <= received <= decision`.
Labels must satisfy `decision < end <= available <= received <= evaluation cutoff`.
The worker also refuses a cutoff in its own future. The label can arrive after the
decision because it is an evaluation target; it cannot enter the feature score.

Across distinct decision groups, `max(label_end_at) + embargo <= next decision_at`.
Rows at the same decision time represent the cross-section. Invalid rows are not
silently dropped. Duplicate sample IDs or instrument/time identities, malformed
containers, Boolean timestamps, NaN/infinity, reversed clocks, overlap and missing
receipts fail admission. Canonical row/rule/witness hashes retain the actual
validated values, and the worker separately binds exact dataset bytes.

The witness proves consistency of the supplied declarations. It does not prove
that a source told the truth or that a feature was constructed causally. Those
properties require ingestion and transformation provenance. The report explicitly
leaves source authenticity, feature-generation causality and statistical
independence unverified.

## Scientific meaning of the diagnostic

Qlib's per-time information-coefficient calculation is the methodological basis:
measure Pearson correlation and Spearman rank correlation between executed scores
and future labels within each decision-time cross-section. AURA uses bounded,
original standard-library calculations, without importing Qlib's runtime.

The registered positive-association rule uses measured rank information and a
seeded within-time label-permutation control. The finite Monte Carlo p-value uses
the plus-one numerator and denominator correction, so the result never reports a
zero p-value merely because a finite set of permutations had no exceedance.
The implementation retains the seed, permutation count, effect threshold and
numerical result; narrative feedback cannot replace the numerical decision.

The permutation null assumes the required joint exchangeability within the supplied
cross-sections. Non-overlapping outcome intervals do not establish that assumption
or remove all cross-asset and serial dependence. This is a cheap, stage-local
diagnostic. It does not provide family-wise error control across adaptive candidate
search, prove an economic return, or substitute for transaction-cost modelling,
walk-forward fitting, out-of-sample testing, protected data, and later qualification.

## Evidence persistence and recovery

The service binds immutable candidate definition, mechanism, dataset bytes, request
parameters, implementation identity, and temporal witness. It stores the exact
request/result/receipt before submitting to the separate evaluator ledger.
Recovery verifies retained artifact hashes and retries the same receipt. Repeated
submission uses the evaluator's native idempotency instead of spending a second
evaluation. Altered data or stored evidence cannot silently acquire an old run ID.

The child process has bounded input/output, rows, permutations and a wall-clock
deadline. A missing dataset, unsupported candidate, bad temporal declaration,
interrupted process, or corrupt receipt cannot manufacture a scientific PASS.
Resource usage and the next native evaluator gate remain visible in the result.

## Shared-evidence correction

Before this change, the spine hashed complete root sets. Consequently `{A,B}` and
`{B,C}` were counted separately, although both contain `B`. A transitive bridge
`{A}`, `{A,B}`, `{B}` had the same problem. Empty ancestry fell back to producer
names, equal-confidence representatives depended on arrival order, and disagreement
could disappear after representative reduction.

The corrected path forms connected components within the existing semantic,
regime and horizon scope after the causal cutoff. It deterministically selects one
representative from each known component, keeps unknown ancestry visible and out of
ancestry-qualified consensus, and retains all-claim directional disagreement.
The legacy `effective_independent_families` field is a compatibility alias for a
structural count; statistical independence remains explicitly unestablished.

## Native replay admission

The existing Strategy Tester previously counted allocated HTF chain names as
evidence of available history. A source containing only 20-minute bars could
therefore be accepted for requested 2-minute or 5-minute calculations, although
those finer histories cannot be recovered from the coarse tape.

`run_backtest` now verifies compatible cached granularities before creating its
isolated runner. The guard follows the actual replay paths: sub-bars can support
a target only when their interval is no larger and divides the target, and deep
rows are evaluated for the chain that consumes them. An incompatible consumed
deep row is rejected even if other valid rows are present. Allocation remains an
existing admission prerequisite; it becomes insufficient on its own.

The tests exercise direct deep histories, mixed tapes, empty allocated chains,
resolved preset/override requests, actual aggregation and native job-error
propagation. Frozen-source behavior and valid fine-tape replay remain intact.
This check establishes compatible source granularity. It does not certify
complete history, sufficient warmup, calendar coverage or coverage of a particular
date window, and it does not itself implement the evaluator's later
`LOW_FIDELITY_REPLAY` worker.

## What the source audit changed

| Source | Specific transferable method | Native result or next boundary |
|---|---|---|
| RD-Agent | Hypothesis -> implementation -> executed feedback loop; retained experiment artifacts | Actual mechanism execution and bound receipts; general code-generation and adaptive scheduling remain separate |
| Qlib | Per-time IC/rank-IC, evaluation records and horizon-aware separation | Native association/null computation and strict temporal input gate; fitted model portfolio research remains later-stage |
| LEAN | Conditional fill timing and explicit replay assumptions | Completed-data/decision discipline; fill-model parity requires actual replay receipts |
| NautilusTrader | Distinct event/initialization times; replay and intrabar assumptions | Explicit availability/receipt clocks; full event replay and matching simulation are not claimed |
| POPPER | Falsifiable implications and numerical evidence authority | Explicit numerical null decision; sequential adaptive error control is not claimed |
| REA | Source recovery, artifact provenance and investigation discipline | Source maps and byte identity informed extraction; no REA runtime or proprietary reconstruction was executed |
| Superpowers | Scoped implementation, adversarial tests, independent review and verification | Separate worker worktrees, actual failing regressions, integration tests and review records |

One isolated, inspected RD-Agent module was executed to check a suspected numerical
problem at pin `484776c211e4fbbeef03e0ec00d6bbee7362a4f4`. Supplying the standard
annualized-return field with value `0.12` produced extracted `arr=0.0`, because its
lookup contains a trailing space. With scalar prior precision 1, noise variance 1,
two observations `x=1,r=1` produced posterior mean `0.8333333333333334`; the ordinary
conjugate calculation is `2/3`. The pinned update uses the already-incremented
precision on the previous mean. Its field named `sharpe` also divides annual return
by negative maximum drawdown. These are observations of the pinned module, not an
assessment of current upstream releases or full framework performance. That
controller was not transplanted into AURA.

The POPPER source at its recorded pin parses the final summary into the returned
result while the direct numerical-conclusion assignment is commented. This is a
source observation, not a reproduced end-to-end failure. AURA's native receipt
decision comes directly from the numerical worker.

## Source references

- [RD-Agent paper](https://arxiv.org/abs/2505.14738) and
  [Quant research paper](https://arxiv.org/abs/2505.15155).
- [Pinned RD-Agent scheduler](https://github.com/microsoft/RD-Agent/blob/484776c211e4fbbeef03e0ec00d6bbee7362a4f4/rdagent/scenarios/qlib/proposal/bandit.py).
- [Pinned Qlib IC calculation](https://github.com/microsoft/qlib/blob/8a165037314818e6d6b93dc165841e5582063a74/qlib/contrib/eva/alpha.py)
  and [experiment recorder documentation](https://qlib.readthedocs.io/en/latest/component/recorder.html).
- [Pinned Qlib time/horizon tasks](https://github.com/microsoft/qlib/blob/8a165037314818e6d6b93dc165841e5582063a74/qlib/workflow/task/gen.py).
- [Pinned LEAN fill model](https://github.com/QuantConnect/Lean/blob/58c3d0e53eae4e39b51afab36c58bba6a5fdd680/Common/Orders/Fills/FillModel.cs)
  and [official immediate-model documentation](https://www.quantconnect.com/docs/v2/writing-algorithms/reality-modeling/trade-fills/supported-models/immediate-model).
- [Pinned Nautilus bar-execution source](https://github.com/nautechsystems/nautilus_trader/blob/81b338a1ef49b4a053c2e6f7bb729bcae705a1ac/docs/concepts/backtesting/bar-execution.md)
  and [current official documentation](https://nautilustrader.io/docs/latest/concepts/backtesting/bar-execution/).
- [POPPER paper](https://proceedings.mlr.press/v267/huang25n.html) and
  [pinned implementation](https://github.com/snap-stanford/POPPER/blob/59611864e09dd15d7528e240ad87c7ddbb4a701c/popper/agent.py).
- [REA source pin](https://github.com/morluto/rea/tree/2395f67f3c2d1317c265fc0043e9d995af275da4).
- [Superpowers source pin](https://github.com/obra/superpowers/tree/22f0b463e7a5e579904dd6211a520321035526f7).

## Verification and remaining integration work

The focused suite covers actual native registration/contract/scientific execution,
positive and null controls, causal boundaries, identity and artifact corruption,
retry budget, ancestry overlap and ordering, and the existing authenticated
intelligence endpoint. All new AURA tests are registered in the required
`ascendancy` verify chunk. Replay-readiness tests use the existing backtest routing.
Run:

```bash
python -m pytest tests_engine/test_aura_temporal.py tests_engine/test_aura_worker_adapter.py tests_engine/test_aura_cli.py tests_engine/test_native_validation.py tests_engine/test_ascendancy_evaluator.py tests_engine/test_unified_intelligence.py tests_engine/test_intelligence_feed.py
python -m pytest tests_engine/test_backtest_readiness.py tests_engine/test_backtest_validation.py tests_engine/test_backtest_window.py tests_engine/test_frozen_replay.py
python -m icarus_engine.verify --coverage-audit
```

The separate `aura-windows-contract` workflow runs the new worker, temporal,
operator, native-validation and replay-readiness tests on actual Windows runners
with Python 3.10 and 3.11. Its platform results must be inspected explicitly;
Linux tests alone cannot verify the Windows native file-handle implementation.

Further source absorption has concrete boundaries: additional declarative mechanisms;
source-attested historical observation adapters; native low-fidelity replay;
fitted walk-forward and ablation workers; adaptive-search multiplicity control;
outcome-backed incremental contribution; and a reviewed operator presentation for
scientific runs. Each must add execution and failure evidence before claiming the
corresponding evaluator stage is operational. The remaining evaluator stages are
`LOW_FIDELITY_REPLAY`, `ABLATION`, `WALK_FORWARD`, `OOS`, `PROTECTED_HOLDOUT`,
`CONDITIONAL_CONTRIBUTION`, `ROBUSTNESS`, and `QUALIFICATION_PREFLIGHT`.

Source publication, hosted checks, source merge, and running-PC adoption are separate
facts. No software test or smoke receipt arms a broker or adopts a new PC runtime.
