# SCIENCE qualification audit — causality, leakage, statistics, replay

Date: 2026-12-01
Worker: SCIENCE (worker 2 of 4), lead workstream "Complete All Icarus Goals"
Repository: `reppiks490/Icarus`
Branch: `freebuff/3d307ed6556545d2db7dec70`
Authority: `execution_authorized=false`; no live change, deployment, provider call or merge.

## Scope

This pass audited the qualification spine that decides whether research evidence may be
believed: strict candidate causality, temporal/label leakage, statistical admission rules,
and replay/tape integrity. It did not audit Pulse strategy logic, broker routing, provider
credentials, UI, workflows, or the DATA-owned parser/identity kernel except where those
modules feed the four audited axes.

Read first: `AGENTS.md`, `docs/AI_DATA_ACCESS.md`, `GITHUB_NATIVE_DATA_FEDERATION.md`,
`docs/empirical_qualification/*` (README, CURRENT_STATE, TEST_PLAN, BLOCKER_MATRIX,
SOURCE_DATA_TIME, MODEL_ECONOMICS_ROBUSTNESS), and the canonical bus
`reppiks490/icarus-owner-actions` (`START_HERE.md`, `ACTIVE.md`, `collisions.json`,
`owner_status.json`, directives). Bus HEAD observed:
`aacf4b4f4af3ea170932febc7d95e33c80e22d50`; `collisions.json` was empty.

## Result

| ID | Axis | Severity | Status | Finding |
|---|---|---|---|---|
| SCI-C1 | Causality | — | Verified | Strict lead consumes each candidate move once, only after its bar closed before the decision; same-interval agreement is not predictive. |
| SCI-C2 | Causality | High | **Open** | Candidate selection/overlap metrics are computed on full supplied history; nested discovery/validation/holdout selection (CAN-02) is still absent. |
| SCI-L1 | Leakage | High | **Fixed** | Pooled purging used the decision timestamp as if it were label availability; a pre-boundary row could keep a label that closed inside the next slice. |
| SCI-L2 | Leakage | — | Verified | Trainer features read prior bars only, events are as-of, and the single-series 60/20/20 walk keeps a one-row embargo at each edge. |
| SCI-S1 | Statistical qualification | High | **Fixed** | Declared metrics accepted impossible percentages and incoherent runner/TP accounting (e.g. `win_rate=8200`, negative rates, `runner_legs>trades`). |
| SCI-S2 | Statistical qualification | High | **Fixed** | Slot-2 significance ignored that adjacent predictions share 19 of 20 trailing input pairs, and pooled candidate rows at one decision were treated as independent; the test now collapses by decision timestamp and uses Newey-West lag 19. |
| SCI-S3 | Statistical qualification | Medium | **Fixed** | A reviewer's earlier pass still counted after the same reviewer's later failure; only each reviewer's latest verdict now counts. |
| SCI-S4 | Statistical qualification | High | **Open** | No trial-count/alpha-spending control spans multiple operator-search runs; the holdout ledger prevents interval reuse but not repeated testing. |
| SCI-R1 | Replay integrity | — | Verified | Replay structure, chart-bar sequence, fill/PnL arithmetic and summary reconciliation are enforced; tamper regressions added. |
| SCI-R2 | Replay integrity | Medium | **Open** | `subbars_sha256`/`deep_sha256` are equality claims, not re-derived evidence; only an in-process `assess_port_windows` run sets `engine_replay_checked`. |

## Findings and changes

### SCI-L1 — label availability in pooled purging (fixed)

**Defect.** `audit.lead.pairs` recorded `label_ts` at the executed bar's open (the decision
timestamp), and `trainers.dataset.purged_slices` treated that value as when the label was
known. The label actually reads that bar's close, which is only proved by the next bar's
open. With contiguous 1 m fixtures the two coincide, so the existing tests passed; with
gapped/irregular execution bars (renko/range/tick are contiguous by construction) the last
retained pre-boundary row can train on a bar that closes inside the next slice. This is the
unresolved part of TIM-03 (`docs/empirical_qualification/BLOCKER_MATRIX.md`).

**Change.**
- `icarus_engine/audit/lead.py`: every scored pair now carries
  `label_available_ts = exec_bars[i+1]["ts"]`, or `None` for a final bar whose close has no
  witness.
- `icarus_engine/trainers/dataset.py`: `_resolved_before` requires decision, label bar open
  and proven availability to all be strictly before the next slice. A row with missing or
  unknown availability fails closed, so a caller that omits the field cannot silently fall
  back to the leaky decision-time purge.
- `icarus_engine/trainers/rank_slot.py`: the field is propagated to ranker rows and included
  in `rows_sha256`, so a change to split selection changes row identity.

**Evidence.** New `test_pooled_slices_purge_a_label_that_resolves_at_the_next_slice` fails
on the old code (last train availability equals the validation start) and passes now. New
`test_strict_lead_records_when_the_execution_outcome_is_known` pins the availability
semantics, and `test_pooled_purge_fails_closed_without_label_availability` shows that rows
lacking the field are rejected rather than purged by decision time. The pre-existing
pooled-rank test now also asserts availability, not just the decision timestamp.
Availability is the next observed open, a conservative upper bound on the true close: after
a gap it can drop a legitimately closed row, which is the fail-safe direction.

### SCI-S1 — coherent declared metrics (fixed)

**Defect.** `qualification.assess.assess_trade_metrics` checked finiteness, presence and
integer counts, then compared raw numbers against the operator thresholds. A report could
claim `win_rate=8200` ("better" than 82), a negative `same_bar_rate` or
`top_decile_share=-10`, `runner_legs=250` of 200 trades, `tp2_rate=90` with no runner leg,
or a negative `tp_gap_pp=-50` that bypassed the 6 pp ceiling, and be returned as
`thresholds_met_on_supplied_metrics`. A measured reproduction before the fix:

```
win 8200             thresholds_met_on_supplied_metrics
negative same-bar    thresholds_met_on_supplied_metrics
tp2 without runners  thresholds_met_on_supplied_metrics
runner legs > trades thresholds_met_on_supplied_metrics
tune win 8500        thresholds_met_on_supplied_metrics
```

**Change.** `icarus_engine/qualification/assess.py` adds `_incoherent_metrics`: percent
fields, including `top_decile_share`, must lie in 0..100 (hold and tune); duration, ratio
and distance fields, including `tp_gap_pp`, cannot be negative;
`runner_legs <= trades`; TP2 requires a runner leg; and `tp2_rate` cannot exceed the
runner-position share `100 * runner_legs / trades`. Any violation is
`insufficient_evidence` with the offending fields listed under a distinct `invalid` key
(`missing` stays empty), so supplied-but-impossible evidence is not conflated with absent
evidence. Threshold semantics are unchanged; authority stays false.

**Evidence.** Twelve parametrized hold cases, including negative top-decile share and
negative hold/tune TP gaps, plus one tune win-rate case in
`tests_engine/test_operator_qualification.py`; all fail closed. The existing valid runner
fixture (40 runner legs of 200, TP2 18 %) remains admissible.

### SCI-S2 — Slot-2 significance dependence (fixed)

**Defect.** `rank_slot.rank_rows` feeds each prediction from the previous 20 pairs, so
adjacent observations for one candidate share 19 input pairs. `rank_slot.evaluate` called
`significance(..., "naive")` with the default Newey-West lag 0, understating the standard
error and overstating significance. The deep-learning challenger already declares
`minimum_lag=sequence_length-1` for exactly this reason; the ranker did not. Pooling makes
this worse: rows are sorted `(ts, candidate)`, so with 25 candidates the same candidate's
consecutive decisions are 25 rows apart and a fixed lag of 19 never reaches their overlap.

**Change.** `trainers.metrics.significance` accepts optional `clusters`; when supplied it
sums the paired loss differences within each cluster and rescales by decisions/rows, so one
decision contributes one observation to the variance while the series mean remains the
row-weighted difference the artifact reports. `rank_slot.evaluate` clusters by decision
timestamp and keeps `minimum_lag=WINDOW - 1 = 19` over the ordered decision series. A test
with fewer than two observations reports `p=1` instead of zero-variance certainty. The
artifact records `significance.rows`, `significance.clusters` and `cluster_key`. Because
`code_sha256` feeds the study identity, this is a new study for the holdout ledger, not a
silent reinterpretation of an old claim.

**Evidence.** `test_pooled_significance_collapses_rows_from_the_same_decision` builds 25
candidates over 200 decisions with a persistent alternating edge: the per-row test reports
significance and the decision-level test does not.
`test_pooled_significance_preserves_the_row_weighted_mean_with_unequal_decisions` mixes
one-row and 25-row decisions and pins the test mean to the reported row mean, the case that
broke a cluster-mean estimator. `test_a_single_decision_cannot_be_significant` closes the
one-observation hole, and `test_constant_loss_differences_are_not_certainty` shows that ten
identical negative differences report `se=0, p=1` rather than certainty.
`test_ranker_significance_respects_overlapping_input_windows` also
asserts the ranker's row and cluster counts, and
`test_newey_west_minimum_lag_widens_dependent_standard_error` pins the lag mechanism. The
replayed-artifact and point-estimate-only tests still behave as before.

### SCI-S3 — revoked independent review (fixed)

**Defect.** `candidate_qualification.QualificationLedger.snapshot` accumulated every historical
passing independent receipt into `reviewer_sets`. Sequence pass(A) -> fail(A) -> pass(B)
left the gate passing with two "independent reviewers" even though A's latest verdict was a
failure. That lets a revoked approval keep counting.

**Change.** The snapshot orders matching receipts by `observed_at` (append order only as a
tiebreaker), keeps each reviewer's **latest** independent verdict, and counts only
currently-passing reviewers. This applies to every gate, so a stale receipt appended after a
later observation cannot restore any revoked gate. All receipt validation is unchanged.

**Evidence.** `test_revoked_independent_review_does_not_count_after_a_later_pass` covers the
append-order revocation, and `test_out_of_order_receipt_cannot_restore_a_revoked_reviewer`
appends an older approval after a newer failure and still reports only the live reviewer. A
fresh pass from A restores readiness.

### SCI-R1 — replay/tape integrity (verified, regressions added)

`qualification.tape._check_replay` pins real-fill mode, clean window boundary, scale known
before the scored window, source/effective digests, input-patch equality, calendar-aligned
contiguous chart bars, declared range coverage, and a flat end state.
`metrics_from_replay` pins lot identity, complete leg accounting, fill/PnL/commission
arithmetic, summary net and trade-count reconciliation, and window/disjointness for a
tune/hold pair. The new parametrized `test_summary_and_leg_accounting_must_reconcile` covers
inflated net, changed trade count, duplicated leg, changed entry quantity and an index/row
mismatch. No defect was found in these paths.

### Open items (not fixed here)

- **SCI-C2 / CAN-02.** `score_pair` and `rank_slot` still describe candidate quality on the
  full supplied history. Strict lead fixes contemporaneous agreement, not selection across
  many candidates/specs. A nested discovery/validation/holdout protocol is a design decision
  for the lead, not a local patch.
- **SCI-S4 / multiple testing.** The operator gate is per-report. The canonical holdout
  ledger prevents interval reuse across studies, but nothing counts how many candidate
  families/trials were tried before the one being admitted. `candidate_qualification`
  reserves a `multiple_testing` receipt, yet no producer exists. Implementing alpha spending
  or a trial ledger would be a new feature, so it is reported rather than invented.
- **SCI-R2.** A replay result supplied as JSON is a declaration; `subbars_sha256` and
  `deep_sha256` are only compared between the two windows, never re-derived by this module.
  `assess_port_windows` is the path that actually replays and sets
  `engine_replay_checked=True`. Do not read `replay_structure_checked` as exchange parity.
- **DATA-owned blockers remain.** Canonical timestamp semantics, `1M` versus `1m`, 60 m/61 m
  identity, conflicting duplicates and quote-snapshot-versus-OHLC schema are outside this
  pass; see `docs/empirical_qualification/CURRENT_STATE.md` and `BLOCKER_MATRIX.md`.
- **ECON/capacity remain outside authority.** Bar-level replay cannot prove depth, queue,
  impact or latency; no capacity claim is made.

## Verification

Environment: Python 3.12.3, pytest 9.2.0, numpy and xgboost 3.4.1 installed in a temporary
virtual environment (no project dependency or lockfile change). Working tree is the branch
above; no `main` checkout and no merge.

Baseline before edits (head of branch): 69 focused tests passed.

Final command:

```
python -m pytest tests_engine/test_candidate_qualification.py \
  tests_engine/test_operator_qualification.py tests_engine/test_temporal_integrity.py \
  tests_engine/test_slots_2_4.py tests_engine/test_qualification_tape.py \
  tests_engine/test_causal_events.py tests_engine/test_audit.py \
  tests_engine/test_xgb_slot1.py tests_engine/test_deep_learning_challenger.py \
  tests_engine/test_data_integrity.py
```

Result: **174 passed, 8 skipped** (skips are the optional PyTorch deep-learning cases; the
XGB tests ran, not skipped). The first-pass regressions were observed failing before their
fixes. Later audit-driven regressions were written with their fixes and verified by
reverting or directly probing the prior behavior: audit 1 found pooled same-decision rows
and fallback availability; audit 2 found cluster means that changed the row-weighted
estimand and a one-decision significance hole; audit 3 found negative TP-gap/top-decile
values, zero-variance certainty, and append-order gate receipts. All are now closed.

## Coordination

- Canonical bus read before edits; no live reservation overlapped the claimed paths.
- SCIENCE session `science-20261201-qualification-audit` and CLAIM were committed locally in
  `icarus-owner-actions` at `01dd3bb`, and the UPDATE plus COMPLETE at `59d2acb7`, on branch
  `science/20261201-qualification-audit`. **Remote publication is blocked**: this workspace
  has no GitHub write credential for `reppiks490/icarus-owner-actions` (`git push` fails with
  `could not read Username`). The exact records are carried under
  `docs/audits/evidence/2026-12-01-science/` for the lead to file. A pre-push draft with
  prospective timestamps was replaced; these records carry the actual filing time
  `18:50:59Z`.
- Full-tree `python -m coordination_fabric validate` currently stops on a pre-existing
  invalid 2026-10-25 licensing event (`unqualified paths require exactly one repo`), not on
  the SCIENCE records; the session and all three science events (CLAIM, UPDATE, COMPLETE)
  validate individually.
- Disclosure: `trainers/metrics.py` was edited during the audit before its scope expansion
  was filed in the local UPDATE. The collision list was empty and the expansion is now
  recorded, but the ownership note did not precede that edit by wall clock.
- Requests to peers (also recorded in the packet):
  - **DATA**: report timestamp/chart-identity and quote-schema status against the same
    baseline; the schema checks in `trainers/integrity.py` were not modified here.
  - **RELIABILITY**: treat `label_available_ts` and `significance.clusters` as required
    evidence fields; do not re-issue a ranker artifact under the old study identity. Because
    `dataset.py` and `metrics.py` are in the XGB and deep-challenger `CODE_FILES`, their
    study digests also moved: existing artifacts of those slots will fail replay and need
    retraining before qualification, even though their logic did not change.
  - **INTEGRATION**: surface the two new fields in reporting and keep
    `replay_structure_checked` distinct from engine replay and exchange parity.

## Boundary

Changed only science-lane source, its tests, and this audit/evidence addendum. No Pulse,
execution, broker, provider, workflow, UI, `pyproject.toml`, lockfile or `main` change. No
live broker arming, paper/live order, background process, or merge. `execution_authorized`
and `production_decision_authorized` remain false everywhere.
