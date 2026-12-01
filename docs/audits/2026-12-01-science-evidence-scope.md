# SCIENCE evidence-scope and replay-identity audit — 2026-12-01

Scope: causal event features, the pinned operator gate's direct-call surface,
and XGB/ranker replay identity. No execution, provider, workflow, UI, `main`
or merge change. Code head `95f014b81ea91eaec091546c07debed729d84221`.

## Findings and fixes

### S1. Asset-scoped events were applied to every symbol

`history/events/macro.example.csv` documents an `AAPL earnings` row with
`scope=AAPL`, and `load_event_csv` preserves `scope`. The feature functions
accepted an `asset` argument but never read it, and `audit.lead.pairs` sets the
strict-lead `macro` flag from `any_macro or earnings`. An AAPL earnings print
therefore counted as a macro agreement for an NQ candidate and fed the ranker's
`macro_agree` input.

`events.calendar` now resolves scope through the asset registry:

- empty `asset` keeps feature-discovery behavior (all events);
- `scope=all` and `scope=macro` apply everywhere;
- an exact symbol token applies to that symbol;
- a category token applies only when the resolved `AssetSpec.kind` or
  `asset_class` belongs to that category (`equity` → `equity_index`, `metals`
  → `metal`, `rates` → `rates`, `fx`/`dollar` → `fx`, `crypto` →
  `crypto_spot`/`crypto_futures`, `commodities` → metal/energy);
- an unknown asset matches only an exact symbol token, never a category;
- an unrelated symbol (`AAPL` for `NQ`) is excluded;
- symbol aliases resolve first, so `scope=NQ` matches `NQ1!`.

A present optional metric is evidence too: `tp1_rate`, `tp2_rate`,
`runner_win_rate` or any other coherence field supplied as `NaN`/`inf` is
invalid even when no runner exists, rather than being skipped.

`event_features`, `event_features_asof` and both window helpers pass the asset
through. `attach_label_range`/`attach_labels` accept `asset`; the audit,
logit/XGB file trainers and deep challenger pass their known symbol. The
strict-lead audit passes the execution symbol, so a candidate's macro flag
describes the tape whose move it predicts. Regressions cover foreign earnings
excluded, own earnings included, NQ/GC/ETH/6E/ZN/BTCF class matching, an
unknown asset, and the end-to-end `score_pair` macro overlap.

### S2. Pinned gate accepted malformed timeframes, counts and metric shapes

`assess_trade_metrics` validates inputs, but `Goal.clears` is callable directly
and only checked `if not tf`. Direct calls accepted:

- `tf_minutes=-20`, `True` or `"20"` (truthy, then `float(...)`); a negative
  timeframe inverted the bar arithmetic;
- `trades=150.5` or `runner_legs=40.5`, although a trade count cannot be
  fractional; negative runner counts could also reach later checks;
- `win_rate=150`, `positive_block_rate=175`, `tp1_rate=tp2_rate=150`;
- `runner_legs=250` with only 200 trades;
- `tp2_rate=95` with 40 runner legs (only 20% of positions);
- `tp2_rate=95` with no runner leg;
- `consistency=2.0`, although the tape definition is clamped to `[0, 1]`.

Coherence now lives in one exported `operator_goal.metric_coherence_problems`
used by both `Goal.clears` and `assess_trade_metrics`. It enforces percentage
bounds, nonnegative fields, whole nonnegative counts, `runner_legs <= trades`,
TP2's runner share, `tp_gap` consistency with its two leg rates, and
`consistency <= 1`. `Goal.shortfall` reports these problems. The required-field
schemas (`HOLD_FIELDS`, `TUNE_FIELDS`, runner sets) are exported from the same
module and consumed by `assess`, so adding a field happens once. Regressions
cover each direct-gate case plus the wrapper, malformed timeframes, and
fractional/bool/negative counts. The negative/bool timeframe cases were already
rejected by the fixture's duration envelope before this change; the string
timeframe, fractional counts, coherence and consistency cases were red.

### S3. Replay validators trusted reported slice counts and claim bounds

The XGB validator checked split boundaries and replayed scores, but not the
reported `n_train`/`n_valid`/`n_hold`, and it checked the ledger using the split
bounds without requiring the artifact's `holdout_claim` bounds to match. The
ranker validator replayed every metric but did not bind its reported counts to
`evaluate(rows)`.

`qualify_xgb` now requires `holdout_claim.hold_start_ts`/`hold_end_ts` to equal
the artifact's split, recomputes the split once, and requires the reported
counts to match exactly. `qualify_rank` requires `n_train`, `n_valid` and
`n_hold` to equal `rank_slot.evaluate(rows)`. Tamper tests raise
`BLOCKED_TEMPORAL_INTEGRITY` for mismatched claim bounds and
`BLOCKED_PROVENANCE` for altered counts.

## Verification

Ten-suite command:

```
python -m pytest tests_engine/test_candidate_qualification.py \
  tests_engine/test_operator_qualification.py tests_engine/test_temporal_integrity.py \
  tests_engine/test_slots_2_4.py tests_engine/test_qualification_tape.py \
  tests_engine/test_causal_events.py tests_engine/test_audit.py \
  tests_engine/test_xgb_slot1.py tests_engine/test_deep_learning_challenger.py \
  tests_engine/test_data_integrity.py
```

Result: **193 passed, 8 skipped** (the skips are optional PyTorch deep-learning
cases; XGB ran). `tests_engine/test_events.py` was also run separately:
**5 passed**. Combined: **198 passed, 8 skipped**.

## Limits and open items

- The event scope map is token-based. Registered assets are classified through
  `AssetSpec`; an unregistered symbol can match only its exact `scope` token,
  not a category. A company-specific event mis-tagged with a broad category
  remains a data-labeling problem.
- External callers that invoke `event_features_asof` without an asset still get
  every released event. That remains a feature-discovery default; every
  in-repo labelled/ranker caller now passes a symbol. An unregistered alias that
  is not in `ALIASES` can match only its exact scope token.
- This slice does not add a cross-study holdout-outcome overlap rule to the
  ledger. Claims still describe decision intervals; `purged_slices` handles
  label availability inside one study. The audit demonstrated a later study can
  still train on rows whose labels were part of an earlier study's holdout; this
  remains the largest open qualification gap.
- Still open from earlier slices: SCI-S4 cross-run multiple-testing control,
  CAN-02 nested candidate selection, and SCI-R2 declared-versus-engine replay
  authenticity.
