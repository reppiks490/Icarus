# Handoff log

## 2026-09-22 19:47Z — Grok (xAI)
Read-only Schwab poller in icarus_plant/schwab.py. POST /orders forbidden.
Owner logs in locally every ~7 days. Astra/Opus do not get the token.

## 2026-09-24 — GPT-5.6 Sol

Externalized ICARUS subsystem-rotation and control-plane work to:
- `docs/icarus-control-plane/README.md`
- `docs/icarus-control-plane/SUBSYSTEM_ROTATION_FINDINGS.md`
- `docs/icarus-control-plane/UNIFIED_CYCLE_RUNBOOK.md`
- `docs/icarus-control-plane/HANDOFF_STATE.json`
- `docs/superpowers/plans/2026-09-24-icarus-control-plane-handoff.md`

No engine/strategy/execution code changed. Findings remain revision-pinned and must be reproduced before implementation. The old disconnected scheduled S1-S5 orchestration was diagnosed as lacking durable same-cycle handoff state; the replacement design is one unified sequential control cycle. `execution_authorized=false`.


## 2026-09-24 — GPT-5.6 Sol control-plane runtime

Implemented on `chatgpt/icarus-control-plane-runtime-20260924`:
- dependency-free `icarus_control` canonicalizer/validator/CLI
- versioned `icarus-control-v1` and `icarus-pipeline-v1` contracts
- adversarial receipt/chain tests
- separate evidence-branch storage rule to prevent self-induced snapshot drift
- CI command repair for global `icarus-plant --root` option ordering

Verification status at this log entry: implementation committed, fresh branch CI still required. No strategy/Pulse/broker/trainer logic changed. `execution_authorized=false`.


### Fresh verification evidence

GitHub Actions run `36064742770` on PR #18 completed green on Linux and Windows after the Windows UTF-8 console repair:
- Linux: full `tests_engine`, `icarus-control --help`, plant setup, engine doctor
- Windows: focused plant/bars/doctor tests and plant setup

A later AEGIS matrix/documentation commit means final technical acceptance still requires CI on the final branch head. No merge/deploy/trade authority is implied.


### Authority-graph hardening after first green CI

Before final acceptance, the verifier was extended so:
- claim states are explicit and stage maturity ceilings remain enforced,
- missing/broken/rejected prerequisites and dependency cycles block promotion,
- material OPEN conflicts block promotion,
- RESOLVED/SUPERSEDED conflicts require an explicit reason,
- evidence IDs are collapsed across stages only when content-identical,
- missing lineage parents, lineage cycles, and duplicate-inflated independent origins fail closed,
- structural prerequisites cannot override an S5-reported semantic blocker.

Fresh CI is required again on this expanded head.
## 2026-09-24 — ChatGPT ICARUS empirical/architecture loop
Created a structured research-loop integration corpus on branch
`icarus-loop-integration-2026-09-24`, anchored to main revision
`007e70189945b8e112904cf92b2b1a12e43792d6`.

Canonical entry point: `ICARUS_LOOP_INDEX.md`.

This handoff contains S3 empirical-edge status, attempt accounting, direct repo audits,
provider capability state, S4 point-in-time curve architecture, the implementation plan,
architectural rulings, and the inbox protocol for the remaining loops.

No strategy/runtime code was changed by this handoff.
`execution_authorized=false`.

## 2026-09-27 — Opus: trainer event features as-of the bar (P0 causal repair)
Branch `opus/causal-event-asof`, based on main `f71acde`.

`attach_labels` built `fomc`/`any_macro` from `event_features`, whose window reaches 20h past the
bar, so training rows saw FOMC prints before they happened (SPEC.md: `ts_event <= ts_bar` only).
Trainer rows now use `event_features_asof` (`ts - 6h <= e.ts <= ts`); `attach_labels` takes an
injectable `events=` list. The broad window stays for post-hoc audit/candidate/loser notes only.
`train_file` skip exits now carry `execution_authorized: False`.

Tests: `tests_engine` 531 passed, 2 deselected. The deselected `test_bars.py` ingest tests fail
on main and write into the real checkout's `history/NQ_1m.csv` (the CLI ignores the test's chdir).
Before Slot 2: `audit/run.py::score_pair` `macro_agree` still uses the 20h-ahead window.
`execution_authorized=false`.

## 2026-09-27 — Opus: XGB Slot 1 (frozen spec), holdout ledger, fail-closed qualification
Branch `opus/xgb-slot1` (on top of `opus/causal-event-asof`).

- `trainers/xgb_slot.py`: spec params 1:1, validation-only early stopping, booster sliced to best+1,
  terminal holdout scored once raw vs Slot 0 logit and a null base rate on the same rows
  (`incremental_value_status` PASS only if both are beaten). Isotonic (PAVA, `trainers/calibrate.py`)
  fitted afterwards on the holdout, stored `PENDING_FORWARD`, no holdout metric claimed for it.
- `trainers/ledger.py`: SQLite holdout ledger (`run/trainers/holdout_ledger.sqlite3`). Claim before
  scoring; a different study on an overlapping interval is blocked before training; unreadable = fail closed.
- `trainers/qualify.py`: `VALID_RAW_CHALLENGER` only if the execution rows replay the artifact (reloaded
  booster, re-scored holdout, recomputed baselines, ledger-confirmed claim). The audit's `swap_recommend`
  no longer trusts a file that merely exists.
- CLI: `python -m icarus_engine.trainers --slot xgb`, `python -m icarus_engine.audit --family`.
- No real data was trained: running it consumes that file's holdout in the ledger by design.
`execution_authorized=false`.

## 2026-09-27 — Opus: fixes from the final review of PRs #30-#36
Branch `opus/review-fixes`. Blockers: (1) TradingView range/renko/tick exports stamp bars at the minute floor
plus a millisecond counter; the strict-lead audit read such a bar as closed when its successor's stamp passed,
which let a bar still forming inside the predicted execution minute count as a lead (NQ range vs NQ 1m: 0.627
spurious agreement). Floored stamps are now inferred (or declared: audit `--cand-family range`) and a bar counts
as closed only after its successor's whole stamped minute. (2) Validators trusted whichever ledger an artifact
named and the default ledger was cwd-relative; the canonical ledger is now `$ICARUS_LEDGER`, else
`~/.icarus/holdout_ledger.sqlite3`, and validators trust only it (the study's 23 claims were copied there).
Also: the DATA gate drops every export's last row (may still be forming); VALID states need one-sided
significance at 0.05 against both baselines (Newey-West); empty/refused inputs block with a nonzero exit; every
early POST rejection drains the body; +HHMM offsets parse on Python 3.10; shared artifact/metrics modules.
`execution_authorized=false`.

## 2026-12-01 — Freebuff: cross-loop convergence, S3 freeze, goal completion

Branch `freebuff/fefde241e0f154e517d815bf`, baseline main `3db4db34a46c8e89b750326742b2a5fdb1422690`.

- Read all 16 inbox handoffs plus the migration import index. Verified every pinned
  revision (`449aef1`, `a70df2f`, `425d8c6`, `e3df09a`, `f3570594`) is present and an
  ancestor of the baseline; verified the named durable commits are present.
- Created `docs/icarus/handoffs/convergence/2026-12-01_CROSS_LOOP_CONVERGENCE.md`
  (the missing convergence step) with 27 reconciled claims, duplicate suppression,
  one revision conflict (PROMETHEUS commits absent), configuration/evidence conflicts,
  and no promotion.
- Froze the combined S3 registry: 32 registry rows, 31 attempts, `ATTEMPTS_ADDED=0`
  (inbox build-loop checkpoints kept as non-S3 evidence), `MULTIPLE_TESTING_STATUS=UNCONTROLLED`.
- Added `docs/icarus/research/COLLECTION_ARTIFACT_INTEGRITY_2026-12-01.json`:
  SHA-256 for 38 repo-witnessed AEGIS/Microstructure artifacts at the baseline.
- Added `docs/icarus/GOAL_COMPLETION_STATUS_2026-12-01.md`: every goal from
  ROADMAP P0–P7, control-plane proof obligations, recovery gates, SPEC slots, and
  federation duties, with disposition and next action. Remaining ICARUS-owned gaps:
  brain-evidence production caller, corpus-level CSV manifest, `systems/` spec tree,
  F2 multiple-testing machinery, and F5 simulation-fidelity tagging. The audit-side
  `score_pair` macro window and structured `state.json` were closed in this pass.

Verification (local Linux, CPython 3.12.3, CI extras):
- `python -m pytest tests_engine tests/test_provider_corpus_intake.py -q -o addopts=''`
  → 4315 passed, 145 skipped, 111 subtests passed, 0 failed (684.68s) on the working
  tree; the unmodified baseline was 4,297 passed (659.97s).
- Added the missing audit-side as-of regression
  (`test_audit_macro_flag_reads_only_events_released_by_the_decision`): a macro event
  after the decision cannot set the pair's `macro` flag, with the scored row's
  timestamp pinned so the check cannot go vacuous.
- Implemented the proposed compact control-state index: `icarus_control/state_index.py`
  and `icarus-control state-index FILE` (fail-closed on unknown/missing keys, wrong
  constants, blank pointers, naive timestamps), 16 tests in `tests_engine/test_state_index.py`
  (including schema parity),
  and a pointer-only `state.json` (`active_cycle: null`, no research values).
  Working-tree change; effective on commit.
- Hardened the futures transport boundary: `pump()` and `cancel()` now catch `OSError`
  (ConnectionError/TimeoutError are subclasses), journal `venue_error`, mark the book as
  needing reconciliation, and `flatten_all()` continues through every order instead of
  aborting on the first disconnect. `ambiguous_orders` is a floor, not an addition, so one
  unknown order is not counted twice. 19 tests in `test_futures_execution.py`.
- Marked `instruction.txt` superseded (banner; original preserved) so the old direct-write
  instruction cannot overwrite the validated `state.json` index; annotated
  `coordination/CURRENT_FINDINGS.md` F2 and `ICARUS_INTEGRATION_INDEX.md` accordingly, and
  made the state-index schema's description normative.
- A200 lane: 26 passed; the 7 failures recorded on 2026-10-18 do not reproduce.
- Plant setup exit 0; `icarus-control --help` exit 0; `icarus-mobile-gateway --help` exit 0;
  doctor `ok:true`, `fails:0`, `warns:2`.
- Hosted CI, Windows, browser-visual, owner-PC, phone, and provider freshness were not observed here.
`execution_authorized=false`.

## 2026-12-01 (continued) — research validity, fidelity, evidence ingestion, corpus manifest

Branch `freebuff/fefde241e0f154e517d815bf`, same baseline. Second pass closing the
code-doable gaps the goal ledger had named. Nothing committed or pushed.

- F2 — `icarus_engine/qualification/multiple_testing.py`: Deflated Sharpe Ratio
  (Bailey–López de Prado, per-period, refuses to invent cross-trial dispersion),
  CSCV probability of backtest overfitting (per-block aggregates over the split
  tree), and seeded bootstrap Sharpe intervals. Advisory only; 13 tests include
  noise-vs-persistent-edge discrimination and fail-closed inputs, including zero
  cross-trial dispersion and unestimable PBO coverage.
- F5 — `icarus_engine/feeds/fidelity.py`: explicit schema→resolution ladder
  (daily/intraday bars → 1s → trades → L2 → L3), per-feature minimums, and a
  fail-closed `require_fidelity` over orthogonal capabilities (sub-bar timing,
  trade prints, book depth, order ids); Databento `capabilities()` now publishes
  tags for exactly its seven advertised schemas. 6 tests.
- G3 — `icarus_engine/brain_evidence_ingest.py` + `icarus-engine evidence-record`:
  the first runtime caller (operator CLI) of the strict evidence contract; no
  decision path consumes the events yet. Events use the
  dedicated `evidence` kind and carry a computed canonical SHA-256 plus every
  source's hash, timestamps and transformation revision, so the validated payload
  is reconstructable. Valid evidence is `verified`; invalid evidence is `blocked`
  with its exact blockers, so failed attempts stay auditable; a future-dated
  decision is blocked by the ingestion clock, never verified. Always advisory:
  never authorizes production decisions or execution. 16 tests, CLI exit 0/1/2.
- CONV-05 — `icarus_engine/corpus_manifest.py` + `icarus-engine corpus-manifest`:
  append-only SHA-256 snapshot chain with per-file hashes, chain verification,
  missing/changed detection, symlinks not followed, refusal of unterminated tails,
  and append only after the existing chain verifies, with optional caller-supplied
  lineage metadata per file. 11 tests. It is tamper-evident
  against edits that do not recompute hashes but unauthenticated, and removing
  trailing snapshots leaves a valid prefix: pin the terminal digest externally.
  Generated `docs/icarus/research/REPO_CORPUS_MANIFEST_2026-12-01.jsonl` from the six
  repo-witnessed CSVs with lineage; `--verify` passes (6 files, digest `9d75f4d3…`).
- Closed CONV-05's builder gap with a real repository artifact and wired G3's
  evidence events into the Brain snapshot and panel. F5's guard remains
  library-only until a production simulation boundary exists: APEX `liquidity_topology`
  enforces `require_fidelity` when a simulation is requested (proxy-only depth
  refuses book/queue simulations; depth is tagged from evidence even off-grid),
  `brain_snapshot` exposes an `evidence_ingest` section with per-asset status,
  blockers and computed digest, and the Brain panel renders its counts and blocked
  assets. Latest-evidence selection compares parsed instants, not strings. The licensed historical corpus is not in this
  workspace, so no manifest of it is claimed.

### Second capability discovery pass — every bar adapter, and the tape gate

- The fidelity model only knew Databento and the file hub. One `bar_capabilities()`
  builder in `feeds/fidelity.py` now derives the bar-only declaration from an
  adapter's own interval table (no schema, no ticks, no depth, no order identity;
  `bars_daily` at 1440m or coarser, else `bars_intraday`) and rejects non-minute
  granularities. Yahoo, Coinbase, Kraken and FMP publish it; FMP's is a classmethod,
  so it can be stated without a key. Network adapters report `DECLARED`, never
  `ACTIVE`: an interval table is not entitlement, freshness or bar finality. Yahoo
  states its measured ~10-minute delay; the others say `not_attested`. `HistoryHub`
  now uses the same builder, keeping `ACTIVE` for a locally verified corpus only.
- `icarus-engine fidelity [--schema X] [--simulation Y] [--feed Z]` exposes the
  schema→resolution table, every simulation feature's requirements and the adapter
  declarations. Exit codes fail closed: 1 when a named feature exceeds the data or
  a file corpus is unavailable, 2 for an unknown schema/feature/feed. Always
  advisory (`fidelity_tag_only`); it never authorizes a production decision.
- New gap found and closed: `find_history()` returned any matching path, so a
  header-only or unparsable CSV satisfied go-live's `tape` gate, the doctor's
  history check and the onboarding guide. It now applies the same parsed-bar test
  as serving and capability reporting, and the go-live detail reads "no usable NQ
  CSV". Warm-up falls through to a provider instead of replaying zero bars.

Verification (local Linux, CPython 3.12.3, CI extras):
- `python -m pytest tests_engine tests/test_provider_corpus_intake.py -q -o addopts=''`
  → 4373 passed, 145 skipped, 111 subtests passed, 0 failed (525.59s).
- After the capability-declaration pass, same command on this working tree
  (rebuilt `.venv`, extras `.[dev,ml,bridge,databento]` + `cryptography>=44,<47`)
  → **4,378 passed, 145 skipped, 111 subtests passed, 0 failed (705.16s)**.
  Focused: `test_feed_fidelity.py` 18 passed; feed/bars/plant/doctor/go-live/APEX/
  evidence-ingest selection 107 passed, 1 skipped. CLI probes: a feature that needs
  depth on bar data exits 1, a bar adapter declaration exits 0, and a header-only
  corpus yields `find_history() == (None, None)` with the go-live tape gate false.
- Capability discovery this pass: the offline file history hub (the plant's no-network
  transport) advertised no capabilities at all, so the fidelity model stopped at
  Databento. `HistoryHub.capabilities()` now counts only files the canonical
  parser accepts to at least one bar (header-only, garbage, epoch-zero and
  zero-minute files do not count), selects `bars_daily` at 1440m or coarser and
  `bars_intraday` finer, reports no network/ticks/depth, and returns `UNAVAILABLE`
  when nothing is servable. It deliberately claims no vendor schema: a 20m-only
  corpus cannot claim 1m data. `_feed()` shares the same parsed-bar decision, so a
  header-only finer file falls through to a valid coarser one instead of serving
  zero bars. Tests cover intraday, daily, header-only/invalid, garbage, shadowing,
  empty, and a symbol-scoped hub answer.
- Federation blocker recorded: the canonical coordination bus
  (`reppiks490/icarus-owner-actions`: `START_HERE.md`, `ACTIVE.md`,
  `collisions.json`, directives) is not accessible from this workspace (no local
  copy, `gh` unavailable), so no PLAN/CLAIM note could be published. No overlapping
  reservation was observable; work stayed in this repository's uncommitted tree.
- Focused new tests: 58 passed (53 across the four new modules, 3 consumer, 2 new liquidity cases). `icarus-engine --help` lists both new commands;
  compileall clean; no TODO/FIXME in the new modules.
- Hosted CI, Windows, browser-visual, owner-PC, phone, and provider freshness were
  not observed here; the evidence manifest and licensed corpora remain external.
`execution_authorized=false`.

### Audit pass over the capability claims

An external review of the declaration work found four overclaims; all are fixed:

- **Per-asset overclaim.** A corpus-level declaration let one valid ES CSV make NQ look available. `HistoryHub.capabilities(symbol=...)` now scopes the answer (`scope`, `symbols`). There is deliberately no `summary()` field and no runner-level declaration method: the report must never touch a provider or read the corpus, so the go-live test that forbids provider calls from the report keeps its meaning. A consumer that wants the scoped declaration asks the hub directly.
- **Single-level "L2".** One observed price was enough to tag MBP-10. APEX now counts distinct observed prices: a single level is reported (`book_status: SINGLE_LEVEL`, `depth_levels: 1`) but tagged `bars_intraday`, so `book_pressure` raises instead of simulating a book from one price.
- **FIFO hang.** A FIFO named `NQ_1m.csv` could block a status path forever. Capability counting, serving and `find_history` now accept regular files only (`stat`/`S_ISREG`) and decide availability with the same whole-file parse serving performs, cached by `(path, mtime_ns, size)`. A FIFO is never opened; the test skips where `mkfifo` is unavailable.
- **Dialect split.** `_decode_csv_bytes` is shared by serving and counting, so the capability claim and the bytes actually served cannot disagree; Databento's declaration now carries `kind: "schema"` alongside `dataset`.

Tests added this pass: symbol-scoped capabilities, FIFO exclusion, and a go-live header-only tape gate; APEX, plant and Databento consumers were updated to the scoped/method API.

A second audit pass reproduced a worse case: availability used a 64 KiB head while serving parsed the whole file, so a large CSV with a corrupt tail was declared `ACTIVE` and then raised on the first read. The probe is gone; availability is the serving parse behind the same cache, and a >64 KiB corrupt-tail test asserts `UNAVAILABLE`, no `find_history` hit and an empty feed. The same pass removed `AssetRunner.feed_capabilities()` (no production caller, and putting it in `summary()` would reintroduce provider calls from the report), made `Databento.capabilities()` a keyless classmethod with optional dataset/roll-rule arguments (invalid dataset still exits 2), and returned exit 0 from `fidelity --feed` for any `kind: "schema"` declaration.

A third audit pass tightened the same area: one `_history_candidate()` parser now answers both the per-symbol and corpus-wide filename question, `HistoryHub._feed`'s unreachable `find_history` fallback is gone, and APEX counts a depth level only when both its price and its depth are finite (a NaN or text depth used to make two prices look like a book). A test covers that case.

APEX no longer invents a `ohlcv-1m` schema for a depth-proxy grid it cannot date. `fidelity_tag` now also accepts a resolution name (`bars_intraday`, `bars_daily`, …), so the tag says exactly what is known; unknown names still raise.

### The Strategy Tester now carries its own fidelity tag

The F5 guard was only consulted by APEX evidence, so the dashboard's backtest could fill stops intrabar without saying what backed that path. `feeds.fidelity.replay_fidelity(chart_minutes, source_minutes)` now tags a bar replay: finest chart-forming granularity, simulated chart bar, whether a finer series was stepped, `intrabar_path: "assumed_ohlc_legs"` (the emulator's O/H/L/C leg walk is a model, not observed evidence), the absolute capabilities of the bar data, and per-feature `supported_simulations` — close-only replay yes, `intrabar_stop_target` no on bar data. `run_backtest()` computes it from the frozen sub-bars that aggregate into the requested chart bar (deep bars feed HTF chains only) and returns it as `fidelity`, null when no chart-forming series exists; every existing result field is unchanged. The Strategy Tester header now prints the caveat: `fills assume an OHLC path (bars_intraday, sub-bar steps|chart bars only)`, or `no chart-forming source series`. Tests: the unit tag (daily/intraday, sub-bar steps, coarser/non-dividing/bool/fractional/empty input), a 1-minute replay, an aggregated 5-minute replay stepping 1-minute source bars, three degenerate replays (deep-only, non-divisible, fractional) that must return null, and a zero-bar window that must stay untagged.

Verification (working tree, rebuilt `.venv`, `.[dev,ml,bridge,databento]` + `cryptography>=44,<47`):
- `python -m pytest tests_engine tests/test_provider_corpus_intake.py -q -o addopts=''`
  → **4,429 passed, 145 skipped, 111 subtests passed, 0 failed (669.10s)** on the delivered tree.
- Focused after the last edit: feed-fidelity, backtest-window, frozen-replay,
  backtest-validation, workspace-jobs and research-service → 198 passed; the
  earlier capability selection (APEX, bars, plant, Databento, go-live, market
  data, workspace API, doctor) → 332 passed, 5 skipped.
- Focused for the F2 pass: the five estimation/qualification files → 73 passed;
  adding qualification receipts → 91; the seven-file F2 set with DREAMSTATE →
  143 passed; `test_parallax_dreamstate.py` alone → 52 passed; research-attempts
  alone → 17; qualification receipts alone → 18.
- The go-live suite's "no provider call from the report" test passes unchanged:
  there is no runner-level capability accessor and `summary()` never touches a provider.

### F2: a persistent attempt ledger and a gate that counts it

The ledger named the attempt database and the promotion-gate call as missing while DSR/PBO/bootstrap already existed untethered. `qualification/attempts.py` now records each trial in hash-chained `audit/research_attempts.jsonl` (idempotent identity digest over hypothesis, family, market, data revision, estimator, OOS status, cost model, outcome/failure reason, links, returns hash and per-period Sharpe), keeps the documented attempt fields (family, market, sample/horizon, data revision, estimator, outcome/failure reason, OOS status, cost model, links) and normalizes hypothesis and family identifiers case-insensitively, refuses to append over a broken chain, and every row's identity is re-derived on load. `multiple_testing_gate()` records the candidate, counts the whole recorded family, computes the Deflated Sharpe Ratio over that trial universe, hash-checks the caller's return matrix against each trial's recorded returns before CSCV PBO, and reports a seeded bootstrap interval. A gate result is `eligible_for_research_influence` only when the chain is intact, the family has at least two recorded trials, DSR clears the caller's floor, PBO clears its ceiling and the bootstrap is defined; any missing or uncomputable check is False, never skipped. Thresholds are explicit caller-policy arguments (`--min-dsr`, `--max-pbo`), and the result carries `execution_authorized: false`. `icarus-engine research-gate` exposes it (exit 0 eligible / 1 not / 2 invalid). The ledger is local: its chain detects edits inside the recorded prefix, not truncation to an older prefix, so an external witness is still required. Tests: `tests_engine/test_research_attempts.py` (17) — idempotent recording, case-insensitive identity/family, chain-break and last-row seal refusal, duplicate-hypothesis refusal, concurrent appends, malformed-line reporting, full-family evidence with automatic CSCV partition selection, single-trial and missing-matrix fail-closed, rejected-matrix atomicity, matrix hash mismatch, invalid/future attempts, and CLI exit codes 0/1/2.

### F2 follow-through: the gate now backs the qualification receipt

The gate existed but the promotion plane could still record a passing `multiple_testing` receipt from free text. `multiple_testing_gate()` now accepts an all-or-none candidate binding (`candidate_id`, `candidate_source_repo`, `candidate_source_commit`; also `research-gate --candidate-id/--candidate-source-repo/--candidate-source-commit`). A bound call seals its complete result, including its own `receipt_sha256`, in the hash-chained `audit/research_gate_receipts.jsonl`; every receipt row carries a row seal and previous-row link, and a damaged chain is reported, never repaired.

`verify_gate_receipt()` is the promotion gate: it requires an eligible receipt bound to the exact candidate revision, all four checks true and no authority fields, and it recomputes the family trial count and universe digest from the current attempt ledger. A family that gained a trial after the gate invalidates the receipt instead of leaving a stale pass in place. `QualificationReceiptStore.record()` now refuses any passing `multiple_testing` receipt that does not cite such a receipt, and `candidate_status()` re-runs the same verification so readiness drops (with a "not current" blocker) as soon as the family changes. Candidate qualification and promotion remain evidence-only and shadow-capped.

Tests added: bound gate receipt seal/verify, another-revision and tampered-receipt refusal, all-three-fields requirement, CLI binding, passing receipt with no gate receipt, ineligible gate, family-growth staleness at record time and at read time. Two limits are stated rather than implied: the candidate binding is caller-declared, so verification proves the gate named this revision, not that the candidate's strategy and the cited trial family are the same population; and the gate-receipt chain is local and unauthenticated, detecting edits inside its prefix but not truncation to an older valid prefix, exactly like the attempt ledger. Readiness proves the recorded gate policy was met; it does not prove the thresholds are adequate, and that adequacy is left to reviewer/owner policy rather than invented here. `candidate_status()` and `build_shadow_promotion_event()` now carry the sealed thresholds, checks, bootstrap policy and receipt digest so the policy is visible where promotion is decided; the event builder re-verifies the cited receipt from sealed storage and rejects a mapping that does not match it. Damaged attempt-ledger or gate-receipt storage now produces a blocker/400 instead of escaping as an unhandled exception.

### F2 closure of the second promotion path

The qualification receipt plane enforced the gate, but DREAMSTATE's own `evaluate()` could still set `multiple_testing: true` from the PARALLAX FDR screen alone. It now requires a `multiple_testing_receipt` body with exactly `receipt_sha256`; `verify_gate_receipt()` must find a sealed, eligible receipt bound to that DREAMSTATE candidate id and source commit, and the receipt digest is appended to the candidate evidence trail. A missing, extra-key, ineligible or other-candidate receipt leaves the gate unset and the candidate's stage unchanged, and the receipt's family must match the candidate's `family_id`. The verified digest is stored structurally with the validation, and `candidate()` re-runs `verify_gate_receipt()` at read time: a family that gained a trial, a damaged or missing receipt, or a legacy unbacked pass downgrades the view to `validated` with a `qualification_blockers` entry; snapshot and status stage counts follow the downgrade, with `qualification_downgraded` reported. The existing `deterministic_replay` and `costs_slippage_latency` contract checks were restored ahead of the receipt branch and are covered by a direct test. Tests: the successful qualification fixture and the stale-frozen-q precondition test supply a real receipt; missing, extra-key, other-candidate and unrelated-family receipts are asserted to fail without polluting evidence; a family that grows after a pass and a legacy unbacked pass are asserted to downgrade.

### Boundary reached: canonical bus read, owner action queue recorded

The canonical cooperation bus `reppiks490/icarus-owner-actions` was found to be publicly readable from this workspace (read-only clone at `aacf4b4`), contrary to the earlier local note. Its compiled `START_HERE.md` (2026-10-25) sets the stopping point at **phone pairing**, holds the full restart, and pauses new subsystem/defaults work. That compiled view is stale: later bus events through 2026-11-25 register active subsystem sessions and claims. Read-only checks against the sibling repositories also succeeded: AION `60954aa2` and DAEDALUS `b40ac86c`. No sibling file was modified.

Independent local checks on this tree: the merged phone correction `8ec6199d…` is an ancestor of HEAD, PR #471 is closed/merged (`36b3c1f6…`), and `tests_engine/test_phone_access_proxy.py` passes 37 tests. `icarus-control state-index state.json` is VALID; `icarus-engine doctor --json` reports `ok:true`, 0 fails, 2 warns; `corpus-manifest --verify` revalidates the recorded chain (terminal snapshot `9d75f4d3…`); `git diff --check` is clean. The full suite result for this tree remains 4,421 passed, 145 skipped, 111 subtests, 0 failed (601.60s), all local Linux.

The Engine provider manifest (read-only checkout `30e87915`) names the external data blockers: Intrinio, Quiver, Alpaca and Tickstream credentials missing; Unusual Whales and Finnhub authentication blocked; Alpha Vantage partial; Databento depth integrity blocked because primary feature files are absent with $0.026704 of its $34.344215 allocation remaining. The bus is readable but not writable (dry-run push fails for missing GitHub username), so no session/PLAN/COMPLETE record could be published.

No new subsystem or defaults code was started in this boundary pass; the open gaps are dispositioned in the ledger rather than silently dropped. The remaining work is recorded as an owner action queue in [the completion ledger](docs/icarus/GOAL_COMPLETION_STATUS_2026-12-01.md#owner-action-queue-each-item-needs-the-owner-or-an-external-system). The first blocker is owner review/commit of the 57 uncommitted paths; nothing was committed or pushed.

### F1: a shared minimum-data contract and typed refusal

Research jobs could describe provider capabilities but could not declare what their own input had to contain. `icarus_engine/data_contract.py` adds a strict `icarus-minimum-data-contract-v1` declaration — required and numeric fields, minimum observations, an optional freshness bound, required data capabilities, `allow_null`, and a timestamp field — validated by `parse_data_contract()`. `validate_data_contract()` reports every failure with a stable code (`missing_field`, `null_field`, `non_numeric`, `insufficient_rows` over distinct timestamps, `missing_timestamp`, `duplicate_timestamp`, `unordered_timestamp`, `future_observation`, `stale_observation`, `missing_as_of`, `capability_missing`, `invalid_as_of`, `row_not_object`) rather than a free-text error; a freshness bound requires an explicit `as_of` instead of comparing the data with itself; `require_data_contract()` raises `DataContractError` carrying that report.

`run_backtest(..., data_contract=...)` now checks the declared source bars before building strategy state. A failed contract stops the job with the full typed report; a passing one is returned as `data_contract` with `authority: research_only`, both authority flags false, and an explicit `scope` showing that deep HTF bars are outside the checked set. The same contract is forwarded by `start_job` for dashboard research jobs. Source capability tags come from the same `feeds.fidelity` model, so a contract cannot claim book depth from bar data. Tests: `tests_engine/test_data_contract.py` (parsing, every failure code, authority, capability refusal, invalid declaration) and a backtest-window regression proving the job refuses before replay and records a passing check. This closes the contract half of F1; adapters still raise their own native errors, so the uniform adapter-wide taxonomy remains open.

### F1 closure: one failure taxonomy for every feed adapter

Each adapter previously raised its own `ValueError`/`RuntimeError`/`TimeoutError` text, so a caller could not tell a timeout from a missing credential or a refused subscription without parsing English. `icarus_engine/feeds/errors.py` now provides one closed taxonomy: fourteen codes from `feed_configuration` to `feed_data_invalid`, each carried by a `FeedError` with `provider`, `retryable`, JSON-safe `context`, and a `to_dict()` receipt record stamped `authority: feed_failure_only` with both authority flags false. Unknown codes fail closed, and an unrecognized native exception is classified as `feed_unavailable` rather than being relabelled as transport, credential, or entitlement failure.

Backward compatibility is explicit: `FeedError` derives from `RuntimeError`, configuration and data errors also mix in `ValueError`, timeouts also mix in `TimeoutError`, and local file errors also mix in `OSError`. Existing handlers and message-based assertions therefore keep working. `classify_feed_error()` maps `HTTPError` 401/403/429/5xx, `URLError`, `TimeoutError`, malformed JSON, and generic I/O onto the taxonomy; 429 is retryable even though a generic 4xx is not.

Every adapter boundary now raises it: shared `http_json` (Coinbase/Kraken), Coinbase candles and `quote_increment`, Yahoo `_get`/`_chart`/`mintick`, FMP credential and response handling, Databento configuration/credential/SDK/closed/dead-session/snapshot paths, the Databento and Coinbase event adapters, and the local CSV parser/reader. `feeds/__init__.py` re-exports the classes and helpers, and [the taxonomy document](docs/icarus/FEED_FAILURE_TAXONOMY.md) records the codes, adapter coverage, compatibility, and limits.

A second pass closed the remaining public-boundary escapes the first review found: Coinbase trades-page transport and malformed trade rows, Databento trade-record conversion, invalid Coinbase/Kraken/Yahoo granularities, undecodable UTF-16 CSVs, `http_json` invalid retry/timeout values, non-finite context values, and the Databento `prepare_live`/`refresh_live` SDK re-raises all now produce typed errors. A third pass closed the six boundaries the second review then reproduced: Kraken OHLC rows, Yahoo non-object chart payloads, Databento historical `get_range`, Databento `mbo_snapshot` live-session construction, `DatabentoContinuousEvents.history`, and `event_bar_to_bar`. `mbo_snapshot` uses the shared `feed_boundary` helper, so that helper is no longer test-only. `FeedFileError` has its own `feed_file_unreadable` code instead of reusing `feed_unavailable`, and the shared price validator carries the calling adapter's provider instead of a generic one. The taxonomy now has a production consumer: `AssetRunner._feed_failed` stores the record for the exception behind a poll failure and `summary()["feed_failure"]` exposes it, while the human `last_error` string is unchanged; a successful poll clears it. `feeds/__init__.py` re-exports through `errors.__all__` instead of a duplicated name list.

Tests: `tests_engine/test_feed_errors.py` (47) covers the closed code set, every default class, native-base compatibility, HTTP/transport/timeout/malformed classification, retryability, strict-JSON receipts, the boundary helper, every adapter public boundary (including event pages/records and invalid granularities), and the runtime consumer. `tests_engine/test_activation_runtime.py` asserts the runner records `feed_timeout` with the right provider, exposes it through `_summary()`, and clears it after recovery. Focused run with the existing feed suites: 203 passed, 48 subtests passed. Full suite (four chunks, `tests_engine` + `tests/test_provider_corpus_intake.py`): **4,476 passed, 145 skipped, 111 subtests passed, 0 failed** in 813.09s; 4,621 collected. The go-live safeguards are unchanged and their 14 tests pass (`broker_armed: false`). No execution, restart, or production-decision authority was added.

### Phone work deferred under the owner directive

The owner directed that a blocked phone pairing/app task be deferred and must not stall other ICARUS work. The phone client remains code-complete and its iOS/Android bundles export locally, but a local Android debug APK attempt was interrupted by a workspace resource limit before producing an artifact; no APK is claimed. Physical install, Expo project linking, a reachable HTTPS gateway, and signing remain owner/external actions, recorded in [the completion ledger](docs/icarus/GOAL_COMPLETION_STATUS_2026-12-01.md#owner-directive-phone-work-deferred-2026-12-01) and [the phone README](mobile/README.md). The portable Windows zip is independent and unchanged; the NSIS installer and GUI remain unverified in this Linux workspace. The live restart hold and trading-authority safeguards stay in place.
