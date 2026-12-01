# SCIENCE model/replay qualification audit — 2026-12-01

Worker: SCIENCE (continuation), repository `reppiks490/Icarus`, branch
`freebuff/3d307ed6556545d2db7dec70`. Authority: `execution_authorized=false`; no live
change, deployment, provider call, workflow, UI or merge.

## Scope

This pass extends the earlier qualification audit into the model and replay boundary:

- XGB Slot-1 holdout scoring and replay (`trainers/xgb_slot.py`, `trainers/qualify.py`);
- Slot-2 ranker artifact provenance (`trainers/qualify.py`);
- the pinned operator gate and ranking function (`qualification/operator_goal.py`);
- declared-metric classification (`qualification/assess.py`);
- the deep-challenger causal sequence and split boundary, re-read but not modified.

Pulse strategy logic, broker routing, provider credentials, jobs and UI were out of scope.

A new SCIENCE session `science-20261201-model-replay-audit` and CLAIM were filed on the
local canonical-bus branch before these edits; remote publication remains blocked by the
missing GitHub write credential documented in the earlier packet.

## Result

| ID | Axis | Severity | Status | Finding |
|---|---|---|---|---|
| SCI-M1 | Statistical qualification | High | **Fixed** | `top_decile_share` above 100 was classified as an impossible percentage. A concentrated tape can exceed 100% of net when the rest of the book loses; 150% must fail the operator's 65% ceiling, not be called incoherent. |
| SCI-M2 | Statistical qualification | High | **Fixed** | The pinned `Goal.clears` accepted negative `top_decile_share`, `streak_vs_random` and `tp_gap_pp` when called directly, bypassing the assess wrapper. |
| SCI-M3 | Statistical qualification | Medium | **Fixed** | `Goal.score` used `runner_win_rate or 100.0`, so a runner with a 0% win rate scored as a perfect 100; a negative TP gap also increased the balance term. |
| SCI-M4 | Replay integrity | High | **Fixed** | XGB `evaluate` zipped score and label lists; a short score vector silently scored a prefix of the holdout and reported it as the full holdout. |
| SCI-M5 | Replay integrity | Medium | **Fixed** | Ranker replay did not check the artifact window, XGB replay did not check the split policy, and neither replay compared significance provenance (`alpha`, `minimum_lag`, `rows`, `clusters`). |
| SCI-M6 | Statistical qualification | Low | **Fixed** | A declared `tp_gap_pp` above 100 was accepted as a nonnegative distance even though two 0..100 leg rates cannot differ by more than 100 points. |

Verified without changes: causal GRU windows end at the decision row and contain no later
feature row; deep-challenger train/validation labels stop at the embargoed bar before the
holdout; the standardizer and calibration are fit on train/validation only; XGB holdout
scores are produced after the booster is frozen and calibration is `PENDING_FORWARD`.

## Findings and changes

### SCI-M1 — top-decile share above 100 is a threshold failure

`assess_trade_metrics` had been tightened to require every "share" to lie in 0..100. That is
right for win/TP/overnight rates and wrong for `top_decile_share`: the replay computes
`100 * sum(best decile profits) / net`, which exceeds 100 whenever the remaining positions
lose money. The operator ceiling is 65; a 150% reading is a valid, highly concentrated
result that must fail on its merits.

`qualification/assess.py` now treats `top_decile_share` as nonnegative only. Negative is
still incoherent; 150 returns `thresholds_failed` with the top-decile shortfall.
`tests_engine/test_operator_qualification.py` pins both sides.

### SCI-M2 — pinned gate accepted impossible negatives

`Goal.clears` is the operator's copied rule and can be called without the assess wrapper.
Its truthy guards (`if share and share > max`) skipped negative values, and a negative
`tp_gap_pp` compared below the ceiling. It now requires the complete hold report, requires
the tune report when `require_tune_too` is set, and rejects missing/non-numeric or negative
top-decile share and streak-vs-random, plus any supplied negative TP gap even without a
runner; a runner's gap must also stay under the ceiling, for both hold and tune. `shortfall`
reports missing fields instead of defaulting them to favorable zeros.

### SCI-M3 — score rewarded a zero-win runner

`Goal.score` credited `runner_win_rate or 100.0`. With `runner_legs > 0` and a 0% runner
rate, the falsy zero became 100, outranking a genuine 95% runner. The default now applies
only when no runner exists; an existing runner's rate is used as-is. The TP-balance term
uses `abs(gap)`, so an impossible negative gap no longer adds score.

### SCI-M4 — XGB score/label shape

`xgb_slot.evaluate` accepted any score sequence and `logloss` zipped it against the labels.
A truncated or padded replay could therefore report a full-holdout metric on a subset or
silently ignore extra scores. It now raises unless the score count equals the holdout row
count. The trainer and validator already pass exact vectors; the check closes the public
replay API.

### SCI-M5 — replay provenance

`qualify_rank` now requires the artifact's `window` to equal the frozen ranker window.
`qualify_xgb` requires `split.policy` to equal the frozen walk-forward spec. Both validators
compare the significance report's `alpha`, and compare `minimum_lag`, `rows` and `clusters`
when the artifact declares them. A tampered alpha or window no longer replays as valid just
because the p-values happen to match.

### SCI-M6 — TP gap ceiling

`tp_gap_pp` is the absolute difference of two percentages, so 100 is its mathematical
maximum. `assess.py` now rejects a larger declared value as incoherent, and the pinned gate
rejects it even without a runner; the operator's 6 pp ceiling still governs admissible
runner gaps only.

## Verification

```
python -m pytest tests_engine/test_candidate_qualification.py \
  tests_engine/test_operator_qualification.py tests_engine/test_temporal_integrity.py \
  tests_engine/test_slots_2_4.py tests_engine/test_qualification_tape.py \
  tests_engine/test_causal_events.py tests_engine/test_audit.py \
  tests_engine/test_xgb_slot1.py tests_engine/test_deep_learning_challenger.py \
  tests_engine/test_data_integrity.py
```

Result: **185 passed, 8 skipped** (the skips are optional PyTorch deep-learning cases; XGB
ran). The top-decile, direct-negative gate, zero-win runner and XGB score-shape regressions
were observed red before their fixes. The tampered alpha, split-policy and ranker-window
checks were written with their fixes and verified by tampering current artifacts; they were
not rerun in a separate pre-fix checkout. Code head `74b0bb90`, after the audit-1, audit-2 and audit-3
direct-gate hardening.

## Open items

- **Multiple-testing control** across operator-search runs (SCI-S4 from the earlier report).
- **CAN-02** nested candidate selection/validation/holdout protocol.
- **Declared-versus-engine replay authenticity** (SCI-R2): the replay bytes and hashes are
  still equality claims unless produced by `assess_port_windows` in-process.
- Deep-challenger end-to-end training remains skipped without the optional PyTorch extra.

## Boundary

Changed only the listed science-lane modules, their tests and this report. No Pulse,
execution, broker, provider, workflow, UI, `pyproject.toml`, lockfile or `main` change. No
merge or push.
