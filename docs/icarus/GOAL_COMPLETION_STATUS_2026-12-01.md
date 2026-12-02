# ICARUS Goal Completion Ledger — 2026-12-01

**Baseline:** `3db4db34a46c8e89b750326742b2a5fdb1422690` (`main`, 2026-11-30).
**Authority:** `execution_authorized=false`, `production_decision_authorized=false`.
**Durability:** `REPO_WRITE=UNCOMMITTED_LOCAL`. Every change in this pass is in
the working tree; nothing is committed or pushed from here, so the S3 freeze and
the `state.json` index take effect only once the owner commits them.
**Purpose:** close the ICARUS-owned goals this pass could close, and keep the rest
explicit with a named next action rather than an implied completion. This is a status and
evidence record, not a promotion, release, or execution authorization.

## How to read this ledger

| Disposition | Meaning |
|---|---|
| `VERIFIED_COMPLETE` | The goal's own exit criterion was met and evidence was produced in this pass. |
| `IMPLEMENTED_NOT_EXERCISED` | Code and tests exist; the goal's real-data/real-environment run has not happened. |
| `OPEN_ICARUS_OWNED` | A known, actionable gap inside ICARUS. Next action is named. |
| `BLOCKED_EXTERNAL` | Requires the owner's PC/phone, provider credentials/entitlement, hosted CI, or a sibling repository that is not accessible here. |
| `OPEN_EXTERNAL_REPOSITORY` | The sibling repository is readable, but the named proof is absent or incomplete there and must be fixed by that repository's owner. |

## Verification evidence produced in this pass

Run 2026-12-01 on the working tree at the baseline plus this pass's changes, Linux /
CPython 3.12.3, repository CI extras installed (`.[dev,ml,bridge,databento]`,
`cryptography>=44,<47`). The pre-change baseline row is kept so the two are not
conflated:

| Check | Result |
|---|---|
| `TZ=UTC python -m pytest tests_engine tests/test_provider_corpus_intake.py -q -o addopts=''` | **4,297 passed**, 145 skipped, 111 subtests passed, 0 failed (659.97s) — unmodified baseline |
| same command on the working tree after all three passes' code/test changes | **4373 passed, 145 skipped, 111 subtests passed, 0 failed** in 525.59s |
| same command after the capability-declaration pass | **4,378 passed, 145 skipped, 111 subtests passed, 0 failed** in 705.16s |
| same command after the audit fixes (symbol-scoped declarations, ≥2 observed price levels for L2, FIFO-safe exact availability, resolution-named tags) | **4,385 passed, 145 skipped, 111 subtests passed, 0 failed** in 736.40s |
| same command after the second audit fixes (exact availability parse, `l2_book` depth tag, keyless Databento declaration, dead runtime method removed) | **4,386 passed, 145 skipped, 111 subtests passed, 0 failed** in 696.53s |
| same command after the second and third audit passes (exact availability parse, keyless Databento declaration, `l2_book` tag, one shared history-filename parser) | **4,387 passed, 145 skipped, 111 subtests passed, 0 failed** in 610.55s |
| same command after the replay-fidelity pass (Strategy Tester tag, degenerate replay tests, header caveat) | **4,390 passed, 145 skipped, 111 subtests passed, 0 failed** in 648.02s |
| same command after the F2 attempt-ledger pass (hash-chained ledger, fail-closed gate, `research-gate` CLI) | **4,403 passed, 145 skipped, 111 subtests passed, 0 failed** in 582.99s |
| same command after the F2 promotion-receipt wiring (sealed candidate-bound gate receipts, storage-verified promotion event, read-time currency check) | **4,419 passed, 145 skipped, 111 subtests passed, 0 failed** in 664.99s |
| same command after the DREAMSTATE gate wiring (sealed receipt required and family-tied, structured digest, read-time currency check and legacy-pass downgrade) | **4,420 passed, 145 skipped, 111 subtests passed, 0 failed** in 686.49s |
| same command after the third-audit fixes (restored replay/cost contract preconditions, status-backed read-time currency for snapshot and status) | **4,421 passed, 145 skipped, 111 subtests passed, 0 failed** in 601.60s |
| same command after the F1 minimum-data-contract pass (`data_contract.py`, typed refusals, backtest preflight, duplicate/order/freshness hardening) | **4,429 passed, 145 skipped, 111 subtests passed, 0 failed** in 669.10s |
| `tests_engine/test_multiple_testing.py` (DSR / CSCV / bootstrap) | 13 passed |
| `tests_engine/test_research_attempts.py` (ledger, seal, gate, CLI) | 17 passed |
| `tests_engine/test_qualification_receipts.py` (gate-backed receipt, policy) | 18 passed |
| `tests_engine/test_data_contract.py` (declare/validate/refuse) + backtest integration | 7 + 1 passed in the focused backtest set |
| `tests_engine/test_feed_errors.py` (closed code set, native-base compatibility, HTTP/timeout/JSON classification, every adapter boundary including depth/lifecycle cleanup, runtime consumer) | 47 passed |
| Full suite on the delivered tree, `tests_engine` + `tests/test_provider_corpus_intake.py`, split into four balanced chunks to fit the local command limit | **4,476 passed, 145 skipped, 111 subtests passed, 0 failed** in 813.09s total (226.75 + 175.14 + 233.76 + 177.44); 4,621 collected = 4,476 + 145 |
| `tests_engine/test_golive.py` + `test_workspace_golive.py` (unchanged live-authority safeguards) | 14 passed |
| `tests_engine/test_feed_fidelity.py` | 25 passed |
| `icarus-engine fidelity --schema … --simulation …` / `--feed …` | exit 0 for supported, 1 when the feature exceeds the data or the file corpus is unavailable, 2 for unknown input |
| `tests_engine/test_brain_evidence_ingest.py` | 16 passed |
| `tests_engine/test_corpus_manifest.py` | 11 passed |
| `test_a200_listing_crosswalk.py` + `test_a200_runtime_feed.py` | 26 passed (the 7 failures recorded 2026-10-18 do not reproduce) |
| `python -m icarus_plant --root /tmp/icarus-plant-ci setup` | exit 0 |
| `icarus-control --help` | exit 0 |
| `icarus-mobile-gateway --help` | exit 0 |
| `python -m icarus_engine.cli doctor --json` | `ok: true`, `fails: 0`, `warns: 2` |
| `icarus-control state-index state.json` | `VALID`, exit 0; `tests_engine/test_state_index.py` 16 passed |
| `icarus-engine corpus-manifest . --verify` on the repo-witnessed CSVs | `ok: true`, 6 files checked, terminal digest `9d75f4d3…` |
| `tests_engine/test_brain_evidence_consumer.py` + `test_apex_liquidity.py` fidelity enforcement | 3 + 5 passed |
| Git ancestry of all five inbox pinned revisions | all present and ancestors of HEAD |
| 38 collection artifacts hashed at HEAD | recorded in [COLLECTION_ARTIFACT_INTEGRITY_2026-12-01.json](research/COLLECTION_ARTIFACT_INTEGRITY_2026-12-01.json) |

These are local Linux results. They are not hosted CI, Windows, browser-visual,
owner-PC, phone, or provider-freshness verification.

## Goal register

### A. Masterbuild P0 — restore clean qualification

Source: [docs/icarus_masterbuild/ROADMAP.md](../icarus_masterbuild/ROADMAP.md).

| # | Exit criterion | Status | Evidence / next action |
|---|---|---|---|
| A1 | CI `icarus_plant --root ... setup` invocation correct | `VERIFIED_COMPLETE` | Exit 0 above; corrected and recorded in [CI_VERIFICATION.md](../icarus_masterbuild/CI_VERIFICATION.md). |
| A2 | Linux and Windows workflows confirmed | `BLOCKED_EXTERNAL` (hosted portion) | Linux is qualified locally. Windows/hosted exact-head CI was not run from this workspace. |
| A3 | Green baseline recorded before architectural code changes | `VERIFIED_COMPLETE` | 4,297-test pre-change green baseline on `3db4db34…`; 4,373 after all three passes' code/test changes (working tree); recorded above and in [HANDOFF_LOG.md](../../HANDOFF_LOG.md). |

P0 is locally satisfied; its hosted-CI half remains an external observation.

### B. Cross-loop convergence and S3 freeze

Source: [ICARUS_LOOP_INDEX.md](../../ICARUS_LOOP_INDEX.md) convergence rule.

| # | Goal | Status | Evidence |
|---|---|---|---|
| B1 | Ingest every inbox handoff with source identity | `VERIFIED_COMPLETE` | 16 handoffs + import index read; all pinned revisions verified as ancestors. |
| B2 | Reconcile claims and record dispositions | `VERIFIED_COMPLETE` | 27 canonical claims in [the convergence record](handoffs/convergence/2026-12-01_CROSS_LOOP_CONVERGENCE.md). |
| B3 | Preserve duplicates, conflicts, and failed attempts | `VERIFIED_COMPLETE` | Duplicate, revision, configuration, and evidence sections; the PROMETHEUS `REVISION_CONFLICT` and the Bitcoin mempool `EVIDENCE_CONFLICT` are kept open. |
| B4 | Append newly discovered attempts without resetting the ledger | `VERIFIED_COMPLETE` | `ATTEMPTS_BEFORE=31`, `ATTEMPTS_ADDED=0`, `ATTEMPTS_AFTER=31`; build-loop checkpoints recorded as non-S3 evidence rather than inflating the trial universe. |
| B5 | Freeze the combined S3 registry | `VERIFIED_COMPLETE` (working tree; effective on commit) | Freeze marker in [S3_EMPIRICAL_EDGE_REGISTRY.md](research/S3_EMPIRICAL_EDGE_REGISTRY.md) and [ATTEMPT_LEDGER.md](research/ATTEMPT_LEDGER.md), which point to the canonical counts in the convergence record: 32 registry rows, 31 attempts, no promotions. |
| B6 | Make collection claims falsifiable at the current revision | `VERIFIED_COMPLETE` | 38 artifact SHA-256 identities at HEAD. |

### C. Control-plane proof obligations

Source: [docs/icarus-control-plane/HANDOFF_STATE.json](../icarus-control-plane/HANDOFF_STATE.json) `next_proof_obligations`.

| # | Obligation | Status | Evidence / next action |
|---|---|---|---|
| C1 | Final-head CI for the repo-native control verifier | `BLOCKED_EXTERNAL` (hosted CI) | `icarus_control` is on `main`; `icarus-control --help` exit 0 and its tests run in the green suite. Exact-head hosted CI was not re-run here. |
| C2 | AION gap-history tamper detection | `OPEN_EXTERNAL_REPOSITORY` | The sibling repository is now publicly readable (read-only clone at `60954aa2`). Its `EventStore.verify_chain()` hash-checks events and sources but not the `source_gap_history` transition rows; the gap table is append-trigger protected yet its rows are outside the chain. No sibling files were modified. Next action: the AION owner must extend chain verification (or add an independently witnessed digest) and return the proof. |
| C3 | DAEDALUS descendant-snapshot protected-evidence lineage | `OPEN_EXTERNAL_REPOSITORY` | The sibling repository is publicly readable (read-only clone at `b40ac86c`). Read-only inspection of `src/daedalus` and `tests` did not find descendant-snapshot/protected-evidence lineage wiring. No sibling files were modified. Next action: the DAEDALUS owner must implement and prove it, or publish the existing implementation location. |
| C4 | Recover current ARGUS implementation | `BLOCKED_EXTERNAL` | No canonical repository established; fail closed. |
| C5 | Recover current ATHENA implementation | `BLOCKED_EXTERNAL` | No canonical repository established; fail closed. |
| C6 | Establish canonical NEXUS implementation/ownership | `BLOCKED_EXTERNAL` | No canonical repository established; NEXUS admission also blocked (`CONV-06`). |
| C7 | Establish canonical ORACLE implementation/ownership | `BLOCKED_EXTERNAL` | No canonical repository established; fail closed. |

### D. Recovery and release gates

Source: [docs/recovery/ICARUS_RECOVERY_STATUS.md](../recovery/ICARUS_RECOVERY_STATUS.md) "Remaining gated work".

| # | Gate | Status | Next action |
|---|---|---|---|
| D1 | Owner-side restart, `warm:true`, sustained observation, rendered dashboards | `BLOCKED_EXTERNAL` | Owner runs [PRIME_AS_IS_RESTART.md](../recovery/PRIME_AS_IS_RESTART.md) on the PC. |
| D2 | Provider authentication, entitlement, freshness, history | `BLOCKED_EXTERNAL` | Use Engine GitHub Actions provider lanes; never extract secrets. |
| D3 | Engine FR-1 PRs #137, #142, #209 | `BLOCKED_EXTERNAL` | Gated on preregistration and recoverable versioned evidence in the Engine repository; no evaluation or ledger write authorized here. |
| D4 | Engine PR #141 advisory package | `BLOCKED_EXTERNAL` | Offline research package with no runtime adapter; remains disconnected. |
| D5 | Physical phone pairing and store signing | `BLOCKED_EXTERNAL` | Needs owner device, Expo project linking, reachable HTTPS/private host, signing credentials. |

### E. Frozen spec slots and research pipeline

Source: [SPEC.md](../../SPEC.md); implementation in `icarus_engine/trainers/`.

| # | Goal | Status | Evidence / next action |
|---|---|---|---|
| E1 | Slot 1 XGB per frozen spec with validation-only early stopping and sliced booster | `IMPLEMENTED_NOT_EXERCISED` | `trainers/xgb_slot.py`, `tests_engine/test_xgb_slot1.py`; green. No real-data run: no OHLC bar corpus is present (`history/` holds only `.gitkeep` files and `events/macro.example.csv`), and a run consumes the file's holdout claim in the ledger by design. |
| E2 | Holdout ledger with claim-before-score and cross-study blocking | `IMPLEMENTED_NOT_EXERCISED` | `trainers/ledger.py`; green. |
| E3 | Fail-closed qualification replay of the artifact | `IMPLEMENTED_NOT_EXERCISED` | `trainers/qualify.py`, `tests_engine/test_qualification_receipts.py`; green. |
| E4 | Slot 2 candidate ranker | `IMPLEMENTED_NOT_EXERCISED` | `trainers/rank_slot.py`, `tests_engine/test_slots_2_4.py`; green. |
| E5 | Slot 3 regime model (skipped without a vol/rate series) | `IMPLEMENTED_NOT_EXERCISED` | `trainers/regime_slot.py`; green. |
| E6 | Slot 4 fail model (requires ≥30 losers from journal) | `IMPLEMENTED_NOT_EXERCISED` | `trainers/fail_slot.py`; green. |
| E7 | Swap recommendation only when teacher artifact, overlap, and agreement gates pass | `IMPLEMENTED_NOT_EXERCISED` | `audit/run.py`, qualification tests; green. Stays false in practice: no trained artifact exists. |
| E8 | Six-zip unzip/fetch path | `IMPLEMENTED_NOT_EXERCISED` | `icarus_engine/unzip_batches.py` is spec-driven (`spec.BATCHES`, `CSV_REPO`) and clones/fetches then unzips; the archives themselves are external and not in this repository. |
| E9 | Real-data training and evaluation | `BLOCKED_EXTERNAL` | Requires the owner's CSV corpus and explicit authorization to spend a holdout. Not performed. |

### F. Masterbuild P1–P7 programs

Source: [docs/icarus_masterbuild/ROADMAP.md](../icarus_masterbuild/ROADMAP.md);
assessment in [SYSTEM_ASSESSMENT.md](../icarus_masterbuild/SYSTEM_ASSESSMENT.md).

These are multi-phase programs, not single deliverables. Each program's own
one-line exit criterion is assessed separately below; meeting it does **not**
imply live-venue verification, production readiness, or execution authority.

| # | Program | Roadmap exit criterion | Exit status | Present capability on this revision | Remaining ICARUS-owned code work | External / owner gate |
|---|---|---|---|---|---|---|
| F1 | P1 capability/provenance substrate | Unsupported feeds fail explicitly; research jobs can declare minimum data contracts | MET (locally) | Provider catalogs/registry; discovery registry with fail-closed provenance; market-universe probe and listing-crosswalk states (`CURRENT`/`STALE`/`INVALID`); corpus-intake receipts with source hashes; capability discovery UI. New `icarus_engine/data_contract.py`: a strict `icarus-minimum-data-contract-v1` declaration (required/numeric fields, minimum distinct observations, freshness bound requiring an explicit `as_of`, required capabilities, timestamp field) with typed failure codes (`missing_field`, `null_field`, `non_numeric`, `insufficient_rows`, `missing_timestamp`, `duplicate_timestamp`, `unordered_timestamp`, `future_observation`, `stale_observation`, `missing_as_of`, `capability_missing`, `invalid_as_of`, `row_not_object`). `run_backtest(data_contract=...)` checks the declared chart-forming source bars before replay and raises `DataContractError` with the full report; a passing check is returned as `data_contract` with `authority=research_only`, no execution authority, and an explicit `scope` naming deep HTF bars as unchecked. `start_job` forwards the same contract for dashboard jobs. | — (all adapters now raise the shared taxonomy at their public boundaries; [FEED_FAILURE_TAXONOMY.md](FEED_FAILURE_TAXONOMY.md) records the codes, and `AssetRunner.summary()["feed_failure"]` exposes the record; the codes are delivery-failure evidence, not entitlement/freshness proof) | Provider credentials, entitlement, and freshness |
| F2 | P2 research validity | Every promoted strategy carries search-context-adjusted evidence | PARTIAL | New `icarus_engine/qualification/multiple_testing.py`: Deflated Sharpe Ratio (Bailey–López de Prado), CSCV probability of backtest overfitting, and seeded bootstrap Sharpe intervals, all fail-closed and advisory-only (tests in the evidence table). Attempt ledger (documentation), holdout consumer ledger, qualification replay, fail-closed promotion gates. New `icarus_engine/qualification/attempts.py`: an idempotent, hash-chained `audit/research_attempts.jsonl` records each trial's identity and per-period Sharpe with the ATTEMPT_LEDGER's family, market, estimator and outcome fields, verifies row identity on load and refuses to append over a broken chain; `multiple_testing_gate()` records the candidate, counts the whole recorded family, computes DSR over that universe, hash-checks the caller's return matrix against each recorded trial before CSCV PBO, and reports a seeded bootstrap interval, failing closed on any missing or uncomputable check. `icarus-engine research-gate` exposes it with exit 0/1/2. Thresholds are explicit caller policy; the gate grants no execution authority. A gate result can now be bound to a candidate revision and sealed in `audit/research_gate_receipts.jsonl`; `QualificationReceiptStore` refuses a passing `multiple_testing` receipt unless it cites a sealed, eligible, candidate-bound gate receipt whose recorded trial family still matches the ledger, and `candidate_status` re-checks that at read time so a new family trial revokes readiness until the gate is re-run. The DREAMSTATE candidate gate now requires the same sealed receipt before it can set `multiple_testing: true`; it must also name the candidate's own family, and `candidate()` re-verifies the stored digest at read time so a grown family, a damaged receipt or a legacy unbacked pass downgrades to `validated` with a blocker (also in snapshot/status counts) instead of reporting a stale pass. The candidate binding is caller-declared: the proof says the gate named this exact revision, not that the strategy and the cited trial family are the same population; the local receipt chain cannot detect truncation, so it needs the same external witness as the attempt ledger. Readiness proves the recorded policy was met, not that its thresholds are adequate; the sealed thresholds, checks, bootstrap policy and digest are surfaced in qualification status and the shadow promotion event for reviewer judgment, whose builder re-verifies the cited receipt from storage. | Candidate-bound gate receipts now back every passing `multiple_testing` qualification receipt (see below); remaining: automatic gate invocation at promotion (the operator still runs `research-gate` with the matrix), parameter-neighborhood/regime stability and explicit negative-control batteries | Real data and holdout-use authorization |
| F3 | P3 execution truth | Deterministic simulated broker tests cover recovery and mismatch scenarios | MET (simulated library) | `icarus_futures/`: order state machine with `PARTIALLY_FILLED`, `PENDING_CANCEL`/`PENDING_REPLACE`, OCO, ambiguous/lost-ack handling and a rejection taxonomy; deterministic `Intent.intent_id` with duplicate suppression; risk→journal→venue submission; restart rebuild from a hash-chained journal without resubmission; `reconcile()` venue readback and mismatch gate; `flatten_all()`; IBKR paper adapter; fee reconciliation. **19 tests** in `tests_engine/test_futures_execution.py` cover duplicates, fills during cancel, overfill, lost ack, disconnect, restart, mismatch, torn journal, live fail-closed, a lost poll readback (`OSError`), and a cancel-time disconnect that fails closed instead of raising and no longer aborts `flatten_all()`. **Scope limit: a tested library, not a runtime path — no runtime code constructs `ExecutionEngine` or `RiskGovernor`.** | Runtime wiring of this execution/risk path into a live surface; live venue adapter(s) beyond the paper path | Live credentials and owner authorization (disabled by direction) |
| F4 | P4 portfolio risk | Portfolio risk is evaluated before execution intent reaches adapters | MET (library; simulated) | `RiskGovernor` enforces gross and cluster notional, daily/rolling loss, max drawdown, data age, volatility shock, event blackouts, session windows, and global pause; contract-value normalization; metals $500k cluster test (600k vetoed, 500k allowed); `flatten_all()` tested. **Same scope limit: the governor is instantiated only in tests, not by a runtime path.** | Runtime wiring; volatility targeting, correlation-based clusters, per-event/session risk *budgets*, end-to-end portfolio stress | None for the paper path |
| F5 | P5 microstructure expansion | Simulation fidelity is tagged and never exceeds underlying data resolution | PARTIAL | New `icarus_engine/feeds/fidelity.py`: schema→resolution ladder (bars → 1s → ticks → L2 → L3), per-feature minimums, and fail-closed `require_fidelity` rejection; APEX `liquidity_topology` now calls `require_fidelity` when a simulation is requested: observed depth is tagged `l2_book` (not MBP-10) only when at least two distinct prices survive (tagged from the evidence itself, so depth that falls off the requested price grid still counts when two levels remain); a single observed level is reported as depth but tagged at bar resolution and cannot back a book simulation, proxy-only topology is bar-derived, and a book-depth or queue simulation on proxies raises instead of returning a proxy as depth. The capability model is orthogonal (`sub_bar_timing`, `trade_prints`, `book_depth`, `order_ids`), aggregate trade tapes support trade-flow work without pretending to have depth, and Databento `capabilities()` publishes tags for exactly its seven advertised schemas. The Strategy Tester now tags every replay that has a chart-forming source series (`null` otherwise): `run_backtest()` returns a `fidelity` block naming the finest chart-forming granularity, the simulated chart bar, whether finer sub-bars were stepped, and the fill model's `assumed_ohlc_legs` path, with `supported_simulations` distinguishing close-only replay from intrabar claims that bar data cannot support. The fill path is labelled as a model assumption rather than evidence (tests in the evidence table). APEX liquidity topology keeps true depth distinct from proxy fields; MBP-10 and MBO use separate sessions/entitlements; micro collection stores aggregate trades as trades (not MBO) with continuity checks. The offline file history hub now reports capabilities from files the canonical parser actually accepts: header-only, garbage, epoch-zero and zero-minute files contribute nothing, granularities come from usable filenames, resolution is `bars_daily` at 1440m or coarser and `bars_intraday` finer, empty corpora are `UNAVAILABLE`, and no vendor schema is invented (a 20m-only corpus cannot claim 1m data). Serving uses the same parsed-bar decision, so a header-only 1m file no longer shadows a valid 20m file; `find_history` now applies that test too, so warm-up, the go-live tape gate and the onboarding guide cannot report a tape from a header-only or unparsable file. One `bar_capabilities` builder now backs every other bar adapter: Yahoo (measured ~10-minute delay), Coinbase, Kraken's documented intervals and FMP (including its `FMP_API_KEY` requirement) declare bar-only resolution, no ticks/depth/order identity, and no vendor schema, with status `DECLARED` because an interval table is not entitlement or freshness; `ACTIVE` stays reserved for the locally verified file corpus. `icarus-engine fidelity [--schema …] [--simulation …] [--feed …]` exposes the schema/simulation table and those declarations, exiting non-zero when a requested feature exceeds the data or no corpus is servable | Refuse non-bar simulation requests at the backtest boundary once the tester exposes them; event sequencing/clock-quality checks; queue/latency models; adverse-selection diagnostics | Licensed MBO/L1/L2 corpora |
| F6 | P6 audit/operations | Important incidents are reconstructable and privileged local tampering cannot be silently hidden by rewriting local history | NOT MET | Evidence graph, system audit, control receipts, hash-chained journals, integrity UI, deterministic replay tests | Independent/witnessed checkpoints (a local chain cannot stop truncation to an older valid prefix); fault injection/chaos qualification; feed-gap and stale-data SLOs | None |
| F7 | P7 scale | Distributed studies and larger surfaces only after P0–P6 | NOT STARTED | — | Deliberately unstarted until P0–P6 exit criteria are met | — |

Reading the table: P3 and P4 meet their own written exit criteria on the simulated/paper
path, which is what those criteria ask for. Both are tested libraries only: nothing in the
runtime constructs the futures engine or the risk governor, so neither claim extends to a
live execution surface.
P1, P2, P5, and P6 have concrete code work left, distinct from the external
gates listed beside them; F2, F5, and G3 are now partially implemented rather than
untouched, and their remaining wiring is named explicitly.

### G. Futures integration and evidence-plane obligations

Sources: [coordination/FUTURES_INTEGRATION_VERIFICATION_20261017.md](../../coordination/FUTURES_INTEGRATION_VERIFICATION_20261017.md),
[AGENTS.md](../../AGENTS.md).

| # | Goal | Status | Evidence / next action |
|---|---|---|---|
| G1 | Brain evidence authorization flags are strictly boolean and fail closed | `VERIFIED_COMPLETE` | `brain_evidence.py` strict validation; 30 focused cases pass in the green suite. |
| G2 | Metals risk-cluster budget restored after catalog mapping regression | `VERIFIED_COMPLETE` | Focused cluster/qualification tests green; $600k rejected, $500k allowed. |
| G3 | `brain_evidence` has a production caller (source-to-Brain ingestion path) | `PARTIAL` | New `icarus_engine/brain_evidence_ingest.py` + `icarus-engine evidence-record`: builds typed evidence from a payload, validates causality/freshness/provenance, and records an idempotent `evidence` event (valid → `verified`, invalid → `blocked`, both audited) containing a computed canonical SHA-256 over the normalized evidence and every source's hash, timestamps, and transformation revision, so the validated payload is reconstructable rather than discarded. Future-dated decisions are recorded as `blocked` by the ingestion clock, never `verified`. Never authorizes production decisions or execution. Tests cover valid, future-dated, lookahead, missing authorization, stale, malformed, and CLI exit codes 0/1/2 (count in the evidence table). The Brain snapshot now exposes an `evidence_ingest` section (event counts, per-asset latest status selected by parsed instant rather than lexical timestamp, blockers, and computed digest) and the Brain panel renders its counts and blocked assets; no strategy/qualification decision path reads the events yet. |
| G4 | Audit `score_pair` macro window uses as-of event features | `VERIFIED_COMPLETE` | `audit/lead.py` stamps each strict-lead pair with `event_features_asof(decision_ts)`, so the 20h-ahead `event_features` window is confined to explicitly post-hoc candidate/loser notes. New pinning regression: `test_audit_macro_flag_reads_only_events_released_by_the_decision` (future event → `macro=False`, released event → `macro=True`). |
| G5 | Consume the shared Engine evidence plane instead of local key discovery | `BLOCKED_EXTERNAL` (Engine) | Provider collection receipts exist locally; live collection and entitlement are Engine-side. |
| G6 | Provider ownership/bounded failover preserved (Intrinio here, others in Engine) | `VERIFIED_COMPLETE` (documented) | Consistent statements in `AGENTS.md`, `GITHUB_NATIVE_DATA_FEDERATION.md`, and the provider collector; no duplicate collector added. |

### H. Repository hygiene

| # | Goal | Status | Evidence |
|---|---|---|---|
| H1 | No TODO/FIXME markers left in shipped Python packages | `VERIFIED_COMPLETE` | `grep` over `icarus_engine`, `icarus_plant`, `icarus_bridge`, `icarus_control`, `icarus_futures`, `icarus_mobile_gateway`, `icarus_agent`, `tools`: zero matches. |
| H2 | `state.json` is a structured control-state index | `VERIFIED_COMPLETE` (working tree; effective on commit) | `state.json` now carries `icarus-state-index-v1` pointers only (`active_cycle: null`, no research values), validated by the new `icarus-control state-index state.json` command (`icarus_control/state_index.py`, fail-closed: unknown/missing keys, wrong constants, blank pointers, naive timestamps). Tests: `tests_engine/test_state_index.py` (16, including a parity check against `coordination/schemas/state-index.schema.json`). The index names the convergence record, artifact-integrity file, S3 registry, attempt ledger, and this ledger as its manifests. It is an **inert pointer layer**: nothing consumes it at runtime yet; the validator and its tests are its only readers. `instruction.txt` now carries a superseded banner, so the old direct-write instruction cannot silently overwrite it. |
| H3 | Convergence record exists | `VERIFIED_COMPLETE` | This pass created `docs/icarus/handoffs/convergence/2026-12-01_CROSS_LOOP_CONVERGENCE.md`. |
| H4 | Collection artifacts are integrity-witnessed | `VERIFIED_COMPLETE` | 38 SHA-256 identities at HEAD. |

## Owner directive: phone work deferred (2026-12-01)

The owner directed that a blocked phone pairing/app task be deferred rather
than allowed to stall unrelated ICARUS engineering. Status at this record:

- The phone client code, identifiers, icons, iOS and Android JS bundle exports
  are complete and green locally.
- A local Android debug APK was attempted; the Gradle build was interrupted by a
  workspace resource limit before it produced an artifact. No APK is claimed.
- Physical install, Expo project linking, a reachable HTTPS/private gateway,
  signing, and store distribution remain owner/external actions. They are
  deferred, not completed and not cancelled.
- Desktop packaging is independent of the phone work: the portable Windows zip
  is built and checked; the NSIS installer and GUI were not verified in this
  Linux workspace.

This deferral does not lift the live restart hold and does not change trading
authority: `golive` still reports `broker_armed: false`, the go-live tests still
pass, and `execution_authorized=false` /
`production_decision_authorized=false` remain in force.

## Remaining ICARUS-owned gaps (the real open list)

1. **`G3` final wiring.** The bounded ingestion caller now exists (module + CLI,
   idempotent, blocked evidence still audited), and the Brain snapshot consumes the
   events for its status surface, but no strategy/qualification decision path does.
   Next action: wire it into the shadow/research decision path under its own
   provenance review; do not promote evidence into live authority.
2. **`CONV-05` historical corpus manifest.** The machinery now exists
   for the repo-witnessed CSVs, and it has been run: [REPO_CORPUS_MANIFEST_2026-12-01.jsonl](research/REPO_CORPUS_MANIFEST_2026-12-01.jsonl)
   records six CSVs with SHA-256 and lineage; verification passes with terminal
   digest `9d75f4d3…`. The chain is unauthenticated and trailing snapshots can be
   dropped, so that digest must be anchored externally. The licensed historical
   multi-level corpus is still not in this workspace; run the command where it lives.
3. **`CONV-26` `systems/<system>/spec/` tree.** The migration directive's
   repository-native target is not instantiated. Next action: decide whether to
   instantiate it; do not create empty scaffolding that implies active workers.
4. **F2 promotion wiring.** DSR/PBO/bootstrap, the persistent attempt ledger
   (`qualification/attempts.py`, hash-chained, idempotent), the fail-closed gate
   and the `research-gate` CLI all exist and are tested. A passing
   `multiple_testing` qualification receipt is now refused unless it cites a
   sealed, eligible, candidate-bound gate receipt, readiness is re-checked at
   read time so a family that grew after the gate revokes readiness until the gate
   is re-run, and the DREAMSTATE candidate gate requires the same sealed receipt
   before it can set `multiple_testing: true`. Remaining: automatic gate
   invocation when the return matrix becomes available (the operator still runs
   `research-gate`); the gate itself cannot invent per-trial returns.
5. **F5 sequencing and queue models.** Resolution tagging exists and every bar
   adapter now declares its own capabilities (Databento schemas; history hub;
   Yahoo, Coinbase, Kraken, FMP), with `icarus-engine fidelity` exposing the table;
   the Strategy Tester now tags every replay that has a chart-forming source
   series (finest chart-forming granularity, chart bar, sub-bar steps, and its
   `assumed_ohlc_legs` fill-path model) and shows that caveat in its header
   instead of claiming intrabar evidence, and event sequencing/clock quality,
   queue/latency models, and licensed MBO/L1/L2 corpora remain.

Apart from the open items in the disposition table above and this list, the
ledger's rows are verified complete, implemented but not exercised on real data
(which requires the owner's data and holdout authorization), or blocked outside
this workspace.

## Canonical coordination and owner direction observed 2026-12-01

The canonical bus `reppiks490/icarus-owner-actions` is now publicly readable from
this workspace (read-only clone, HEAD `aacf4b4`). Its compiled
`coordination/START_HERE.md`/`ACTIVE.md` are a **2026-10-25 snapshot**; they say
the stopping point is phone pairing, the full restart is **HELD**, and new
subsystem/defaults work is paused. That view is stale: the bus contains later
events through **2026-11-25** registering active subsystem sessions and claims
(Omnigenesis, local inventory #505, UMBRA #506, and others), and the compiled
view itself is repeatedly described as stale. No later owner directive lifting
the pause was found, but active agents are working; this pass therefore treats
the open ICARUS gaps as deferred below rather than as a current prohibition.

The bus record (from 2026-10-25) describes phone correction `8ec6199d…` as a
draft PR #471; that record is stale. Independent check: the commit is an ancestor
of this workspace HEAD, PR #471 is closed and merged (merge commit `36b3c1f6…`),
and `tests_engine/test_phone_access_proxy.py` passes **37 tests** here.

The bus is readable but not writable from this workspace: a dry-run push fails
with `could not read Username for 'https://github.com'`. No session, `PLAN`,
`CLAIM`, `UPDATE`, or `COMPLETE` record could be published, so the local tree
cannot be represented as bus-coordinated. This is an access limitation, not a
claim that the bus is unavailable.

The Engine provider manifest (`reppiks490/Icarus-engine`, read-only checkout
`30e87915`) records the current shared lane state: Intrinio, Quiver, Alpaca and
Tickstream credentials `MISSING`/`BLOCKED`; Unusual Whales and Finnhub
`BLOCKED_AUTHENTICATION`; Alpha Vantage partial with entitlement limits; SEC
EDGAR and official economic events live (BLS 403 fallback); Databento depth
`INTEGRITY_BLOCKED_PRIMARY_FEATURE_GAP` with $34.317511 spent of $34.344215
allocated ($0.026704 remaining). Credential presence is never treated as
authentication, collection, freshness, or consumption.

## Owner action queue (each item needs the owner or an external system)

1. **Review and commit the working tree.** The tree has 71 accumulated
   changed/untracked paths from this workstream, all uncommitted
   (`REPO_WRITE=UNCOMMITTED_LOCAL`); nothing was pushed.
   The S3 freeze, `state.json` index, and all F2 evidence take effect only after
   the owner commits them. This is the first blocking action.
2. **Physical phone pairing — deferred by owner directive 2026-12-01.** The
   client code is complete and its iOS/Android JS bundles export locally, but
   installing it needs the owner's PC/phone, a linked Expo project, a reachable
   HTTPS/private gateway hostname (`8792` gateway, `8791` private engine), and
   store signing. This item no longer blocks other ICARUS work; it is recorded,
   not completed. A local Android debug APK attempt was interrupted by a
   workspace resource limit and produced no artifact.
3. **Full restart decision.** Per the bus, restart is held. Follow
   [PRIME_AS_IS_RESTART.md](../recovery/PRIME_AS_IS_RESTART.md) on the PC when
   the owner chooses. The bus reports Windows short-path/stopped-port and visual
   CI gaps; those were not independently reproduced here.
4. **Provider credentials/entitlements.** Repair or replace the blocked GitHub
   Actions credentials at their source: Engine
   `config/data_ingestion_manifest.json` names each provider's workflow and
   evidence path; the values live only in GitHub Actions Secrets and are not
   readable by any agent. Databento depth recovery additionally needs the
   missing primary feature files or a separately recorded budget allocation; do
   not weaken the integrity gate.
5. **Licensed corpus and holdout authorization.** The historical multi-level
   corpus is not in this workspace; run `corpus-manifest` where it lives and
   anchor its digest externally. Real-data training E9 additionally needs the
   owner's explicit authorization to spend a protected holdout.
6. **Hosted exact-head CI.** Linux, Windows, and browser workflows have not been
   run on this exact working tree from here; all verification in this ledger is
   local Linux.
7. **Sibling-repository proof.** AION C2 gap-history chaining and DAEDALUS C3
   descendant-snapshot lineage remain with their owning repositories (read-only
   inspection above). ARGUS, ATHENA, NEXUS, and ORACLE still have no canonical
   implementation/location established here.
8. **Bus write access.** Publish this session's plan/evidence/complete record
   when a GitHub write credential or owner relay is available; the bus is
   read-only from this workspace.
9. **Engine FR-1 PRs #137, #142, #209.** They remain gated on preregistration and
   recoverable versioned evidence in the Engine repository; no evaluation or
   ledger write is authorized here. This is an Engine/owner decision.
10. **Engine PR #141 advisory package.** It remains an offline package with no
    runtime adapter; connect it only through an explicit Engine decision.

## Disposition of the open ICARUS gaps

| Gap | Disposition this pass | Why / next action |
|---|---|---|
| G3 decision-path evidence wiring | DEFERRED | `ingest_decision_evidence` and the Brain status surface exist, but no strategy/qualification decision path consumes the events. This needs a provenance review and a decision-path contract, not an unreviewed gate edit. |
| CONV-05 historical corpus manifest | BLOCKED_EXTERNAL | The repo-witnessed six-CSV chain verifies (`9d75f4d3…`), but the licensed multi-level corpus is absent. Run `corpus-manifest` where it lives and anchor the digest externally. |
| CONV-26 `systems/<system>/spec/` tree | OWNER DECISION | The migration target is not instantiated; creating empty scaffolding would imply active workers. Decide whether to instantiate it. |
| F2 automatic gate invocation | BLOCKED_INPUT | The gate cannot invent per-trial returns. It remains operator-invoked until a return matrix is available; DREAMSTATE and receipt paths already enforce the sealed result. |
| F5 sequencing/clock and queue models | DEFERRED | Resolution tagging and replay caveats exist; event sequencing/clock-quality assessment and queue/latency models need licensed event data and a separate design. |
| F1 declared minimum-data contract / uniform failure taxonomy | MET (locally) | `data_contract.py` provides the shared declaration and typed refusal, `run_backtest` enforces it, and every adapter raises `feeds.errors.FeedError` subclasses from one closed code set at its public boundary (`tests_engine/test_feed_errors.py`, 47 tests). `AssetRunner.summary()["feed_failure"]` exposes the record, so the taxonomy has a production consumer. The codes describe why delivery failed; they do not prove entitlement, freshness, or authority. |
| F6 fault injection / feed SLOs | OPEN | Journals are hash-chained and replay-tested, but independent/witnessed checkpoints, fault injection and feed-gap/stale-data SLOs remain. |
| F7 scale | DELIBERATELY NOT STARTED | The roadmap gates it on P0–P6; starting it would violate its own sequencing. |

The Windows 8.3 short-name and closed-loopback-port regressions named by the
bus now have local source/test coverage in `restart_defaults.py` and
`test_restart_defaults.py` (the tests pass in the Linux suite); actual Windows
execution is still an external CI gate.

## External blockers (kept explicit, never relabelled as success)

- Owner PC: restart, `warm:true`, sustained uptime, rendered dashboards.
- Owner phone: pairing, Expo project, HTTPS/private host, store signing.
- Providers: credentials, entitlement, quota, licensing, current freshness.
  Intrinio, Quiver, Alpaca, Tickstream, Unusual Whales, Finnhub, Alpha Vantage,
  and Databento depth have named blockers in the Engine manifest above.
- Sibling repositories: AION and DAEDALUS are readable but their proof gaps
  remain; ARGUS, ATHENA, NEXUS, ORACLE, and PROMETHEUS still lack a canonical
  accessible implementation here. The owner's public repository listing on
  2026-12-01 contains only Icarus, Icarus-engine, aion-parallax-research,
  daedalus-research-os, icarus-causal-router, icarus-csv-evidence-lab, and
  icarus-owner-actions; no repository for the first five exists there.
- Hosted CI: exact-head Windows/Linux/browser runs for the current branch.
- Coordination bus: readable, not writable from this workspace.

## Authority statement

No result in this ledger increases trading authority. Research maturity,
collection volume, test counts, and documentation completeness are not
executable-edge evidence. `execution_authorized=false` and
`production_decision_authorized=false` remain in force.
