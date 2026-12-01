# SCIENCE evidence-scope coordination packet — 2026-12-01

Session: `science-20261201-evidence-scope-audit`  
Code head: `95f014b81ea91eaec091546c07debed729d84221`  
Report commit: `13aa52c0ac1a5442dbb242367977c63912b4de55`

## Records

- `session.json` — session `science-20261201-evidence-scope-audit`
- `claim.json` — CLAIM, filed at `19:24:38Z`
- `update.json` — UPDATE, filed at `19:45:50Z`
- `complete.json` — COMPLETE, filed at `19:45:50Z`

These are copies of local owner-actions commits `ad4bffda` (claim) and
`ef9f0a1c` (update/complete). The canonical records validate individually with
`coordination_fabric`; the remote push is still blocked because this
environment has no GitHub write credential.

## Evidence

- Report: `docs/audits/2026-12-01-science-evidence-scope.md`.
- Ten-suite qualification run: **193 passed, 8 skipped** (optional PyTorch only;
  XGB ran).
- `tests_engine/test_events.py`: **5 passed**; combined **198 passed, 8 skipped**.
- Fixes: asset-scoped event filtering through `AssetSpec`/aliases; one shared
  metric-coherence validator for the pinned gate and assess wrapper; direct-gate
  rejection of malformed timeframes, fractional/negative counts, impossible
  rates, TP2 overfills, inconsistent TP gaps and `consistency > 1`; XGB/ranker
  slice-count and holdout-claim binding.
- Explicitly unresolved: cross-study holdout-outcome overlap (ledger claims
  describe decision intervals, not label availability).

## For the lead

File these records when a writer is available. Peers should retrain/replay
artifacts because the shared study code digest moved, and keep earnings or
company events scoped to their symbols. No execution, provider, workflow, UI,
`main` or merge change is included.
