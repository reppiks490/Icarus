# SCIENCE evidence-scope and replay-identity audit — 2026-12-01

Scope: causal event features, the pinned operator gate's direct-call surface,
and XGB/ranker replay identity. No execution, provider, workflow, UI, `main`
or merge change. Code head `45b6c26d96c335d1089c78c8161a31f46b43f8b8`.

## Findings and fixes

### S1. Asset-scoped events were applied to every symbol

`history/events/macro.example.csv` documents an `AAPL earnings` row with
`scope=AAPL`, and `load_event_csv` preserves `scope`. The feature functions
accepted an `asset` argument but never read it, and `audit.lead.pairs` sets the
strict-lead `macro` flag from `any_macro or earnings`. An AAPL earnings print
therefore counted as a macro agreement for an NQ candidate and fed the ranker's
`macro_agree` input.

`events.calendar` now filters released events through `_scope_applies`:

- empty `asset` keeps feature-discovery behavior (all events);
- `scope=all` applies everywhere;
- an exact symbol token applies to that symbol;
- broad market tokens (`equity`, `rates`, `dollar`, `metals`, `macro`, indices,
  crypto, energy, FX, bonds, commodities) apply market-wide;
- an unrelated symbol (`AAPL` for `NQ`) is excluded.

`event_features`, `event_features_asof` and both window helpers now pass the
asset through. The strict-lead audit passes the execution symbol, so a
candidate's macro flag describes the tape whose move it predicts. Regressions
cover foreign earnings excluded, own earnings included, broad CPI included,
and the end-to-end `score_pair` macro overlap.

### S2. Pinned gate accepted malformed timeframes and fractional counts

`assess_trade_metrics` validates these, but `Goal.clears` is callable directly
and only checked `if not tf`:

- `tf_minutes=-20`, `True` or `"20"` was truthy and reached the duration
  envelope; a negative timeframe inverted the bar arithmetic.
- `trades=150.5` or `runner_legs=40.5` passed the numeric threshold comparisons,
  although a trade count cannot be fractional; negative runner counts could
  also pass until a later runner check.

`clears` now requires a finite positive numeric timeframe and nonnegative whole
integer `trades`/`runner_legs`; `shortfall` reports a malformed timeframe instead
of computing it. Regressions cover `None`, zero, negative, bool and string
timeframes, plus fractional/bool/negative counts.

### S3. Replay validators trusted reported slice counts and claim bounds

The XGB validator checked split boundaries and replayed scores, but not the
reported `n_train`/`n_valid`/`n_hold`, and it checked the ledger using the split
bounds without requiring the artifact's `holdout_claim` bounds to match. The
ranker validator replayed every metric but also did not bind its reported
counts to `evaluate(rows)`.

`qualify_xgb` now:

- requires `holdout_claim.hold_start_ts`/`hold_end_ts` to equal the artifact's
  split bounds before asking the ledger;
- recomputes `xgb_slot.slices(labeled)` and requires the reported counts to
  match exactly.

`qualify_rank` requires `n_train`, `n_valid` and `n_hold` to equal
`rank_slot.evaluate(rows)`. Tamper tests raise `BLOCKED_TEMPORAL_INTEGRITY` for
mismatched claim bounds and `BLOCKED_PROVENANCE` for altered counts.

## Verification

Command (ten suites):

```
python -m pytest tests_engine/test_candidate_qualification.py \
  tests_engine/test_operator_qualification.py tests_engine/test_temporal_integrity.py \
  tests_engine/test_slots_2_4.py tests_engine/test_qualification_tape.py \
  tests_engine/test_causal_events.py tests_engine/test_audit.py \
  tests_engine/test_xgb_slot1.py tests_engine/test_deep_learning_challenger.py \
  tests_engine/test_data_integrity.py
```

Result: **189 passed, 8 skipped** (the skips are optional PyTorch deep-learning
cases; XGB ran). `test_events.py` was also run separately and passes with the
scope change.

## Limits and open items

- The event scope filter is token-based. It has no asset-class registry, so any
  event tagged with a broad market token is treated as market-wide; a
  company-specific event mis-tagged `equity` would still apply broadly. That is
  a data-labeling limit, not a reason to reintroduce silent cross-symbol use.
- This slice does not add a cross-study holdout-outcome overlap rule to the
  ledger. Claims still describe decision intervals; `purged_slices` handles
  label availability inside one study.
- Still open from earlier slices: SCI-S4 cross-run multiple-testing control,
  CAN-02 nested candidate selection, and SCI-R2 declared-versus-engine replay
  authenticity.
