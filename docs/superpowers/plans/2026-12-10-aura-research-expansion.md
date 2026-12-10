# AURA research expansion implementation plan

Spec: docs/superpowers/specs/2026-12-10-aura-research-expansion-design.md
Base: 4a14d547a9939866d95a4656c1bc11a673f6dc33
Coordination: chatgpt-20261210-aura-expansion-0a4241

## Global Constraints

Preserve native stage order, immutable candidate/protocol identity, independent data admission, exact retained evidence and resource accounting. Actual December source enrollment/export/evaluation remains blocked by its three recorded gates. No protected-data relabeling, fabricated stage receipts, arbitrary candidate code, provider collection/spend, desktop restart, live-order activation, or edits outside claimed paths. Every new capability must have an executable consumer and meaningful verification. Task implementers do not spawn subagents or publish remotely. Commit only owned files. Parent handles independent review and integration. Existing peer Qlib, server and dashboard/UI paths remain read-only.

## Task 1: Deterministic source adapter and consumed provenance

Owned files: ascendancy/aura_source_adapter.py, ascendancy/aura_dataset_io.py, ascendancy/aura_source_contracts.py, ascendancy/aura_worker.py, ascendancy/aura_worker_adapter.py; matching test_aura_source_adapter.py, test_aura_dataset_io.py, test_aura_source_contracts.py and test_aura_worker_adapter.py. Synthetic source fixtures under tests_engine/fixtures/aura/source_adapter are owned by this task. Parent owns CLI and larger campaign integration.

Read the adapter design report supplied in the dispatch, then implement a deterministic bar/source transform demonstrated on permitted fixtures. Bind original source bytes, source identity, explicit interval convention, receiver contract, transform revision, universe/grid/horizon and emitted dataset to a versioned provenance object. Preserve clock information and round conservative fractional-second upper bounds upward. Reject missing/duplicate/inconsistent/nonfinite/invalid-OHLC input; no silent row removal or imputation.

Preserve v1 registry behavior; add exact explicit v2 registration and independently supplied reviewed admission binding. Read/hash provenance through the same descriptor/handle-safe boundary as input. Child measurement revalidates its semantics and hash. Retained run manifest and native evidence include the actual provenance identity. An unconsumed sidecar is insufficient.

Expose a real reusable registered-input reader for later stages without constructing a fake smoke worker. Preserve Windows/POSIX containment and old fixture behavior. Demonstrate actual deterministic export into native smoke execution, provenance tamper/refusal, mismatched transformation/registry refusal, and explicit refusal of the unresolved December path. Tests must cover actual computation and negative conditions. Do not add public raw vendor data.

## Task 2: Faithful native replay and bounded measurement

Owned files: backtest.py, ascendancy/aura_replay_worker.py, test_aura_replay_worker.py and test_aura_backtest.py. Runtime remains read-only unless parent separately claims a necessary seam.

Read the replay design report. Implement an explicit replay-only policy seam that evaluates the actual immutable weighted-sum mechanism using feature values known by each decision. Preserve existing Pulse defaults and web callers. The closed policy may not execute candidate code.

Freeze exact replay source/configuration, complete expected grid including warmup/liquidation, instrument/timeframe identities, position sizing, entry/exit timing, fees and slippage. Preserve full decisions and fills with consumed feature/source identity. Run a paired predeclared baseline under identical source/configuration. Partial/coarse source, future features, altered artifacts, impossible price geometry and native errors are refused honestly.

Expose pure bounded evaluate_payload(payload) for the common stage host. Return actual metrics plus retained execution artifacts and explicit authority/assumption fields. The host owns evaluator submission. Demonstrate positive and null candidate behavior, real-price economic identity, same-bar/lookahead counterexample, coarse/incomplete source refusal, deterministic replay and compact evidence bounds.

## Task 3: Actual fitting and chronological walk-forward measurement

Owned files: ascendancy/aura_fitting_worker.py and test_aura_fitting_worker.py.

Read fitting-design.md. Reuse native trainers.logit.fit_newton/predict_sign with strict upstream validation. Fit a declared baseline and baseline-plus-immutable-score augmentation on identical training rows, using only training-fitted preprocessing. Preserve models and separate later-window prediction artifacts. Candidate weights never change.

Protocols must be predeclared in candidate metadata; include exact feature sets, target conversion, regularization/iterations, all windows, purging/embargo and improvement thresholds. Evaluation labels and their availability must not enter earlier fit decisions. WALK_FORWARD evaluation windows follow and remain disjoint from the earlier ablation comparison window. No claim of global model-family optimization or causal proof.

Expose pure bounded fitting/comparison helpers and evaluate_payload(payload) for the common host. Return actual model/prediction identities and measured paired metrics. Test future-label and future-preprocessing perturbations, train-only standardization, wrong fold boundaries, deterministic stored-model replay, negative/no-contribution cases, and native-stage submission through parent integration. Active Qlib peer files are read-only.

## Task 4: Ablation and frozen baseline comparison

Owned files: ascendancy/aura_comparison_worker.py and test_aura_comparison_worker.py.

Read comparison-design.md and consume Task3's reviewed pure fitting interface. Implement ABLATION before WALK_FORWARD using a dedicated preregistered development comparison window. Remove the claimed score contribution, refit the baseline under equal data/budget conditions and retain all paired predictions/results. No zeroing a displayed metric or narrative-only ablation.

Bind protocol, data, mechanism, baseline and fitted artifacts. Distinguish scientifically negative contribution from invalid execution. Preserve source/evaluation identity and native stage semantics. Demonstrate a useful signal, an uninformative/duplicate signal, baseline mismatch refusal, evaluation-window leakage refusal and deterministic artifact verification.

## Task 5: Common durable native stage execution

Parent-owned ascendancy/aura_stage_worker.py and test_aura_stage_worker.py; shared CLI integration follows Task10.

Provide a fixed allowlist of native measurement modules for LOW_FIDELITY_REPLAY, ABLATION and WALK_FORWARD. Read exact independently enrolled input/provenance; bind candidate, stage protocol, source, implementation and resource limits before execution. Run trusted modules in bounded subprocesses with no candidate command construction.

Retain immutable canonical request/report/artifacts in a dedicated SQLite ledger with OS-level exclusion, hashes, strict report validation and two-phase local-persist/native-submit recovery. One candidate/stage identity cannot silently rerun different evidence. Replay/ablation/walk-forward use real stage eligibility and evaluator budgets. Preserve interruptions as unknown accounting when evidence was never retained; do not fabricate successful retry. Exact retained submission retry must not charge twice.

Test actual native stage receipts, process timeout, corrupt stored artifact, crash before/after native submission, concurrent ownership refusal, exact retry and attempted stage skipping.

## Task 6: Complete trial accounting and measured diagnostics

Owned ascendancy/aura_trial_ledger.py, aura_diagnostics.py and matching tests.

Implement a preregistered family/trial inventory that preserves proposed, attempted, refused, interrupted, inconclusive, failed and passed states with immutable identities and idempotent transitions. A finite predeclared family can report transparent Bonferroni/Holm calculations on eligible valid p-values; it must not claim adaptive validity from the original unverified exchangeability assumption. Missing trials and unknown assumptions remain visible.

Implement concrete diagnostics over retained outcomes: Brier/log-loss/reliability measurements where probabilities exist; empirical drift distance with explicit reference/current windows; drawdown and empirical tail losses; fee/slippage sensitivity from actual traded units; and deterministic block-resampling summaries with stated assumptions. Reuse native metrics where correct. No probability or coverage guarantees without qualifying assumptions; descriptive diagnostics cannot advance protected stages.

Use independent numerical oracles and controlled positive/null/shift fixtures. Wire results into the campaign/projection so these are consumed capabilities.

## Task 7: Durable bounded experiment queue

Owned ascendancy/aura_experiment_queue.py and matching tests.

Build an explicit operator-invoked queue for the fixed native stage workers. Bind immutable experiment/candidate/protocol identities, bounded attempts, prerequisites and budget. Persist claims/leases and exact outcomes; distinguish active worker from abandoned work, prevent duplicate charging, and keep failed/refused experiments visible. No background activation or scheduled provider calls. Three empty attempts disable the job with an explicit reason.

Test process interruption and recovery, concurrent claims, budget exhaustion, failed prerequisite, cancellation and exact idempotency. Demonstrate a real multi-candidate fixture campaign through the native stages, not a mocked-success queue.

## Task 8: Read-only operator evidence projection

Owned ascendancy/aura_projection.py, matching Python tests and test_aura_projection_browser.cjs.

Read actual retained smoke/stage/trial/queue artifacts without constructing new state or granting authority. Expose current candidate stage, metrics, null/baseline comparisons, provenance, resources, submission state, diagnostic assumptions and unresolved gates. Missing/stale/corrupt/interrupted states have explicit reasons.

Provide an operator-consumable JSON projection and self-contained HTML export through the parent CLI, with safe escaping and accessible comparison controls. Exercise the actual rendered output against real measured positive and negative runs. Shared server/dashboard/ascendancy UI paths are reserved by peers; publish a concrete consumer interface handoff rather than overwrite them. Do not describe an offline export as an installed HTTP/dashboard route.

## Task 9: Source-bound federation capability and dependency graph

Owned ascendancy/aura_capability_graph.py, matching tests and docs/icarus/AURA_SOURCE_METHODS.md.

Inventory relevant current federation repositories and native modules by inspected immutable revision. Map producer -> evidence -> consumer -> acceptance gate; distinguish implemented, executed, integrated, qualified, blocked and unknown. Reuse existing AION, DAEDALUS, causal-router, ORACLE, context-ledger and native contracts where appropriate; README claims alone do not establish execution.

Implement graph validation and deterministic gap analysis that rejects cycles, dangling evidence and inconsistent source identities. Prioritize missing consumers/blocked prerequisites before adding duplicated mechanisms. Bind actual campaign evidence into the graph and operator projection. Add primary-source research for uncertainty, drift, sequential testing and robust evaluation with exact applicability/assumption notes.

## Task 10: Connected campaign, CLI, platform verification and publication

Parent-owned aura_cli.py, verify.py, test_aura_cli.py, test_aura_campaign.py, fixtures/aura, AURA_RESEARCH.md and AURA workflows.

Integrate committed task work sequentially after independent review. Add explicit operator CLI routes for export/admission, native stage execution, fitting/comparison artifacts, trial inventory, bounded queue, diagnostics and read-only report/graph. Preserve old CLI behavior and structured JSON errors.

Execute and retain a connected positive/null campaign with truthful native stage progression, full artifact identities and exact retry. Run meaningful corruption, chronology, failed-fit, malformed-data and budget counterexamples. Record measured performance/resource bounds without inventing guarantees. Route new tests into canonical Verify and actual Windows checks; exercise browser output. Complete broad branch review, fix concrete findings, publish reviewed commits, inspect exact hosted jobs and merge only through the normal authorized gate. Preserve pending wider jobs explicitly if any. Save substantive evidence and updated worker source maps after actual implementation.
