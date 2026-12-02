# SCIENCE lane audit — `freebuff/icarus-science-worker-audit-guidelines`

Selected test update: the initial run was 273 passed, 1 failed, 2 skipped; after
the exact-constant `paired_test` fix in a scratch copy, 274 passed, 0 failed,
2 skipped. See `SCIENCE_TESTS.md`.

## Scope

- Repository: `reppiks490/Icarus`
- Lane: `freebuff/icarus-science-worker-audit-guidelines`
- Lane tip: `0b42dcaf` (`docs: file SCIENCE parallel-continuation evidence`)
- Comparison base: `3b5eb8b` (the integration packet's measured lineage head)
- Range: **32 commits, 57 files, +3,540/−140**
  - 30 documentation/evidence files
  - 17 `icarus_engine` files
  - 10 `tests_engine` files
- Method: `git log`, `git diff`, `git show <tip>:<path>`, test-function and assertion inspection. The lane is **not checked out**, so no lane pytest run is claimed here. I did import the lane's `trainers/ledger.py` in isolation for one direct containment probe, noted below.
- Authority in the lane: `execution_authorized=false`; no live broker, provider, workflow, UI, deployment or `main` change appears in the diff.

The lane is a qualification/statistics hardening branch, not a strategy-performance branch. Its claims are about making gates fail closed, binding replay to evidence, and refusing cases that cannot be proved. It makes no new profitability, live-readiness or exchange-parity claim.

## Commit groups

| Group | Commits (chronological) | Intent |
|---|---|---|
| A. Qualification spine | `a4e9303e`, `658fea09`, `2b3ea1d5`, `cce4e24e`, `9cfe508e`, `ee85ecb0`, `4cbed23d`, `4d9f9a18` | Fix pooled label availability, metric coherence, ranker significance dependence, reviewer revocation, receipt identity, and seal the first qualification packet. |
| B. Model/replay | `a96f0546`, `fab10cb7`, `f1e1e31c`, `8ff8cffc`, `e0fb9473`, `b0f98327`, `c862b976`, `74b0bb90`, `9636adac` | Harden direct operator metrics, XGB score shape, split/window/significance provenance, complete gate reports, TP-gap ceiling, and final model/replay evidence. |
| C. Evidence scope | `45b6c26d`, `65c7cddf`, `47e03f0a`, `e4ea1187`, `0775ad6e`, `9827fb0b`, `95f014b8`, `13aa52c0`, `f5fa4d7f` | Bind event scope to the asset, enforce timeframe/count/coherence, recompute slice counts and claim bounds, and finalize the evidence-scope packet. |
| D. Parallel hardening + continuation | `b78cab51`, `d714811c`, `d8bed1e4`, `5ed0f1e0`, `e8d5cba7`, `0b42dcaf` | Add cross-study holdout containment, bind containment metadata into artifacts/validators, require append-order receipt authority and two independent reviewers, then add promotion-event/tape/receipt/server proof. |

All 32 commits are by `Freebuff SCIENCE`; the lane tip is a docs commit after the final code commit `e8d5cba7`. The code documents are self-filed local evidence, not a canonical-bus summary.

## Path inventory

### Engine files (17)

| Path | Δ | Behavior |
|---|---:|---|
| `icarus_engine/audit/lead.py` | +9/−3 | Adds `label_available_ts` to strict-lead pairs: the next execution bar's open, or `None` at the terminal bar. |
| `icarus_engine/audit/run.py` | +1/−1 | Passes the execution symbol into `attach_labels` so scoped events use the right asset. |
| `icarus_engine/candidate_qualification.py` | +29/−9 | Recomputes receipt semantic identity on read; orders receipts by `observed_at`; keeps only each independent reviewer's latest verdict. |
| `icarus_engine/events/calendar.py` | +44/−6 | Resolves event `scope` against `AssetSpec`; exact symbol, category tokens, aliases; unknown assets match only exact tokens. |
| `icarus_engine/qualification/assess.py` | +5/−11 | Imports the shared hold/tune schemas and calls `metric_coherence_problems`; malformed supplied metrics become `insufficient_evidence`. |
| `icarus_engine/qualification/operator_goal.py` | +180/−28 | Direct-call gate now requires complete finite reports, positive numeric timeframe, whole counts, coherent rates/TP structure; fixes zero-win runner scoring and negative-gap balancing. |
| `icarus_engine/qualification/tape.py` | +16 | Rejects an engine replay whose returned asset differs from the requested asset; preserves the original malformed reason when identity is absent. |
| `icarus_engine/qualification_receipts.py` | +134/−8 | Promotion event requires canonical gates, one unique receipt per gate, two distinct independent reviewers and their receipts; SQLite store re-hashes semantic payloads and returns `receipt_errors`. |
| `icarus_engine/research.py` | +21/−3 | Research holdout ledger records `study_start`/`observed_end`; a later search may not train through an earlier consumed outcome window; legacy bounds remain unresolved. |
| `icarus_engine/trainers/dataset.py` | +26/−7 | Passes asset scope into event features; records `label_available_ts`; pooled purging requires decision, label open and proven availability before the next slice. |
| `icarus_engine/trainers/deep_challenger.py` | +6/−2 | Passes symbol scope and explicit `study_start`/unknown `observed_end` to the ledger. |
| `icarus_engine/trainers/ledger.py` | +87/−13 | Adds `study_start`/`observed_end`, `label_horizon`, legacy migration, cross-study containment and non-narrowing replay. |
| `icarus_engine/trainers/metrics.py` | +56/−14 | Adds decision clustering to significance; one decision one variance observation, row-weighted mean preserved; one-row/zero-variance cases return `p=1`. |
| `icarus_engine/trainers/qualify.py` | +42/−3 | Replays split policy, claim bounds, containment metadata and slice counts; rejects tampered alpha/window/counts. |
| `icarus_engine/trainers/rank_slot.py` | +18/−6 | Binds availability into ranker row identity; clusters by decision and uses `WINDOW-1` Newey-West lag. |
| `icarus_engine/trainers/run.py` | +2/−2 | Passes asset into both generic and XGB trainer label construction. |
| `icarus_engine/trainers/xgb_slot.py` | +13/−4 | Schema `/2`; row identity includes availability; rejects wrong-length holdout scores; records containment bounds. |

### Test files (10)

`test_candidate_qualification.py`, `test_causal_events.py`, `test_command_center_routes.py`,
`test_operator_qualification.py`, `test_qualification_receipts.py`, `test_qualification_tape.py`,
`test_research.py`, `test_slots_2_4.py`, `test_temporal_integrity.py`, `test_xgb_slot1.py`.

The diff adds **50 new test functions across those 10 files**. They cover direct-gate malformed metrics, top-decile classification, zero-win runner scoring, XGB score length, split/window/alpha/count tampering, event asset scope, label-availability purging, cross-study holdout containment, legacy/unknown horizons, significance clustering, receipt tampering, two-reviewer promotion, tape asset mismatch, and a full server promotion route.

### Documentation (30)

Five audit reports:

- `docs/audits/2026-12-01-science-qualification-audit.md`
- `docs/audits/2026-12-01-science-model-replay.md`
- `docs/audits/2026-12-01-science-evidence-scope.md`
- `docs/audits/2026-12-02-science-parallel-hardening.md`
- `docs/audits/2026-12-02-science-parallel-continuation.md`

Five local evidence packets, each with `README.md`, `session.json`, `claim.json`, `update.json`, `complete.json`:

- `docs/audits/evidence/2026-12-01-science/`
- `docs/audits/evidence/2026-12-01-science-model/`
- `docs/audits/evidence/2026-12-01-science-scope/`
- `docs/audits/evidence/2026-12-02-science-parallel/`
- `docs/audits/evidence/2026-12-02-science-parallel-continuation/`

No source file outside `icarus_engine`/`tests_engine`/`docs` is changed.

## Method and claim review

### What the code supports

| Claim | Source support | Test definition | Audit verdict |
|---|---|---|---|
| Pooled purging no longer uses decision time as label availability. | `audit/lead.py`, `trainers/dataset.py`; `_resolved_before` fails closed when `label_available_ts` is absent. | `test_pooled_slices_purge...`, `test_pooled_purge_fails_closed...`, strict-lead tests. | **Supported by source and test definitions; not executed here.** |
| Direct `Goal.clears` rejects missing/non-finite/negative/incoherent metrics and malformed timeframes/counts. | `qualification/operator_goal.py`, shared `metric_coherence_problems`. | `test_pinned_gate_*`, `test_direct_pinned_gate_*`, `test_negative_or_over_100_tp_gap...`. | **Supported by source; not executed here.** |
| `top_decile_share` above 100 is a threshold failure, not an impossible percentage. | `operator_goal._PERCENT_FIELDS` excludes it; `Goal.clears` enforces the 65 ceiling; `assess` does the same. | `test_top_decile_share_above_100...`. | **Supported by source and test.** |
| XGB/ranker replay rejects wrong score length, split policy, window, claim bounds, counts and alpha. | `trainers/xgb_slot.py`, `trainers/qualify.py`, `trainers/rank_slot.py`. | `test_evaluate_rejects...`, `test_qualify_rejects_*`, `test_rank_artifact_replays...`. | **Supported by source and test definitions; not executed here.** |
| Significance clusters same-decision rows and uses a dependence-aware lag. | `trainers/metrics.py` sums within clusters, rescales by decisions/rows, preserves row-weighted mean; `rank_slot.evaluate` uses `WINDOW-1`. | `test_pooled_significance_*`, `test_ranker_significance...`, `test_newey_west...`. | **Supported by source and test; the statistical design is explicit.** |
| Reviewer revocation cannot be restored by an older append. | `candidate_qualification` sorts by `observed_at`; latest reviewer verdict only; `qualification_receipts` uses append-order tiebreak. | `test_out_of_order...`, `test_revoked...`, `test_equal_timestamp...`. | **Supported by source and test.** |
| Receipt ids are recomputed against semantic payloads (JSONL and SQLite). | `_read_raw` recomputes `_hash(normalized)`; SQLite `candidate_status` recomputes `_semantic_hash` and sets `receipt_errors`. | `test_receipt_id_must_still_match...`, `test_tampered_sqlite...`. | **Supported by source and test.** |
| Promotion event proves every canonical gate, unique receipt ids and two independent reviewers. | `brain.REQUIRED_CANDIDATE_GATES` has 11 gates; `build_shadow_promotion_event` requires the canonical set and one receipt per gate; store returns `independent_receipts`. | Receipt tests and full server route test; expected evidence count is `11 + 1`. | **Supported by source; server route test is defined, not executed here.** |
| A later study cannot train through an earlier holdout outcome window. | `trainers/ledger.claim_holdout` adds `study_start`/`observed_end`; `research._claim_holdout` has a training-span query; `rank_slot`/`xgb_slot` compute the horizon. | `test_later_study...`, `test_unknown_or_legacy...`, `test_replay_cannot...`, `test_later_search...`. | **Supported by source and test; I also directly probed the lane ledger and got `BLOCKED_HOLDOUT_REUSE` for a later study starting at 0.** |
| Event scope follows the execution asset. | `events/calendar._scope_applies`; callers in `dataset`, `audit`, trainers pass the asset. | `test_asset_scoped_events...`, `test_strict_lead_macro_scope...`. | **Supported by source and test definitions.** |
| Engine replay rejects a different asset. | `qualification/tape.assess_port_windows`. | Two asset/malformed-result tests. | **Supported by source and test; not executed here.** |

### What is prose only or still open

- **No canonical SCIENCE summary exists.** The lane carries five local `complete.json` packets, but `git ls-tree -r 0b42dcaf` contains no `coordination/bus/summaries/...science...` file. The integration packet's statement that SCIENCE never published a summary is consistent with this lane. The test counts and “three auditor passes” are therefore self-reported prose, not a canonical receipt.
- **Test counts are not verified here.** The documents claim 174/185/193/198/262/304 passed with 8–10 skips at different heads. The lane is not checked out, so those runs cannot be reproduced from this worktree. The 50 added test functions and their assertions are visible, but visibility is not execution.
- **SCI-C2 / CAN-02 is open.** Candidate selection/overlap on full supplied history, nested discovery/validation/holdout selection, remains a design gap. The lane correctly says so; it does not claim the gap is fixed.
- **SCI-S4 is open.** No cross-run multiple-testing/alpha-spending producer exists; the `multiple_testing` gate is a reserved receipt, not implemented evidence. The lane correctly says so.
- **SCI-R2 is open.** Declared JSON replay digests remain equality claims; `assess_port_windows` is the only in-process engine path. The tape asset check is a post-replay asset boundary, not exchange-tape parity.
- **PyTorch deep-challenger cases remain skipped** in the lane's own reports (8 skips, no `torch`). The `deep_challenger.py` call-site update is statically visible but its runtime behavior is not exercised.
- **`git diff --check` reports trailing whitespace** in three evidence READMEs (`2026-12-01-science-scope/README.md`, `2026-12-02-science-parallel/README.md`, `2026-12-02-science-parallel-continuation/README.md`, lines 3–4). Documentation quality only; no code effect.
- **One test/doc wording gap:** the hardening report's example says “training began at 0”; `test_later_study_cannot_train...` uses `study_start=200`, not 0. The code probe above shows the 0 case is blocked, so the behavior is supported, but the exact regression is not the one described in the test.

### Authority boundary

No live broker arming, paper/live order, provider call, deployment, workflow or merge is added. The new fields are authority assertions: promotion events set `execution_authorized=False` and `production_decision_authorized=False`; the store returns the same; no broker or execution code is touched. The streak/statistics changes improve refusal behavior; they do not grant execution.

## Test mapping

| Test file | What it pins |
|---|---|
| `test_candidate_qualification.py` | Out-of-order/revoked independent review, semantic receipt-id mismatch, latest-verdict behavior. |
| `test_causal_events.py` | Foreign earnings excluded, own symbol included, category/unknown/alias scope behavior. |
| `test_command_center_routes.py` | Full server path: all 11 gates + two independent reviewers → `qualified_shadow`, authority false, 12 evidence ids. |
| `test_operator_qualification.py` | Direct gate completeness/coherence, top-decile >100, zero-win runner, TP gap, malformed timeframe/counts. |
| `test_qualification_receipts.py` | Canonical gate set, unique receipts, two reviewers, SQLite tamper, promotion-event proof. |
| `test_qualification_tape.py` | Reconciliation of summary/legs and engine asset mismatch/malformed reason. |
| `test_research.py` | Later search cannot train through a consumed holdout. |
| `test_slots_2_4.py` | Ranker clustering/lag, row mean, one-decision p=1, holdout containment, ledger replay. |
| `test_temporal_integrity.py` | Pooled availability purge, fail-closed missing witness, strict-lead availability and macro scope. |
| `test_xgb_slot1.py` | Score length, split/window/alpha/count/claim tampering, row identity binds availability. |

The strongest evidence is the source/test pairing: every headline fix has an assertion aimed at its failure mode. The weakest evidence is execution: none of the lane tests were run here, and no canonical summary binds the claimed runs to the lane tip.

## Risks and limits

1. **Merge risk is qualification semantics, not strategy alpha.** The lane changes how the engine decides that a result is qualified; a mistake can either admit contaminated evidence or reject valid evidence.
2. **The containment rule is deliberately conservative.** Unknown `observed_end` blocks later studies (one-shot behavior), and `deep_challenger` always supplies unknown. That is fail-safe but operationally restrictive; a fresh ledger/slot is required for a genuinely new boundary.
3. **Receipt authority depends on the store/path being used.** The JSONL ledger and SQLite store now both verify semantic ids; the event builder still accepts a status mapping and cannot itself prove database existence. The server route test is the bridge; it is not executed here.
4. **The open statistical items are material to scientific claims.** Multiple-testing control and nested candidate selection remain absent; a qualified result still cannot claim family-wise confidence.
5. **The lane has no canonical summary.** A reviewer should not treat its local `complete.json` as independent confirmation. The integration receipt correctly does not cover SCIENCE.

## Owner decision

**Do not merge the lane as a complete SCIENCE claim.** Port the hardening selectively, with the lane checked out and its focused suites run fresh, and require a canonical SCIENCE summary before accepting its 262/304-test counts. Preserve the open C2/S4/R2 items as explicit handoffs, not green checks. The code changes are mostly fail-closed and test-backed at the definition level; the missing execution evidence and summary are the gating defects.

VERDICT: **PORT-SELECTIVELY — CODE PLAUSIBLE AND TEST-DEFINED, BUT NOT INDEPENDENTLY VERIFIED; DO NOT CLAIM SCIENCE COMPLETE.**
