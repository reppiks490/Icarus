# SCIENCE parallel hardening — 2026-12-02

Scope: cross-study holdout containment, trainer/validator containment
metadata, research-ledger reuse, and append-order authority for candidate
receipts. No execution, provider, workflow, UI, `main`, deployment or merge
change. Code head `b78cab51234510e29167b162ffe565917473cd95`.

The turn requested exhaustive parallel work. Four disjoint lanes were claimed:
trainer holdout bounds, tape/replay, candidate/receipts, and research ledger.
The account's global subagent cap refused every worker spawn, so the trainer
and research lane and the concrete receipt defect were completed directly; the
tape lane was audited but produced no demonstrated defect and was left
unchanged.

## Findings and fixes

### S1. A later study could train through an earlier study's holdout outcomes

The trainer ledger claimed only `[hold_start, hold_end]` decision timestamps.
`purged_slices` protects label availability inside one study, but a new study
whose training range spanned an earlier study's holdout was not refused. The
demonstrated case was an earlier claim `100..200` and a disjoint later claim
`300..400` whose training began at `0`: the later claim returned `NEW` even
though its rows included the first study's scored outcomes.

`trainers/ledger.py` now records and enforces two additional bounds:

- `study_start`: the earliest decision row used by the claiming study;
- `observed_end`: the last time a holdout label is provably available.

Both arguments are mandatory keyword arguments at `claim_holdout`. A new study
is refused when either its own holdout decision interval overlaps a prior
holdout, or its `[study_start, hold_start]` training span reaches a prior
holdout's outcome window. An unknown outcome horizon is not converted to the
last decision timestamp: `label_horizon(rows)` returns `None` if any holdout row
lacks a finite `label_available_ts`, and a NULL `observed_end` blocks a later
different study. Legacy rows migrate with NULL bounds, so they also fail closed
instead of asserting an unrecorded horizon.

A same-study exact REPLAY is still allowed, but it can only widen the stored
containment evidence: a replay cannot replace `observed_end=260` with a
narrower value or discard an unknown horizon. This closes the path where a
narrow replay claim would later authorize a contaminated study.

`research._claim_holdout` now stores `study_start`, leaves `observed_end` NULL,
and applies the same training-span rule. `deep_challenger` now supplies the
first source timestamp and an explicit unknown horizon. `rank_slot` and
`xgb_slot` compute the horizon from their actual holdout rows via the shared
`ledger.label_horizon`, rather than duplicating a fallback.

Regressions cover the demonstrated later-study case, a legacy row with no
horizon, a replay that widens the horizon, a missing terminal witness, and a
later research search over an unknown-horizon holdout.

### S2. Containment metadata was accepted without being bound to the evidence

The first fix wrote `study_start_ts` and `observed_end_ts` into trainer
artifacts, but the validators still accepted a forged value. Changing only the
rank artifact's `observed_end_ts` to the narrower decision end still returned
`VALID_RANKER`; the same forgery returned `VALID_RAW_CHALLENGER` for XGB. An XGB
artifact with the `observed_end_ts` key deleted also validated because an
absent key was confused with an explicit unknown (`None`).

`qualify_rank` and `qualify_xgb` now:

- require both containment keys to be present;
- recompute `study_start_ts` from the supplied rows;
- recompute `observed_end_ts` with `label_horizon(hold)`;
- reject any mismatch or missing key as `BLOCKED_TEMPORAL_INTEGRITY`.

`xgb_slot.rows_sha256` now includes `label_available_ts`, binding the horizon
witness into the row identity just as the ranker already did. The XGB artifact
schema is versioned `icarus.trainer.xgb_slot1/2`; older `/1` artifacts fail the
schema check rather than silently changing meaning. Regressions cover forged
and missing containment fields for both slots and an altered XGB availability
witness.

### S3. Same-timestamp receipts could let a stale pass win

`QualificationReceiptStore.candidate_status` ordered receipts by
`observed_at, receipt_id`. The receipt id is a semantic hash, so when two
receipts shared an observation timestamp a later failure could sort before an
earlier pass, reopening the gate. Authority now follows `observed_at, rowid`:
append order is the tiebreaker, not hash order. A regression proves a later
failure wins when the pass hash sorts later.

The SQLite server store also accepted one `independent_verification` receipt,
while the JSONL qualification ledger requires two independent reviewers. The
server now counts distinct verifier ids whose latest receipt passes and refuses
shadow readiness below two. This is the store used by `server.py`, so the
weaker server path is closed. Regressions cover one reviewer remaining blocked
and two distinct reviewers qualifying.

## Verification

Command:

```
/tmp/venv/bin/python -m pytest \
  tests_engine/test_candidate_qualification.py \
  tests_engine/test_operator_qualification.py \
  tests_engine/test_temporal_integrity.py \
  tests_engine/test_slots_2_4.py tests_engine/test_qualification_tape.py \
  tests_engine/test_causal_events.py tests_engine/test_audit.py \
  tests_engine/test_xgb_slot1.py tests_engine/test_deep_learning_challenger.py \
  tests_engine/test_data_integrity.py tests_engine/test_research.py \
  tests_engine/test_qualification_receipts.py tests_engine/test_events.py
```

Result: **262 passed, 8 skipped**. The 8 skips are the optional PyTorch deep
challenger cases because `torch` is not installed; XGB ran from the project
ML extra. The same command without `test_events.py` (256 passed, 8 skipped) and
the separate event/operator command (35 passed) were also observed during the
audit cycle. Three independent auditor passes were run; the fixes above respond
to their concrete findings.

## Limits and open items

- An unknown horizon is intentionally one-shot: a later different study on the
  same ledger is refused because there is no point after which the terminal
  labels are provably resolved. No evidence-backed horizon-extension path is
  added here. Use a fresh ledger/slot for a genuinely new data boundary, or add
  a separate witnessed resolution mechanism before reusing the slot.
- Legacy ledger rows have NULL bounds and therefore block later different
  studies. Exact same-study replay remains available. There is no automatic
  reconstruction of old study starts or outcome horizons.
- The tape/replay lane was audited without a demonstrated defect; no tape code
  change was made. The JSONL candidate ledger was not materially changed; the
  server's SQLite receipt store was.
- The deep challenger call site is statically updated and imports cleanly, but
  its runtime tests remain skipped without PyTorch.
- `test_qualification_tape.py` still passes unchanged; replay authenticity
  remains a declared-versus-engine boundary, not an exchange-tape proof.
- Still open from earlier slices: SCI-S4 cross-run multiple-testing control,
  CAN-02 nested candidate selection, and SCI-R2 declared replay authenticity.
