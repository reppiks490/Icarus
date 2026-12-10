# AURA source methods, evidence contracts, and integration gaps

## What this package establishes

AURA now has a source-bound capability graph and a read-only path for attaching actual native stage evidence. The graph preserves the distinction between inspecting implementation, observing execution, observing a consumer accept a result, and scientifically qualifying a result. Its federation catalog contains eleven inspected files at six immutable repository revisions. It does not execute those external repositories, certify their test suites, or infer operational deployment from their documentation.

The native extension reuses Icarus's existing candidate contracts, evaluator, replay engine, fitting seam, durable stage host, and retained artifacts. The new graph consumes that evidence. It does not introduce a second execution engine. No proprietary Bloomberg or Palantir implementation was acquired, reconstructed, or integrated by this work. The concrete source findings below concern the inspected repositories and the cited primary methodological literature.

The package is deliberately an evidence map with an implementation backlog. A caller can build it without local native source records, in which case native capabilities remain unknown. Independently supplied native Git identities establish source presence. Actual retained worker reports can establish bounded execution and receipt integration for their exact code revision and dependency bytes. Synthetic results remain synthetic after every transition.

| State | Required evidence in graph version 1 | What the state does not establish |
|---|---|---|
| `unknown` | No complete implementation source inventory, or a design document alone | Absence of all useful work; unknown is an evidence state |
| `blocked` | Explicit unresolved prerequisite or admission reasons | A failed scientific hypothesis |
| `implemented` | Complete catalogued implementation files and their exact source evidence | A successful invocation, valid scientific conclusions, or deployed use |
| `executed` | A completed, measured native child report validated through the host contract | Acknowledged evaluator submission or scientific qualification |
| `integrated` | Measured execution plus the exact acknowledged retained native receipt | That every downstream consumer, dataset, or stage is integrated |
| `qualified` | Recognized as a separate concept; rejected by this schema version | Graph export cannot mint independent qualification |

A measured `FAIL` may correctly establish execution and receipt integration: the mechanism ran and the evaluator retained the negative result. An interrupted attempt without a complete child measurement adds an attempt record without promoting either capability. These distinctions prevent selective retention of only successful experiments.

## Immutable federation source inventory

The retrieval index records the following exact source identities. File bytes were checked against both their Git blob identity and SHA-256 during source inspection. Permanent links use the inspected commit, not a moving branch. Local source inspection is not remote signature verification, execution proof, or an assurance that a repository's current branch still matches this snapshot.

| Reference | Repository | Inspected commit |
|---|---|---|
| A | `reppiks490/aion-parallax-research` | `341388e8efa6902a5416f46d5f52724ba964f65f` |
| D | `reppiks490/daedalus-research-os` | `2682e24ec4caf8a29a7a002685d3612848c64c06` |
| C | `reppiks490/icarus-causal-router` | `878f8df78e0a872fd29b9c2d35e0393328e71549` |
| O | `reppiks490/icarus-oracle-blackbox` | `6f394537845e8d44eb3054c5963578f631926048` |
| R | `reppiks490/icarus-context-ledger` | `0feca1e0324caf32b34658b2f07be844932ab06f` |
| U | `reppiks490/umbra-sovereign-worlds` | `b18d8a1a68a46f634b7daf035ed07ff579b275e1` |

| Reference | Inspected file | Git blob identity | Exact-byte SHA-256 |
|---|---|---|---|
| A1 | [aion/contracts.py](https://github.com/reppiks490/aion-parallax-research/blob/341388e8efa6902a5416f46d5f52724ba964f65f/aion/contracts.py) | `a17dc5d942eefe0cdfca03bd64404edca4074295` | `2552320d4a8868b3ea40e650275fc10c361d3cf23d285114352352f04bd850fe` |
| A2 | [aion/store.py](https://github.com/reppiks490/aion-parallax-research/blob/341388e8efa6902a5416f46d5f52724ba964f65f/aion/store.py) | `08996aee0cf0bf9d3b459a337dd48dbdabc12d6d` | `21a95d289aad96d55a9513dfba9316687fa068510db8191a9ff0cd48aef16162` |
| A3 | [aion/federation.py](https://github.com/reppiks490/aion-parallax-research/blob/341388e8efa6902a5416f46d5f52724ba964f65f/aion/federation.py) | `ddff2833aa7321c5a11e4ae5b775842d96403c82` | `b76640db88990c2dec2232660208baa809086adae63c94a34d00de7a222b71ee` |
| D1 | [src/daedalus/holdout_budget.py](https://github.com/reppiks490/daedalus-research-os/blob/2682e24ec4caf8a29a7a002685d3612848c64c06/src/daedalus/holdout_budget.py) | `c1e319677f497f1dd2f73e112bc7f5f356047592` | `f4c4fb2ba2ef5ae0e310ddc544a334a73cc2d6bde9de0aa9ff99e1dce7b3cf56` |
| D2 | [src/daedalus/validation.py](https://github.com/reppiks490/daedalus-research-os/blob/2682e24ec4caf8a29a7a002685d3612848c64c06/src/daedalus/validation.py) | `04d880f7f9021dfa74d0d405d83707694c8f823f` | `c33e719511575ca3dd2d7394cb876dc179a30324e90defe791e1234ccac57dea` |
| D3 | [src/daedalus/drift.py](https://github.com/reppiks490/daedalus-research-os/blob/2682e24ec4caf8a29a7a002685d3612848c64c06/src/daedalus/drift.py) | `366eb5f41a405b66181ebab867c93b27a584856a` | `a91bb3ccf7cf9ba8da31636a789be62bc4d94eb6bded5ee3aa2e9800b9f3314d` |
| C1 | [causal_router/learning.py](https://github.com/reppiks490/icarus-causal-router/blob/878f8df78e0a872fd29b9c2d35e0393328e71549/causal_router/learning.py) | `1ac4d5645f87b5d165f9f8f44514faa6c9faedd8` | `4573c28c3006e2d5c6133e5b84523f0729b0a1be3e233e00a9fd912019501eef` |
| C2 | [causal_router/journal.py](https://github.com/reppiks490/icarus-causal-router/blob/878f8df78e0a872fd29b9c2d35e0393328e71549/causal_router/journal.py) | `c033e6f509b617693eefd6977804b31e6fbaa877` | `01088bb41da35182253cfaf6c8a5ef0d434b6900c96cb589033fa1492fe92783` |
| O1 | [code/phase22.py](https://github.com/reppiks490/icarus-oracle-blackbox/blob/6f394537845e8d44eb3054c5963578f631926048/code/phase22.py) | `1a8409c982e1da67ca8dcc40ba9db988f3cd7b79` | `dc6552dd95e8cdf6d923a82b7de347e28009a998f98ebc7c3e44a1fd084e7b54` |
| R1 | [dispatch/RIOS_CHARTER.md](https://github.com/reppiks490/icarus-context-ledger/blob/0feca1e0324caf32b34658b2f07be844932ab06f/dispatch/RIOS_CHARTER.md) | `f4f78487bfc355ad93d32de19d2a3b689c66ddfd` | `3272a026af4a40fc03b56647b2716f1970e05408ca2dbaab90cf09ef1337f09f` |
| U1 | [scripts/fleet_continuity.py](https://github.com/reppiks490/umbra-sovereign-worlds/blob/b18d8a1a68a46f634b7daf035ed07ff579b275e1/scripts/fleet_continuity.py) | `d8e03103ac28de56a8fca50f2361e90a7eb4c4b8` | `2e819b16213026998910396afa6de4cf6bfe0ee769557b8acb2890915c7be8e6` |

## What transfers from each source

### AION: preserve knowledge time, revisions, and the original decision frame

The observation contract distinguishes source event time, availability time, and local ingestion time. Source manifests declare representation, evidence tier, capabilities, sequence policy, and source identity. The validator refuses unsupported capability or evidence-tier elevation; a bar representation remains a candle proxy. The observed-receipt availability basis also constrains the relationship between availability and ingestion. These are useful contracts to reuse, rather than treating every numeric time series as equivalent market evidence. [A1]

The store makes source/event records and prediction/settlement history append-only through database constraints. Its as-of query uses availability and optional ledger-position cutoffs; revision resolution selects the latest eligible revision. Gap history is reconstructed at the historical cutoff. A frozen prediction records both event and gap ledger cutoffs, so later imports need not rewrite the original frame. Chain verification checks stored source identities, event bodies, denormalized indexed columns, and gap-history consistency. [A2]

A critical limitation is visible in the implementation: `asof()` filters on availability, not on whether this local process had actually received each event at that time. The prediction method therefore distinguishes prospective local, unattested issuance from retrospective replay using recorded time and ingestion clocks. This is not permission for AURA to replace `local_received_at` with an upstream availability timestamp. The native admission path must preserve its stricter decision-time receiver checks. AION settlement also leaves outcome verification and performance eligibility false. [A2]

The federation export supplies frame/evidence/source identities, synthetic and quality information, and explicit false execution/production flags. Its Icarus view is advisory and supplies no suggested order. That export is a useful producer contract, but it is not the current AURA signal-dataset registration contract. [A3]

**Concrete remaining bridge:** define a versioned `integration.aion_receiver` mapping with exact source/evidence tier, symbol and representation, event revision, interval convention, availability basis, local receipt semantics, and admitted development population. Nanosecond clocks cannot be silently rounded into the native integer-second contract; the adapter must reject lossy conversion or introduce an explicitly reviewed finer-grained schema. Retain original event hashes and the frozen frame cutoff. Receiver tests must cover late import, a future revision, stale gaps, conflicting representations, and unknown ingestion time. The graph keeps this consumer unknown until that bridge has its own source and actual consumer evidence.

### DAEDALUS: protect the selection boundary and account for unsupported folds

The holdout budget ranks development-qualified candidates before exposure, limits the selection by configured maximum and a fraction of qualified candidates, and caps concentration by canonical symbol and mechanics class. It records selected and rejected indices with counts. This is a useful pattern for making protected-data exposure an explicit scarce resource. Its `development_qualified` label belongs to that repository's own process; it does not satisfy Icarus's independent admission or protected-stage gates. [D1]

The inspected validation module separates development and protected tail regions, applies a purge gap at least as large as the target horizon, and uses source positions to address overlap after row filtering. It fits cloned models on eligible training slices, compares against a training-prevalence baseline, and retains fold and out-of-fold outputs. The protected ensemble definition is frozen from development selection before a separate exposure call. This is the part to transfer: the chronology and the frozen choice, not a library dependency or a claim that another repository's tests have passed. The imported splitter's own implementation was not part of this eleven-file inspection. [D2]

AURA's native fitting path makes a different operational decision from the source's skip behavior. A declared unsupported fold or a nonconvergent fit must remain visible as a refused or inconclusive attempt, instead of disappearing from the trial denominator. Decision groups are kept together, label receipt is checked against `fit_as_of`, and excluded/unused/reused cohorts have retained witnesses. A fixed training recipe and any expanding reuse policy are explicit. These behaviors are implemented in the [native fitting worker](../../icarus_engine/ascendancy/aura_fitting_worker.py); a graph status still requires the corresponding source or execution evidence.

The DAEDALUS drift function returns a two-sample empirical KS distance after coercing numeric values and dropping invalid entries. With fewer than twenty usable values on either side, it returns zero. AURA does not import that missing-support convention: invalid inputs are rejected, actual counts and windows are retained, and the native diagnostic reports no p-value. Zero distance and unavailable evidence must remain distinguishable. [D3]

**Concrete remaining bridge:** a protected-exposure adapter needs independent protocol enrollment, an immutable candidate/family inventory, a predeclared exposure budget, and evaluator-owned acceptance. Ranking more candidates does not repair missing historical admission. AURA's current fixed-recipe fitting is a development measurement, not this protected-exposure implementation.

### Causal router: freeze predictions before delayed outcomes arrive

The inspected regressor combines multiple discounted ridge horizons. It uses an explicit decision clock to age sufficient statistics and weights late labels by their age. Ensemble weights are updated using each member's frozen pre-outcome prediction, rather than a refitted prediction made after seeing the outcome. Feature/reward bounds, dimensions, half-lives, ridge strength, and learning parameters are bounded. Its uncertainty score combines disagreement, leverage, residual error, and cold-start behavior, and the module expressly gives it no statistical coverage guarantee. [C1]

The journal pins a policy witness, canonical event/result bytes, sequence, and hash chain. On reopening it replays transitions and compares resulting bytes. It commits the SQLite transition before replacing the in-memory state, detects another writer's changed tail, accepts exact retries, and refuses same-ID/different-content retries. Its constructor can initialize a database; graph export does not instantiate it. Hash chains detect disagreement with a trusted retained root, not an attacker rewriting both history and its root. [C2]

**Concrete remaining bridge:** `integration.delayed_feedback` needs an admitted outcome receipt tied to the original candidate, sample, prediction bytes, decision clock, label horizon, and label receipt time. Pending labels must remain pending. Restarts need the same policy and prediction snapshot. Conflicting duplicate feedback must be refused. An acceptance run must compare clean execution with crash/reopen replay and demonstrate that late receipt cannot influence an earlier decision. AURA has not imported this regressor or promoted its heuristic uncertainty into a probability interval. The shared journal and replay principles inform the native stage host and prospective trial ledger; this is design reuse, not execution proof for the peer repository.

### ORACLE: make eligibility and abstention explicit

The phase-22 anchor type carries a specific contract, anchor kind, observed and available times, and exact price. Anchor selection rejects invalid contract/price geometry, requires availability by the issue time, enforces bounded age, selects the latest eligible observation, and abstains on conflicting equally recent prices. Continuous-style contract names are refused by this source. These checks are useful for an adapter that must explain why a historical level was actually usable. The source is a geometry and retrospective-audit implementation; it does not establish recovered proprietary forecasting formulas or predictive alpha. [O1]

**Concrete remaining bridge:** expose eligible-anchor or explicit-abstention artifacts as features only after source/receiver admission and contract identity checks. Compare an anchor feature against a baseline and a removed-feature refit on the same held-out cohort. Failure, stale data, and ambiguity are first-class outputs. No synthetic anchor example or retrospective target coincidence qualifies market performance.

### UMBRA: require complete recovery inventories

The continuity script checks a previous synthetic shard's source commit, hour, partition identities/count, domain and algorithm, byte/row bounds, and content hashes before accepting recovery material. It refuses an existing output database and requires the full expected partition inventory. Its parent link has age, domain, workflow, receipt, and explicitly synthetic review constraints. Production and neural-training authority remain false; the script also distinguishes hashes from external attestation. [U1]

The transferable idea is complete-inventory recovery. AURA's prospective trial ledger needs every declared attempt, including negative, blocked, pending, and unknown outcomes. A subset that contains the best result is not a closed experiment. A future cross-host recovery consumer must reconcile immutable attempt IDs against the whole declared manifest before importing a batch. It must preserve unknown work/resource use after a crash rather than writing zero. UMBRA's synthetic partition recovery does not establish model training, market performance, or admission of historical price data.

### RIOS: treat the charter as requirements

RIOS calls for a chain from admitted sources through hypotheses, isolated experiments, independent evaluation, retained positive/negative results, and further research proposals. Its minimum contracts name identity, timing, ancestry, resource budget, authority, and outcome. The inspected charter explicitly says implementation is not certified and separates human-controlled promotion from research. It is therefore represented as a design node with `unknown` implementation status. [R1]

This work makes a portion of that architecture inspectable and executable inside the native chain. It does not transform a roadmap into an accomplished institution, infer completion from registry entries, or activate other orchestration systems. The graph makes the missing consumer and qualification boundaries visible enough for the next worker to own a narrow task.

## Native implementation seams and their proof scope

These catalog entries identify actual native paths. A source-only export with a verified complete inventory may mark them implemented. Execution and integration still depend on supplied retained artifacts; this document does not promote a graph node.

| Capability | Native seam, relative to `icarus_engine/` | Artifact or consumer boundary |
|---|---|---|
| `native.source_adapter` | `ascendancy/aura_source_adapter.py`, `ascendancy/aura_source_contracts.py`, `ascendancy/aura_dataset_io.py` | Registered source transformation and consumed provenance |
| `native.contract` | `ascendancy/native_validation.py`, `ascendancy/contract_worker.py` | Native immutable candidate validation receipt |
| `native.smoke` | `ascendancy/aura_worker.py`, `ascendancy/aura_worker_adapter.py`, `ascendancy/aura_temporal.py` | Measured association, null controls, and temporal witnesses |
| `native.replay` | `ascendancy/aura_replay_worker.py`, `backtest.py`, `runtime.py` | Actual baseline/candidate decisions, fills, cash, and stage receipt |
| `native.ablation` | `ascendancy/aura_comparison_worker.py` | Removed-feature/refit comparison on a frozen paired cohort |
| `native.fitting` | `ascendancy/aura_fitting_worker.py`, `trainers/logit.py` | Frozen fitted models, prediction batches, scoring cohorts, and split witnesses |
| `native.stage_host` | `ascendancy/aura_stage_worker.py`, `ascendancy/evaluator.py` | Retained manifest, host report, child measurement, and acknowledged receipt |
| `native.trial_ledger` | `ascendancy/aura_trial_ledger.py` | Prospective registration, claims, attempts, and closure inventory |
| `native.diagnostics` | `ascendancy/aura_diagnostics.py` | Descriptive calibration, drift, resampling, risk, and cost evidence |
| `native.queue` | `ascendancy/aura_experiment_queue.py` | Explicit bounded experiment execution and durable outcomes |
| `native.projection` | `ascendancy/aura_projection.py` | Read-only evidence view, unavailable states, and graph gaps |
| `native.graph` | `ascendancy/aura_capability_graph.py` | Versioned source/evidence graph and deterministic priorities |

The native inventory supplied to the graph must contain **all** committed `icarus_engine/**/*.py` files, not just this display table. Otherwise a helper change outside the named seam could evade execution provenance. Nodes with missing required files remain unknown. The validator also refuses assigning an unrelated source file to a known capability, even if the caller recomputes all JSON hashes.

The supported evidence attachment currently covers `LOW_FIDELITY_REPLAY`, `ABLATION`, and `WALK_FORWARD` retained by `AuraStageWorker`. It promotes only the corresponding stage and the common host. Contract, smoke, adapter, ledger, queue, diagnostics, and projection may have evidence elsewhere in the campaign; graph v1 does not infer their executed status from another stage's receipt. They require separately defined evidence adapters before graph-level promotion. This conservative limitation should remain visible in operator views.

## Method decisions from primary research

### Probability scoring: measure the prediction before choosing a trading action

Gneiting and Raftery define proper scoring rules through expected-score incentives and discuss quadratic/Brier and logarithmic scores. The native binary loss uses the scalar Brier convention `(p-y)^2` and negative log probability of the realized class. These are the loss-oriented forms relevant here; the categorical Brier normalization in the paper can differ by a constant factor. [M1]

The [native diagnostics](../../icarus_engine/ascendancy/aura_diagnostics.py) retain both row-weighted and decision-group-weighted scores, reliability-bin counts, and clipping counts for log loss at `1e-9`. This avoids silently letting a larger cross-section change the effective clock weighting. Binning-dependent ECE is descriptive. The implementation does not claim future calibration, and a good probability score does not establish positive net returns. A later calibrator needs its own train/calibration/evaluation split and cannot be selected using the same outcomes used to advertise its improvement.

### Dependence-aware resampling: keep the inference claim narrower than the algorithm

Politis and Romano's stationary bootstrap samples random starts and geometrically distributed block lengths, wrapping the observed series around its end. The native summary implements that continuation/restart construction with restart probability `1 / mean_block_length`. The paper's inferential results concern stationary, weakly dependent observations and additional conditions; the procedure is not a universal repair for arbitrary market dependence. [M2]

The current output retains observed mean, block length, seed, replicate count, index digest, and resampled-mean quantiles. It explicitly says coverage is unestablished. A future inference protocol needs a declared statistic, dependence unit, block-length rule, sensitivity analysis, and sufficient support. Simultaneous instruments should not be resampled as independent outcomes merely because they occupy different rows. Trying many block lengths and reporting only the most attractive interval creates a selection issue the resampler itself does not resolve.

### ACI: long-run coverage does not settle local usefulness

Gibbs and Candès's 2021 ACI updates a miscoverage parameter after observing whether the prior prediction set missed. Proposition 4.1 controls long-run empirical miscoverage under the algorithm's conventions; it is not a per-instance guarantee of a useful narrow interval. The paper's step size trades responsiveness against stability. [M3]

ACI is **not implemented or qualified in AURA**. Before a native adapter is justified, its prediction sets, conformity scores, quantile convention, update order, and outcomes need immutable identities. In particular, a market label that is received later cannot be used for the next decision as if it were immediate feedback. The delayed-feedback mapping must be part of the protocol and proof assumptions. Log loss, an uncertainty score, a permutation p-value, and a bootstrap quantile are different objects and cannot substitute for this evidence.

### AgACI: adaptation is itself a model-selection problem

Zaffran and coauthors analyze the effect of ACI's learning rate and propose AgACI through online expert aggregation. Their exchangeable-score efficiency analysis uses explicit idealized assumptions, including known/perfectly estimated quantiles; their autoregressive analysis has its own assumptions. The result is not a theorem that every time-series application benefits from more adaptation. [M4]

AURA does not implement AgACI. A candidate integration should retain all experts, rates, weights, interval widths, misses, and chronological update states, including unstable or unsupported cases. The acceptance comparison should include a frozen nonadaptive baseline and evaluate width alongside coverage. An added tuning system must enter the prospective trial inventory rather than hide its search history inside a single winning candidate.

### DtACI: borrow the evaluated update contract, not a blanket guarantee

Gibbs and Candès's 2024 DtACI runs candidate ACI step sizes and reweights their performance online. The paper gives local-interval regret results and distinguishes these from coverage statements with additional assumptions. Its algorithm and analysis also retain weight/share tuning choices; “adaptive” does not mean the procedure has no choices to freeze. [M5]

DtACI remains a research path here. A concrete native experiment would declare the expert grid, initialization, score/quantile estimator, randomization convention, feedback chronology, and aggregation parameters before observation. Its benefit must be checked against the current frozen learner on admitted cohorts, with full cost and failure accounting. The causal router's fixed-share regression ensemble is a useful engineering analogue, but it is not an implementation of the DtACI theorem.

### Sequential confidence: repeated inspection requires a different evidence contract

Howard and coauthors construct time-uniform confidence sequences using specified process conditions, including supermartingale/sub-psi conditions. Their scope can allow dependence and changing estimands under the stated construction. It does not justify an arbitrary iid interval repeatedly checked until a profitable result appears. The inspected text is arXiv `1810.08240v10`; the journal publication is Annals of Statistics 49(2), 2021. [M6]

No confidence sequence or anytime-valid acceptance rule is implemented by the current diagnostics. A native proposal must name the estimand, filtration, boundedness/tail condition, variance process, and error allocation before running. For adaptive candidate search, the candidate-selection history and dependence between comparisons also need explicit treatment. The trial ledger provides prospective accounting needed to study this problem; it does not prove complete historical search, provide a multiplicity correction, or grant sequential validity by itself.

### Drift, tails, and execution costs: descriptive measurements with explicit inputs

Current drift output compares two declared, disjoint chronological windows using empirical KS and one-dimensional Wasserstein distances. It retains both counts and gives `p_value=None`. It does not assert an independent-sample test or a discovered change point. Window changes are part of the experiment configuration; a chosen reference cannot be quietly replaced after seeing an alarm. [Native diagnostics](../../icarus_engine/ascendancy/aura_diagnostics.py)

Equity-path summaries use actual marked equity and should retain the declared initial-capital anchor, elapsed window, and finite tail support. A finite empirical upper-tail mean is not a guarantee about unobserved market losses. Fixed-fill cost sensitivity applies explicitly additional adverse fees/slippage to retained fills and instrument units. It leaves decisions and fill quantities fixed, so it does not estimate liquidity, execution capacity, queue position, or the strategy's response to costs. A changed-fill scenario belongs in a new replay experiment with a different protocol identity. [Native diagnostics](../../icarus_engine/ascendancy/aura_diagnostics.py)

## Public graph API and exact binding rules

```python
from icarus_engine.ascendancy.aura_capability_graph import (
    build_federation_graph,
    validate_graph,
    attach_native_stage_evidence,
    analyze_gaps,
    native_implementation_hash,
)

# Records must be obtained independently from the committed checkout.
# Never fill these fields with a README claim or a placeholder digest.
graph = build_federation_graph(native_sources=verified_native_sources)
retained = worker.retained_run(candidate_id, stage="LOW_FIDELITY_REPLAY")
if retained is not None:
    graph = attach_native_stage_evidence(graph, [retained])
graph = validate_graph(graph)
gaps = analyze_gaps(graph)
```

Each `native_sources` record has exactly `repository`, `revision`, `path`, `git_blob_sha`, and `sha256`. Repository is `reppiks490/Icarus`; revision and Git blob are lowercase 40-character digests; file SHA-256 is a lowercase 64-character digest; path is a contained canonical repository-relative Python path. The source collector must compare the local bytes to the committed Git object and refuse modified or untracked native code. The graph is pure and does not fetch Git objects to establish that fact itself.

The full native dependency digest matches the stage host's byte contract. Sort paths relative to `icarus_engine/`. For each file, update SHA-256 with UTF-8 relative path, one zero byte, and the **binary** SHA-256 of the file bytes. The prefix `icarus_engine/` is excluded from the path component. A stage's manifest `implementation_sha256` must equal that complete inventory digest, and every native record must carry the manifest's source commit. A different revision or helper-file digest refuses attachment.

`retained_runs` is a list of exact `{run, manifest, receipt_json}` records from the host's read-only `retained_run` method. That reader verifies SQLite manifest/artifact/receipt bindings. Attachment independently checks the manifest/run identity, parameters and registration digest, exact native inventory, host/child measurement contract, and raw receipt reconstruction. It does not rerun native science. It retains manifest, host-report, raw-receipt, and combined-artifact hashes together with stage, run, candidate, outcome, submission state, source revision, and data kind.

`validate_graph` checks the compact graph structure and content bindings. **It does not reopen the summarized artifact bytes, consult the evaluator database, independently authenticate Git ownership, or prove that no records were omitted.** Rehashing a fabricated summary is not external attestation. Trustworthy export therefore starts with the independent source collector and retained host reader; the compact graph carries their bound identities for review. A consumer needing fresh proof must reopen those underlying sources/artifacts rather than treating a copied graph as a signed certificate.

Exact reattachment is idempotent and inputs are copied. If the same run ID has a different retained state or artifact identity, build a fresh graph snapshot; do not overwrite the prior immutable interpretation. An empty attachment list is a read-only no-op. Only completed measured reports promote execution. Acknowledgement is additionally required for integration. An evaluator rejection with retained measurement can remain executed while its submission state/reason remain in the underlying retained report.

The schema enforces exact field sets, fixed false authority/authenticity/performance flags, immutable federation pins, unique source-file identities, one revision per repository, complete known-capability file bindings, non-dangling source/evidence/edge references, and an acyclic dependency graph. Documentation-only nodes cannot become implementations. Source inspection cannot become native execution evidence. Unsupported qualification evidence and `qualified` statuses are refused.

Bounds are finite: at most 4,096 sources (4,085 supplied native files plus eleven fixed federation files), 256 nodes, 2,048 edges, 512 evidence records, 128 retained runs per attachment call, and 4 MiB canonical graph JSON. The first applicable bound wins; satisfying the count cap does not waive the byte cap. Only files displayed by native capability nodes receive node-level source-identity evidence; the full source inventory still participates in the execution digest.

### Read-only projection shape

Graph schema is `icarus-aura-capability-graph-v1`. Nodes contain `id`, `title`, `kind`, `status`, `source_ids`, `evidence_ids`, `outputs`, `blockers`, and `acceptance_gates`. Edges contain `source`, `target`, `relation`, and a named `contract`. Relations are `requires`, `consumes`, or `informs`: design influence does not imply a working receiver or an execution prerequisite.

Gap schema is `icarus-aura-capability-gap-analysis-v1`. Each gap contains integer `priority`, `node_id`, `code`, sorted `related_node_ids`, and `reason`. The report carries `graph_sha256`, `analysis_sha256`, counts, all six status counts, the priority policy, and the same false authority flags. Sorting is deterministic by priority, node, code, and related IDs.

An integrated consumer closes a producer's integration gap only when both nodes share the same validated measured/submitted evidence. A host integrated for replay therefore cannot close fitting's gap. This is an evidence-level pairing, not a traversal that treats all downstream nodes as accomplished. Some current source-only nodes intentionally keep integration gaps even when an independent campaign has tested them elsewhere; a dedicated evidence adapter must represent that proof.

## Integration order and concrete exit criteria

1. **Resolve admission blockers before historical expansion.** The snapshot preserves `NO_GOVERNING_DEVELOPMENT_ENROLLMENT`, `IEX_INTERVAL_BOUNDARY_UNVERIFIED`, and `HISTORICAL_RECEIVER_MAPPING_UNAPPROVED`. A protected qualification consumer also lacks independent protected-protocol evidence. Source code and synthetic fixtures cannot clear these gates. The needed deliverable is a reviewed, source-specific enrollment/receiver/interval contract, not a boolean written into the graph.
2. **Finish real consumers of existing artifacts.** Connect the queue, diagnostics, graph, and operator projection to immutable retained native artifacts. Demonstrate read-only inspection, missing versus zero, negative outcomes, unavailable artifacts, and exact retries. Shared stage/host evidence must identify the same run; a capability-wide success label is insufficient.
3. **Complete the AION receiver mapping.** Produce a narrowly admitted profile and test future revisions, imported-late evidence, interval mismatches, and evidence-tier escalation. Preserve source hashes, clocks, representation, and cutoff. This supplies a real path from the existing federation producer into the native signal consumer.
4. **Add admitted delayed feedback.** Freeze prediction/decision/model identities before labels, preserve pending/late/conflicting outcomes, and verify reopen replay. Only then compare an adaptive learner against the frozen native baseline on the same prospective cohort.
5. **Extend uncertainty methods with explicit protocols.** ACI, AgACI, DtACI, and confidence sequences are separately scoped work. Each needs a statistical target, timing and dependence assumptions, implementation tests, and retained positive/negative controls. A descriptive score or resampling quantile is not an implementation shortcut.
6. **Treat qualification as independent work.** Admit historical populations, preserve the complete prospective search inventory, freeze protected exposure, and obtain independent evaluation of the exact code/data/protocol combination. Scientific acceptance, paper acceptance, and live execution authority remain distinct boundaries.

This order reuses existing producers and makes missing contracts actionable. It prevents adding a second learner, ledger, or engine merely because an upstream method is interesting. Expansion earns a new state only when its specific evidence survives the relevant consumer and acceptance gate.

## Verification scope

The graph tests exercise actual native contract validation, smoke evaluation, replay, retained artifacts, and evaluator receipt submission on labeled synthetic fixtures. They also exercise measured negative replay, lost acknowledgement after actual evaluator commit, and host interruption before child evidence retention. Attachment is checked without rerunning replay. Corrupted receipt metrics, missing measurements, changed native dependency bytes, wrong revision, reflected authority, partial/unrelated implementation bindings, source-catalog replacement, dangling identities, cycles, malformed values, and finite bounds are rejected.

Unit fixtures bind actual worktree bytes while using the checkout's existing source revision; uncommitted test-development bytes are not proof of membership in that commit. The final connected campaign must run after the native source commit is fixed and use a clean Git-verified source inventory. Focused component tests do not establish Windows behavior, hosted CI, independent review, remote deployment, or market qualification. Those remain separate integration/release evidence.

## Primary methodological references

[M1]: https://sites.stat.washington.edu/people/raftery/Research/PDF/Gneiting2007jasa.pdf
[M2]: https://users.ssc.wisc.edu/~behansen/718/Politis%20Romano.pdf
[M3]: https://proceedings.neurips.cc/paper_files/paper/2021/file/0d441de75945e5acbc865406fc9a2559-Paper.pdf
[M4]: https://proceedings.mlr.press/v162/zaffran22a/zaffran22a.pdf
[M5]: https://www.jmlr.org/papers/volume25/22-1218/22-1218.pdf
[M6]: https://arxiv.org/html/1810.08240v10

- **M1:** Gneiting, T. and Raftery, A. E. (2007), *Strictly Proper Scoring Rules, Prediction, and Estimation*. JASA 102(477), 359–378. DOI: `10.1198/016214506000001437`. Read definitions and categorical Brier/logarithmic examples; used for scoring decisions above.
- **M2:** Politis, D. N. and Romano, J. P. (1994), *The Stationary Bootstrap*. JASA 89(428), 1303–1313. DOI: `10.1080/01621459.1994.10476870`. Read the original resampling construction and sample-mean conditions. [Stanford's primary technical-report record](https://statistics.stanford.edu/technical-reports/stationary-bootstrap) is dated January 1991; it is distinct from the 1994 journal publication. The scanned journal PDF was read through OCR for the inspected pages.
- **M3:** Gibbs, I. and Candès, E. J. (2021), *Adaptive Conformal Inference Under Distribution Shift*. NeurIPS 34. Read update (2), step-size discussion, and Proposition 4.1; no native ACI implementation is claimed.
- **M4:** Zaffran, M., Feron, O., Goude, Y., Josse, J., and Dieuleveut, A. (2022), *Adaptive Conformal Predictions for Time Series*. PMLR 162, 25834–25866. Read efficiency assumptions/Theorems 3.1 and 3.3 and the AgACI motivation; no universal time-series coverage claim is imported.
- **M5:** Gibbs, I. and Candès, E. J. (2024), *Conformal Inference for Online Prediction with Arbitrary Distribution Shifts*. JMLR 25(162), 1–36. Read section 2.3/Algorithm 1 and distinctions between local regret and coverage results.
- **M6:** Howard, S. R., Ramdas, A., McAuliffe, J., and Sekhon, J. (2021 journal publication; 2018 initial preprint), *Time-uniform, nonparametric, nonasymptotic confidence sequences*. Annals of Statistics 49(2), 1055–1080, DOI: `10.1214/20-AOS1991`; inspected arXiv version `1810.08240v10`. Read the time-uniform definition and sub-psi process conditions before deciding against unsupported sequential guarantees.

[A1]: https://github.com/reppiks490/aion-parallax-research/blob/341388e8efa6902a5416f46d5f52724ba964f65f/aion/contracts.py
[A2]: https://github.com/reppiks490/aion-parallax-research/blob/341388e8efa6902a5416f46d5f52724ba964f65f/aion/store.py
[A3]: https://github.com/reppiks490/aion-parallax-research/blob/341388e8efa6902a5416f46d5f52724ba964f65f/aion/federation.py
[D1]: https://github.com/reppiks490/daedalus-research-os/blob/2682e24ec4caf8a29a7a002685d3612848c64c06/src/daedalus/holdout_budget.py
[D2]: https://github.com/reppiks490/daedalus-research-os/blob/2682e24ec4caf8a29a7a002685d3612848c64c06/src/daedalus/validation.py
[D3]: https://github.com/reppiks490/daedalus-research-os/blob/2682e24ec4caf8a29a7a002685d3612848c64c06/src/daedalus/drift.py
[C1]: https://github.com/reppiks490/icarus-causal-router/blob/878f8df78e0a872fd29b9c2d35e0393328e71549/causal_router/learning.py
[C2]: https://github.com/reppiks490/icarus-causal-router/blob/878f8df78e0a872fd29b9c2d35e0393328e71549/causal_router/journal.py
[O1]: https://github.com/reppiks490/icarus-oracle-blackbox/blob/6f394537845e8d44eb3054c5963578f631926048/code/phase22.py
[R1]: https://github.com/reppiks490/icarus-context-ledger/blob/0feca1e0324caf32b34658b2f07be844932ab06f/dispatch/RIOS_CHARTER.md
[U1]: https://github.com/reppiks490/umbra-sovereign-worlds/blob/b18d8a1a68a46f634b7daf035ed07ff579b275e1/scripts/fleet_continuity.py
