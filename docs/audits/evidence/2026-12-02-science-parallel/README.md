# SCIENCE parallel-hardening coordination packet — 2026-12-02

Session: `science-20261202-parallel-hardening`  
Code head: `b78cab51234510e29167b162ffe565917473cd95`  
Local bus commits: `a3a2cc48` (claim), `40071178` (scope update),
`97948c47` (completion), `bc3fa725` (completion evidence wording)

## Records

- `session.json` — session `science-20261202-parallel-hardening`
- `claim.json` — CLAIM with the 19 original targets
- `update.json` — UPDATE adding the deep-challenger caller after audit 1
- `complete.json` — COMPLETE with final code head and evidence

These are copies of local `icarus-owner-actions` commits. Each record validates
individually with `coordination_fabric`; the remote push remains blocked because
this environment has no GitHub write credential.

## Evidence

- Report: `docs/audits/2026-12-02-science-parallel-hardening.md`.
- Thirteen-suite trainer/qualification/research/event run: **262 passed,
  8 skipped** (optional PyTorch only; XGB ran).
- Same run without `test_events.py`: **256 passed, 8 skipped**.
- Separate events/operator qualification run: **35 passed**.
- New regressions: cross-study training-span refusal; unknown and legacy
  horizon refusal; widened REPLAY; missing/forged containment metadata for both
  slots; XGB availability identity; same-timestamp receipt append order; and
  two-independent-reviewer server readiness.

## For the lead

File these records when a writer is available. Retrain/replay XGB artifacts:
`rows_sha256` now binds `label_available_ts` and the artifact schema is
`icarus.trainer.xgb_slot1/2`; `/1` artifacts no longer validate. A terminal or
legacy unknown horizon intentionally blocks a later different study on the same
ledger. No execution, provider, workflow, UI, `main`, deployment or merge
change is included.
