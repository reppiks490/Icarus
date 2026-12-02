# Federation repository matrix — 2026-12-02 (Talos)

Scope: every repository reachable from `reppiks490/Icarus` (canonical) — the six mesh nodes declared in
`ICARUS_MESH.json` plus every other org repo the coordination record references. Each row carries visibility,
default branch, pushability from this sandbox, the real CI conclusion at the default-branch tip, the failure classes
found in that repository (cached-verdict / data sentinel, degraded-or-failing feed rows, cross-platform test breakage),
and the artifact/health evidence. All repos below are **public** (org API listing, 41 repos, none private).

Write credentials in this sandbox cover exactly one repository: `reppiks490/Icarus` (`cloud_git`). Every other repo is
read-only here; `git push --dry-run` fails with `could not read Username for 'https://github.com'` and no
`gh`/credential helper/token exists (re-checked once this turn, unchanged). Fixes for non-pushable repos therefore
land as committed patch + thin git bundle + receipt, with the restore executed from the published bytes.

## 1. Linked repositories (mesh nodes)

| repo | vis | default | pushable | default-branch CI tip | jobs (id / steps / conclusion) | failure classes | fix or health proof |
|---|---|---|---|---|---|---|---|
| Icarus | public | main | **yes** (`cloud_git`) | run `46929819112` on code tip `34c3c6a5` `completed/success`; branch head `ab4e8245` | `engine` 143634969716/14/success, `mobile` 143634969975/11/success, `engine-windows-python310-restart-setup` 143634969595/7/success, `engine-windows` 143634969969/13/success | cross-platform test breakage existed (Expo SDK drift) — now fixed; no health-classifier code (grep) | fix commit `3d55aded` on the coordination branch; run `46929819112` green |
| Icarus-engine | public | main | no | main tip `61069019` (“automation: v3 watchdog reconciliation”, `[skip ci]`, 17:43Z); last `tests` push run on main `40214054832` `completed/success` (`a063562056`); today's sentinel chain `46923502641` success (`report` 143611754525/8/success) | — | cached-verdict / feed-row FAILING collapse existed in `tools/data_sentinel.py:cl_feeds` — fixed | fix branch `26d38245` (parent `61069019`), patch sha256 `ca940817…`, bundle sha256 `74f6a788…`; restore from published bytes executed (26 tests pass, `{OK: 20, DEGRADED: 34}`, 0 feed FAILING); earlier `e3ff4b79` bundle still restores from its public prerequisite `a129dd87` |
| icarus-csv-evidence-lab | public | main | no | run `46897061321` `completed/success`, tip `0c88812e` (`persist` 143516220611/11/success) | — | none: watchdog statuses are truthful (`VALID/MALFORMED/ABSENT`, no `FAILING` collapse); 17 local tests | healthy — restored clone `Ran 17 tests … OK` |
| divine-providence | public | main | no | run `46793530473` `completed/success`, tip `c7d57c3c9` (`contract-tests` 143161770655/8, `research` 143162215262/18, `publish` 143162863311/10, all success) | — | **defect**: PR #61 loopback credential guard unmerged (default branch sends bearer to any host/proxy) | durable artifact `d8b49aee` + patch/bundle + receipt, restore executed, `12 passed` |
| icarus-causal-router | public | main | no | run `46818857910` `completed/success`, tip `3239192f2` (`Daily deterministic drift check` 143247225789/9/success, `Scheduled assurance gate + evidence` 143247314382/5/success, 4 skipped) | — | none: no feed classifier (grep: only `min_feedback` budget code) | healthy — `Ran 50 tests … OK` |
| icarus-owner-actions | public | main | no | run `46899578093` `completed/success`, tip `8927ab24` (`compile-and-maintain` 143525146853/8/success) | — | none in code (no classifier/data_health); the Nov 27–Dec 1 `coordination-maintenance` failure streak (`aacf4b4f4a`) was data, ended by peer repair `f445e91` | healthy — `validate` 432 events/60 sessions/27 summaries valid; `compile` 33 active/0 collisions |

## 2. Referenced org repositories (linked from the record, not mesh nodes)

| repo | vis | default | pushable | default-branch CI tip | jobs | failure classes |
|---|---|---|---|---|---|---|
| aion-parallax-research | public | main | no | run `46810468195` `AION / PARALLAX assurance` `completed/success`, `60954aa2` | `Daily deterministic drift check` 143219090454/10/success, `Scheduled assurance gate + evidence` 143219219048/5/success (5 skipped) | none (no `FAILING`/`data_health`/`feeds_manifest` code) |
| daedalus-research-os | public | main | no | run `46813431432` `DAEDALUS research assurance` `completed/success`, `b40ac86c` | `Daily deterministic drift check` 143229073654/8/success, `Scheduled assurance gate + evidence` 143229535746/5/success (4 skipped) | none |
| more-instructions-for-sol-and-astra-effort-swapping | public | main | no | run `41376602736` `AEONFALL Verse Static Validation` `completed/success`, `9725ba41` | `validate` 125058099125/9/success | none |
| multi-level-csv | public | main | no | **no runs on main** (workflow `nq-history-scan` exists) | — | none (no classifier code; 296 MB clone) |
| csv-data-multi-chart-type | public | main | no | **no runs on main** (workflow `nq-history-scan` exists) | — | none |
| ideas-reality | public | main | no | **no workflows at all** (`total_count: 0`, workflow API) | — | not applicable — no CI exists |

These are referenced satellites (research/orbital and CSV-family repos named in the coordination record); they are not
mesh nodes, so they are not part of the federation failure surface. Their state is recorded rather than assumed: three have
a green default-branch run, two have a workflow that never ran on `main`, and one has no workflows.

## 3. Failure-class sweep (what exists where)

- **Data sentinel / cached verdict** — `tools/data_sentinel.py:cl_feeds` in `Icarus-engine` only. It classified 34
  Databento feed rows as `FAILING` although all 34 reported `cached` (`cl_feed_entity_feed_failure`); fixed to
  `DEGRADED`. Recount on the restored Engine fix tree: `{OK: 20, DEGRADED: 34}`, feed `FAILING: []`.
- **Degraded-or-failing feed rows** — same root cause and same fix; no other linked repo has feed-row classifier
  code (grep over Icarus, CSV lab, causal-router, owner-actions, aion, daedalus, csv-data, multi-level, ideas-reality,
  more-instructions). The Engine `data_health.json` still lists the two genuine workflow failures
  (`workflow:cl-depth-sweep.yml` run `46904949788`, `workflow:databento-depth-research-context.yml` run `46888343871`)
  — those are real, not classifier artefacts.
- **Cross-platform test breakage** — `Icarus/mobile` Expo SDK pins were stale (`expo@54.0.35`, `expo-notifications@0.32.14`
  never published for SDK 54). Fixed in commit `3d55aded` (`expo@~57.0.34`, `expo-constants@~57.0.25`,
  `expo-notifications@~57.0.26`) with `npm ci`, `expo install --check`, `tsc --noEmit`, iOS and Android exports all
  exit 0; run `46929819112` `mobile` green. Engine Windows and divine-providence Windows jobs are green after the
  merged PR #60 / the artifact below.

## 4. Superseded Engine artifact note

The Engine fix was first created on `a129dd87` (`e3ff4b79`, bundle `9c90e254…`). When `main` moved to
`61069019`, the fix was re-created on the new tip (`26d38245`, bundle `74f6a788…`); both bundles restore, and the
receipt records both shas.

## 5. Owner-facing open item

Only `contents:write` on `reppiks490/Icarus-engine`. Exact commands are in
`coordination/engine-fix/ENGINE_FIX_RECEIPT_20261202.md`; the divine-providence artifact needs no workspace
credential (owner runs its push/PR directly). No other item is open, and no exception is needed: every non-pushable
repo is covered by a patch + bundle + receipt with the restore re-executed from the published bytes.
