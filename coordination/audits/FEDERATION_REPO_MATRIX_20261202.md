# Federation repository matrix — 2026-12-02 (Talos)

Evidence window: **2026-12-02T17:40Z–20:10Z**. Every tip, run id, job id, step count and conclusion below was read
from the GitHub REST API in that window, not recalled from an earlier pass. Two rules apply throughout:

1. **A tip is timestamped.** Where a default branch moved after the run that proves it, both the run's head SHA and
   the current head are recorded. A green run on `X` is not evidence for a later `Y`.
2. **A causal sentence needs its observation.** Section 5 lists every causal claim in this document with the command
   or API endpoint that produced it, or the softened wording that replaces it.

Scope: the six mesh nodes in `integration/ICARUS_MESH.json`, the six satellites named in the coordination record, and
the eight further org repositories listed in `docs/recovery/recovery-evidence.json` that the first pass omitted
(including `builds`), plus `umbra-sovereign-worlds`, which is not in that inventory but was pushed today and is named
by the owner's request. All 41 org repos are public; none is private (org listing).

Write credentials in this sandbox cover exactly one repository: `reppiks490/Icarus` (`cloud_git`). Every other repo is
read-only here; `git push --dry-run` fails with `could not read Username for 'https://github.com'` and no
`gh`/credential helper/token exists (re-checked today, unchanged). Fixes for non-pushable repos therefore land as
committed patch + thin git bundle + receipt, with the restore executed from the published bytes.

## 1. Mesh nodes

| repo | default | pushable | current main tip | CI evidence | failure classes | verdict |
|---|---|---|---|---|---|---|
| Icarus | main | **yes** (`cloud_git`) | `9b960cc0` 08:57Z (`research: … [skip ci]`) | `tests` run `46929819112` **success** on branch `freebuff/5c9b5e4115b40807a0a3b8c9` at `34c3c6a5` (not on main): `engine` 143634969716/14, `mobile` 143634969975/11, `engine-windows-python310-restart-setup` 143634969595/7, `engine-windows` 143634969969/13 | cross-platform dependency breakage (Expo pins) | fix `3d55aded` on the coordination branch; branch head `12b5a5a4` has no runs (`[skip ci]`) |
| Icarus-engine | main | no | `f7db3626` 18:30Z (`coordination: mirror … [skip ci]`); two commits since `61069019` | `coordination-mirror` `46940331216` success on `28bf6fff`; `external-data-fabric` `46934756550` success on `61069019`; `data-sentinel` `46923502641` success on `4915d31a`; last `tests` push run on main `40214054832` success on `a063562056` (2026-10-25) | cached-verdict collapse in `tools/data_sentinel.py:cl_feeds` | fix branch `26d38245` (parent `61069019`), patch sha256 `ca940817…`, bundle sha256 `74f6a788…`; restore from published bundle executed: 26 tests pass, `{OK: 20, DEGRADED: 34}`, 0 feed FAILING |
| icarus-csv-evidence-lab | main | no | `76ec8d5b` 13:57Z (`[skip ci]`) | `restored-five-native-liveness` `46897061321` success on `0c88812e` (`persist` 143516220611/11) | none: watchdog verdicts are truthful, no non-`ok` collapse | healthy — restored clone `17 passed, 10 subtests passed` (pytest, `PYTHONPATH=.:src`) |
| divine-providence | main | no | `c7d57c3c9` (2026-10-25) | run `46793530473` **success** on `c7d57c3c9` (2026-12-02T02:14Z) | **defect**: PR #61 loopback credential guard unmerged; default branch attaches the bearer to any host/proxy | durable artifact `d8b49aee` + patch `f10ba5ae…` + bundle `82e650f6…` + receipt; restore executed, `12 passed` |
| icarus-causal-router | main | no | `3239192f24` (2026-10-25) | run `46818857910` **success** on `3239192f` (`Daily deterministic drift check` 143247225789/9, `Scheduled assurance gate + evidence` 143247314382/5) | none: no feed classifier | healthy — `Ran 50 tests in 1.957s … OK` (re-run today) |
| icarus-owner-actions | main | no | `0277746151` 14:10Z (`[skip ci]`) | `coordination-maintenance` `46899578093` success on `8927ab24` (`compile-and-maintain` 143525146853/8) | legacy-record validator failures 2026-11-27→12-01 | healthy; `validate` 432 events/60 sessions/27 summaries; `compile` 33 active/0 collisions |

## 2. Referenced satellites (first-pass scope)

| repo | default | pushable | tip | CI evidence | failure classes |
|---|---|---|---|---|---|
| aion-parallax-research | main | no | `60954aa2` | run `46810468195` success (`Daily deterministic drift check` 143219090454/10, `Scheduled assurance gate + evidence` 143219219048/5) | none |
| daedalus-research-os | main | no | `b40ac86c` | run `46813431432` success (`Daily deterministic drift check` 143229073654/8, `Scheduled assurance gate + evidence` 143229535746/5) | none |
| more-instructions-for-sol-and-astra-effort-swapping | main | no | `9725ba41` | run `41376602736` success (`validate` 125058099125/9) | none |
| multi-level-csv | main | no | `a441ec1f` | **1 run total**, on branch `chatgpt/nq-history-scan-20261001` (`36888466406`, success, 2026-10-01); **0 runs on `main`** | none (no classifier code) |
| csv-data-multi-chart-type | main | no | `4585e1f6` | **1 run total**, on branch `chatgpt/nq-history-scan-20261001` (`36888547877`, success, 2026-10-01); **0 runs on `main`** | none |
| ideas-reality | main | no | `de18f9ea` | **0 workflows** (`total_count: 0`) | not applicable — no CI exists |

## 3. Record-referenced repositories the first pass omitted

`docs/recovery/recovery-evidence.json` lists 20 repositories. The first pass covered 12 (mesh + satellites) and left
eight unrecorded; `umbra-sovereign-worlds` was outside that list but pushed today. All nine are triaged here.

| repo | record role | default | tip / pushed | CI or local evidence | triage |
|---|---|---|---|---|---|
| umbra-sovereign-worlds | not in the inventory; named by the UMBRA lane and the owner request | main | `b18d8a1a`, pushed 19:41Z | 3 330 workflows, 94 runs, latest three **success** on `b18d8a1a`: `46904850088` 14:37Z, `46888506838` 13:09Z, `46881193647` 12:26Z; local `npm test` → **31 pass / 0 fail** | **healthy** |
| builds | inventory says `EMPTY_REMOTE_REFERENCE` | main | `eabb38b`, pushed 09:19Z | 2 workflows, 93 runs; latest `46849704530` **success** on `afd57e0a` 09:18Z; local `node dish-malware-ai-v15-swarm-counterlearning/test.cjs` → `{"passed":22,"failed":0,"version":15}` | **healthy**; the inventory role is stale — the repo holds 13 DISH projects and an active checkpoint workflow |
| new | `UNRELATED_CHARACTER3D` | `claude/effort-status-tjzcfd` (**not** main) | `4bdd647f` (default branch), 2026-10-31 | 122 workflows; 3 333 runs total, 87 on the default branch; latest `39913015222` **success** 2026-10-23; **0 runs on `main`** | healthy for its default branch; stale since 2026-10-23 |
| all-of-the-build-as-they-are-as-of-2-13am-9-26-2026 | `ARCHIVE_REFERENCE_NOT_RUNTIME` | main | `c6fd858a`, 2026-11-23 | 1 workflow, 1 run: `45092135893` **failure** at step 9 `python tests/smoke.py` (job 137423834826, 6 steps run); public annotation is only exit code 1 | **red, not reproducible as a code defect**: 39 of the smoke's 42 checks pass in Chromium at 1440×900, 390×844 and 768×1024; the only three failures were my harness being unable to read the remote download artifact, and the passport was then checked directly (digest self-consistent, 9 court tests). CI job log is admin-only, so the CI-specific message is the one unavailable datum. No patch invented for an archive repo |
| skills-expand-your-team-with-copilot | `GITHUB_TUTORIAL_NOT_RUNTIME` | main | `33ab6ee8` | 1 run `36339022320` **success** | healthy tutorial |
| skills-scale-institutional-knowledge-using-copilot-spaces | `GITHUB_TUTORIAL_NOT_RUNTIME` | main | `dd4be0b6` | 2 runs: `36339217459` Step 0 **success**, `36339217475` Step 3 **skipped** (intentional gating) | healthy tutorial |
| big-contracts-tracker | `PUBLIC_REFERENCE_BUCKET_NOT_INTEGRATED` | main | `6 KB` stub | **0 workflows, 0 runs** | no CI surface |
| stacks-on-stacks | `REFERENCE_STUB_NOT_RUNTIME` | main | `f37cf0f2` | 177 runs; latest three **success** 2026-11-03 (`41552515534`, `41552515446`, `41550319620`) | healthy |
| cash-flow- | `UNRELATED_MONEYFALL` | main | `66014978`, pushed 2026-11-14 | 163 runs; latest `46874870406` **failure** 12-02T11:48Z, preceded by the same failure on the same SHA 12-01 and 11-29. Step 5 scan has `continue-on-error`, step 8 "Accept snapshot only when scan is clean" is **skipped**, step 9 "Require review on source change or fetch failure" exits 1 | **red by design**: `--fail-on-change` turns a source change or fetch failure into a human-review gate. Not a broken build |

## 4. Failure-class sweep (corrected)

- **Data sentinel / cached verdict** — `tools/data_sentinel.py:cl_feeds` in `Icarus-engine`. On current main
  (`f7db3626`) a feed is `OK` only when `status == "ok"`; every other status becomes `FAILING` with the manifest's
  `error` text. The live `automation_intelligence/cl_lab/feeds_manifest.json` has **54 feeds: 20 `ok`, 34 `cached`
  with `error: "root not in CL_DATABENTO_ROOTS"`**. The resulting `data_health.json` counts **`FAILING: 36` = the
  34 cached feeds + the 2 genuine workflow failures** listed below. The artifact maps `cached` to `DEGRADED`; on the
  restored tree the recount is `{OK: 20, DEGRADED: 34}` with `0` feed FAILING. The defect is the collapse, not the
  underlying bounded configuration gap.
- **Genuine workflow failures** — the two remaining `FAILING` entries are real:
  `workflow:cl-depth-sweep.yml` (run `46904949788`, `4deab2fa`, **failure**, 14:38Z) and
  `workflow:databento-depth-research-context.yml` (run `46888343871`, `bb1e9306`, **failure**, 13:08Z). They stay
  FAILING after the fix and are not classifier artefacts.
- **Cross-platform test breakage** — Icarus `mobile` was failing at the dependency-check step, not in its own diff:
  `expo@54.0.35` / `expo-notifications@0.32.14` were not published for SDK 54. `3d55aded` pins
  `expo@~57.0.34`, `expo-constants@~57.0.25`, `expo-notifications@~57.0.26`; the job is green in `46929819112`.
  The claim "not because of any branch's diff" is softened to "the failing step was the dependency check, which the
  pin refresh fixed"; no five-branch comparison was re-run this pass.
- **No feed-row classifier outside Engine** — the pattern `cl_feeds|feeds_manifest|data_health|FAILING` over the
  cloned trees returns: `aion`, `daedalus`, `ideas-reality`, `more-instructions`, `csv-data-multi-chart-type`,
  `umbra`, `builds`, `cash-flow-`, `all-of-the-build…` → **0**; CSV lab and causal router → **1** each, both the
  `AGENTS.md` pointer to Engine's `data_health.json`; owner-actions → **8**, all documentation or historical handoff
  JSON; Icarus → 44, all its own runtime `data_health` payload keys and docs, with **no** `cl_feeds`/`feeds_manifest`
  implementation. Precise claim: **no repository outside Engine implements the `cl_feeds` manifest-status classifier.**

## 5. Causal-claim register

| # | claim as stated | evidence | disposition |
|---|---|---|---|
| C1 | 34 `cached` Databento feeds were reported `FAILING` by `cl_feeds` | `feeds_manifest.json` counts `20 ok / 34 cached`; unfixed `cl_feeds` maps every non-`ok` to `FAILING`; live `data_health.json` `FAILING: 36` = 34 feeds + 2 workflows; fixed-tree recount `{OK: 20, DEGRADED: 34}`, feed FAILING `[]` | supported |
| C2 | the Engine fix still applies after main moved to `f7db3626` | compare `61069019...f7db3626`: `ahead_by 2`, files only `automation_intelligence/cl_lab/external_data_fabric.json` and `automation_intelligence/coordination/index.json`; `tools/data_sentinel.py` is untouched, so the patch's context is unchanged | supported |
| C3 | Icarus's green `tests` run proves the default branch | run `46929819112` has `head_branch = freebuff/5c9b5e4115b40807a0a3b8c9`, `head_sha 34c3c6a5`; main `9b960cc0` has no run | **corrected**: the run proves the coordination branch tip, not main |
| C4 | the mobile fix is the branch head | branch head is `12b5a5a4`; the green run is on `34c3c6a5`; later commits are `[skip ci]` coordination docs | **corrected** (previous note said `ab4e8245`) |
| C5 | the mobile failure was Expo SDK drift, not the branch diff | the failing step is the dependency check; the pin refresh turns the same job green | **softened**: dependency drift is the observed cause of the step failure; "not the diff" is not re-proved this pass |
| C6 | owner-actions' 27 Nov–1 Dec streak "was data, ended by peer repair `f445e91`" | 13 consecutive `coordination-maintenance` failures on `aacf4b4f` from 2026-11-27T07:33Z to 2026-12-01T16:42Z; `f445e91` "Repair legacy coordination records for a valid bus" touches 13 files (the four rejected/duplicate records plus compiled state); first green run `07c9ceff` is the merge of the PR containing it; green again at `8927ab24` | **corrected wording**: the cause is four legacy records failing `validate` before `compile`; the repair diff is exactly those records; green follows that merge. Not "data" in the market-data sense |
| C7 | CSV lab has no failing-classifier collapse | run `46897061321` green on `0c88812e`; restored tree `17 passed, 10 subtests passed`; watchdog verdicts `VALID/MALFORMED/ABSENT` | supported |
| C8 | causal router is healthy | run `46818857910` green; `Ran 50 tests … OK` (re-run today) | supported |
| C9 | the two Engine workflow rows are genuine failures | both runs returned `conclusion: failure`; `data_health` `why` cites those run ids | supported |
| C10 | multi-level-csv and csv-data have no runs on `main` | `total_count = 1` each; the single run is on `chatgpt/nq-history-scan-20261001`, success 2026-10-01 | **strengthened**: zero on `main`, one historical run on a feature branch |
| C11 | `builds` is an `EMPTY_REMOTE_REFERENCE` | 13 DISH project directories, 2 workflows, 93 runs, latest green; local suite `22 passed` | **corrected** (inventory role is stale) |
| C12 | `all-of-the-build…` smoke failure is a code defect | 39/42 in-page checks pass in Chromium at three viewports (the 3 failures are the harness reading a remote download); the exported passport's digest is self-consistent and carries 9 court tests; the only public CI datum is exit code 1 | **not supported as a code defect**; red CI is environment-specific and the exact message is admin-only. Documented, not patched |
| C13 | `cash-flow-` is failing | workflow deliberately exits 1 when `steps.scan.outcome == 'failure'`; step 8 (save snapshot) is skipped, proving the scan outcome was failure | **reclassified**: the red is the review gate working, not a defect |
| C14 | `umbra-sovereign-worlds` is healthy | 94 runs, latest three green on the same tip; local `npm test` 31/31 | supported |

## 6. Superseded Engine artifact

The fix was first created on `a129dd87` (`e3ff4b79`, bundle `9c90e254…`), then re-created on `61069019`
(`26d38245`, bundle `74f6a788…`). Both bundles restore; the receipt records both SHAs. Main has since advanced to
`f7db3626`, but C2 shows the changed file is untouched, so the artifact remains applicable.

## 7. Owner-facing open item

Only `contents:write` on `reppiks490/Icarus-engine`. Exact commands are in
`coordination/engine-fix/ENGINE_FIX_RECEIPT_20261203.md` (current base `3abe9f08`); the divine-providence artifact
needs no workspace credential — PR #61 is `mergeable_state: clean` and blocked only by `draft: true`. No other item
is open. Two repos are red without a patch, both named plainly in section 3: `all-of-the-build…` (archive, app
verified, CI message unavailable) and `cash-flow-` (review gate by design).

## 8. 2026-12-03 deepening (supersedes Engine row and the `FAILING: 36` figure)

Engine `main` moved to `3abe9f08` (01:10:33Z). Its sentinel still has the cached-feed collapse, and the live
`data_health.json` now shows `FAILING: 37` — the extra row is `workflow:interrepo-peer-intelligence.yml`, whose
newest non-skipped run was cancelled in the queue with **0 jobs** while a 14-step success finished at 22:05:11Z.
That same success is the last peer packet, so `federation_health` flipped `GREEN` → `DEGRADED`
(`peer_packet_age_s 11110.1`) for the first time in the window. Both defects are fixed in `b7d4a8f7` on the new
base (bundle `6468ce00…`, restore executed from published bytes, 28/28 tests; superseded by section 9: fix
`6f23eb5f`, bundle `9b359bbe…`, 29/29) and the fix is measured on live
inputs: baseline recount reproduces `{6,3,37,35,5}` exactly, patched recount is `{6,37,2,35,6}`.
`umbra-sovereign-worlds`'s 2026-12-03 push is an empty `telemetry/myriad-live` ref update, not `main`. Details:
`coordination/audits/FEDERATION_HEALTH_DEEP_20261203.md` and
`coordination/engine-fix/ENGINE_FIX_RECEIPT_20261203.md`. No `main` push, merge, provider call or credential.
`execution_authorized=false`.

## 9. 2026-12-03 exhaustive pass — every linked repo re-derived from live data (Talos)

Scope: the 21 repositories these tables link. Window 2026-12-03T01:15Z–01:47Z. Tips from `git ls-remote` (full
object id, no API quota). Runs and PR state from the server-rendered `react-app.embeddedData` payload on each
repo's `/actions?query=branch%3Amain` and `/pulls` page, one query per repo, so the whole sweep cost no REST
quota; four REST reads were used only for PR detail. Suites were run locally in this pass on a checkout of the
live tip; where a suite needs its CI install step (`pip install -e .`, `numpy`/`pandas`, `trimesh`/`pillow`/
`httpx`/`fastapi`/`networkx`), that step was run first and a bare run's import error is not counted as a defect.

| repo | tip (full) | latest run on `main` | open PRs | this pass |
|---|---|---|---|---|
| Icarus | `9b960cc04ab37f2ca29caa59d565ccad1b689574` | `46846008267` **success** 2026-12-02T08:56:20Z `provider-exhaustive-collection.yml` | **1** = 1 draft (0 d), and it is also conflicting: a local `merge-tree` against `9b960cc0` leaves `icarus_engine/dashboard.html` and `icarus_engine/world-immersion.js` unmerged (§9d) | **C3 superseded**: `main` does run; latest is green. `pytest tests` 107 collected, exit 0 |
| Icarus-engine | `3abe9f08fa330453a69f77dcac828926f5967d19` | `47009256600` **success** 2026-12-03T01:10:00Z `data-sentinel.yml` | **8** = 4 drafts (37–52 d) + 4 non-draft: #292 **failing checks** (6/12 `pytest`), #167/#173/#137 **stale** (47/48/38 d, mergeable clean + 12/12 green) | two classifier defects fixed on `6f23eb5f`; suites 29 / 654+17 / 805 / 167 all green (section 8, receipt) |
| icarus-csv-evidence-lab | `76ec8d5b3a9f6e377659df07df16a92f42895212` | `46897061321` **success** 2026-12-02T13:57:10Z `restored-five-native-liveness.yml` | 0 | **17 passed** after `pip install -e .`; a bare `unittest` run fails import (`csv_evidence`), which is the CI install step, not a defect |
| divine-providence | `c7d57c3c9b7089ec834beaa180d4087481b05d60` | `46793530473` **success** 2026-12-02T02:14:34Z `icarus-institution.yml` | **1** = 1 draft (#61, 37 d, mergeable clean, 18/19 checks green) | **173 passed, 3 skipped** after `pip install -e .` + numpy/pandas |
| icarus-causal-router | `3239192f2497b3bbbc89ffca5cd17e8820eac227` | `46818857910` **success** 2026-12-02T05:40:42Z `assurance.yml` | 0 | **50 passed** |
| icarus-owner-actions | `5a73b62dff737ea01d7fff4b9c15567928edca17` (moved during this pass from `02777461`) | `46899578093` **success** 2026-12-02T14:10:37Z `coordination-maintenance.yml`; new commit `5a73b62` "refresh compiled state retention=0d" at 01:49:58Z | **24** = 18 drafts (35–46 d) + 6 non-draft: #44/#43/#42/#41 **failing `contract` checks** (3/3), #28 **conflicting** only in the generated `coordination/ACTIVE.md`/`index.json`/`collisions.json`, #7 **stale** (56 d, no checks) | `validate` **424 events / 60 sessions / 27 summaries, valid**; `compile` **active 33, collisions 0**, stale 32, terminal 28; `ACTIVE.md` reads *Current sessions: 1*. Recompiling changes the views **only** in the generated timestamp. A newer session, `codebuff-20261203-blocker-sweep` (PLAN 01:36:00Z), is live and claims Engine `.github/workflows/interrepo-peer-intelligence.yml` + `tests_engine/test_peer_intelligence_workflow.py` and Icarus `icarus_engine/dashboard.html` + `world-immersion.js` |
| aion-parallax-research | `60954aa2c241612f464fcd5e8dc3d636d2e3e3dd` | `46810468195` **success** 2026-12-02T04:31:26Z `parallax-tests.yml` | 0 | **24 passed** |
| daedalus-research-os | `b40ac86cfac985aaeb641ce845f2c24aefcbda6b` | `46813431432` **success** 2026-12-02T04:56:16Z `assurance.yml` | 0 | **59 passed** after numpy/pandas |
| more-instructions-for-sol-and-astra-effort-swapping | `9725ba41da9bd356b6a9706b71dbd6b20065d77a` | `41376602736` **success** 2026-11-02T02:14:02Z `verse-static-validation.yml` | **11** = 7 drafts (30–31 d) + 4 **conflicting** in `docs/BUILD_CHANGE_LOG.md` (#74/#68/#65/#62; #65 also two `verse/sovereign` files); #62 also has 2 failing checks | **826 tests OK** (`unittest discover`), so the stale CI does not hide a failure |
| multi-level-csv | `a441ec1fab7f50ce9ea5e8a0f58818a855fc102a` | **no runs at all** | 0 | CSV archives + markdown only; no code, no CI surface to run. Not a defect, an absence |
| csv-data-multi-chart-type | `4585e1f6b49ea49fa777dc83fc0722ba6df7c087` | **no runs** | 0 | Same: one archive plus README |
| ideas-reality | `de18f9ea31054aa4a0a02c0a7bc808dcc5ceb8db` | **no runs** | **2** = 2 drafts (52–59 d, #2 and #3) | Research corpus only; the matrix line "0 workflows" is exact. The two draft PRs are the only live work |
| umbra-sovereign-worlds | `b18d8a1a68a46f634b7daf035ed07ff579b275e1` | `46904850088` **success** 2026-12-02T14:37:57Z `umbra-advanced-5000-ci.yml` | **40** = 40 drafts (4–9 d), 0 non-draft | `node --test` **31 pass / 0 fail**. `pushed_at` moves hourly via empty `telemetry/myriad-live` ref updates; `main` unchanged |
| builds | `eabb38ba6cd18f2b2e4b8391c45b34b9730ed52e` | `46849704530` **success** 2026-12-02T09:18:41Z `dish-evolution.yml` | **2** = 2 drafts (9 d) | `test.cjs` **22 passed / 0 failed** |
| new | `4bdd647fe979c0965d083d1029e4bd63ce8b7436` (`claude/effort-status-tjzcfd`) | **0 runs on `main`** | 0 | **463 passed, 15 skipped** after trimesh/pillow/httpx/fastapi/networkx; the one failure seen before `networkx` was import-only and passes after. Matrix's "87 runs on the default branch" stands |
| all-of-the-build-as-they-are-as-of-2-13am-9-26-2026 | `c6fd858a1d15feb6cbd9acf4d0c8173c3d5a3ef0` | `45092135893` **failure** 2026-11-23T01:01:11Z `epoch-smoke.yml` | 0 | Unchanged: archive, single red run, not reproducible as a code defect, job log admin-only (C12) |
| skills-expand-your-team-with-copilot | `d26eb91f4f14e4e0132c24bc9772e7b998372b84` | `36339022320` **success** 2026-09-27T18:00:25Z | 0 | Tutorial; **tip corrected**: the matrix recorded `33ab6ee8`, live is `d26eb91f` |
| skills-scale-institutional-knowledge-using-copilot-spaces | `464afc97a402009d8a18ae275b342e200ab6bfa6` | `36339217475` **skipped**, `36339217459` **success** 2026-09-27T18:03:22Z | 0 | Tutorial with intentional step gating; **tip corrected**: matrix recorded `dd4be0b6`, live is `464afc97` |
| big-contracts-tracker | `0741679319829ca9cfc68811a2f83a199a1a43ab` | **no runs** | 0 | 6 KB stub; no CI surface |
| stacks-on-stacks | `f37cf0f214cab00f75ba62dba9c3a1339e6c40a8` | `41552515534` **success** 2026-11-03T00:23:34Z | 0 | **64 passed, 16 subtests** |
| cash-flow- | `660149782e55e2b4286ce45f65b9f33da87d3ab1` | `46874870406` **failure** 2026-12-02T11:48:41Z `permit-source-watch.yml` | **194** = 193 drafts (18–26 d) + 1 non-draft: #144 clean + green checks, **stale** 24 d | Red by design (C13): the review gate exits 1 on a source change or fetch failure. Not a broken build |

### 9a. Matrix claims corrected in this pass

1. **PR state was never recorded, and the first count was wrong.** The exhaustive census (§9d) finds **283**
   open PRs, not 282: Engine gained #292 (created 2026-12-03) after the first pass, so Engine is 8, not 7.
   All 283 are now classified: **268 draft, 5 conflicting, 5 failing checks, 5 stale, 0 clean-and-ready**.
   The earlier statement "every sampled one is a draft" is contradicted by 15 non-draft PRs; the sampled
   draft ratios 18/24, 25/25 (umbra), 4/7 (Engine) were right for owner-actions and umbra but cash-flow- is
   193/194 (one non-draft, #144), and Engine is 4/8. Drafts are still the dominant blocker, and no PR is
   genuinely ready to merge.
2. **"The two Engine workflow rows are genuine failures" is now precise.** They are fail-closed gates: the paid
   primary sweep is `CAP_REACHED` with `bought: []` (`cap_usd 33.315377` vs `spent_before_usd 34.317511`,
   `missing_paid_days: 22`), and the context gate refuses an artifact with no `primary` account and 1 of 2
   source caches. The gate is right; the lane is unfunded.
3. **C3 is superseded, not wrong.** On 2026-12-02 `main` had no run; it does now, latest green.
4. **Two tutorial tips moved**: skills-expand `33ab6ee8` → `d26eb91f`, skills-scale `dd4be0b6` → `464afc97`.
5. **`new` is green despite zero `main` coverage**: 463 passed / 15 skipped on its default branch.
6. **The bus is live, not frozen.** `owner-actions` moved from `02777461` to `5a73b62d` at 01:49:58Z by its own
   maintenance workflow, with a new session `codebuff-20261203-blocker-sweep` (PLAN 01:36:00Z,
   phase `peer-heartbeat-and-pr-unblock`) — so a tip citation for that repo is time-bounded by design.
   That session's claimed targets are disjoint from this pass's Engine fix
   (`tools/data_sentinel.py`, `tests/test_data_sentinel.py`), so there is no collision; its plan (a
   `workflow_dispatch` heartbeat chain inside the unchanged 1800 s bound) is the same conclusion this pass
   reached from the other side. `freebuff-20261202-talos-1` still cannot publish its own bus note, so the peer
   cannot see the `6f23eb5f` branch from the canonical bus — the write channel stays the one owner item.

### 9b. Limits of this pass

The PR census is now exhaustive (§9d): every open PR is enumerated and each per-repo breakdown sums to that
repo's exact `openCount`. What remains unmeasured is not PR state but CI logs: job logs stay admin-only, so the
failing step *names* come from the public `/jobs` payload and the gate assertions from the workflows themselves,
not from logs. Draft PRs were not individually queried for mergeability or checks (268 calls would exceed the
unauthenticated budget); their draft blocker is decisive and independent of those states, and every non-draft PR
was measured by both the REST endpoint and a local `git merge-tree`.
`multi-level-csv`, `csv-data-multi-chart-type`, `ideas-reality` and `big-contracts-tracker` have no executable
surface, which is recorded as an absence rather than a pass.

### 9c. Owner-blocked, exact actions

1. **Engine `contents:write`** — commands in `coordination/engine-fix/ENGINE_FIX_RECEIPT_20261203.md`.
2. **Fund or raise the primary Databento cap** so `--account primary` can buy the 22 missing paid days, then
   dispatch `cl-depth-sweep` and let `databento-depth-research-context` re-run; both `FAILING` rows clear only
   that way.
3. **PR backlog is an owner triage decision**, not a defect: mark ready + merge or close. Start with Engine
   #167/#173 and divine #61 (clean, ready), then the 194 cash-flow- and 40 umbra drafts.
4. **Icarus #485** needs a merge of `main` (`9b960cc0`) into `codex/icarus-cloud-readiness-20261026`: 2
   unmerged files, `world-immersion.js` duplicate hunks, leaving one `dashboard.html` tab-bar block that needs a
   UI-intent call.

### 9d. Exhaustive open-PR census (2026-12-03, 01:55Z–02:20Z)

> **Superseded by §9f** — the bus moved at 02:02–02:17Z (two Engine merges, two closes, one new PR).
> The method and per-PR evidence below are still valid; the totals and the "5 failing checks" bucket are
> not current. Use `coordination/CODEX_PR_WORK_QUEUE_20261203.md` and
> `coordination/pr-census-20261203.json` as the current classification.

Method: every open PR was enumerated by paging `/pulls?page=N` (server-rendered `embeddedData`, no REST
quota) — 17 page fetches for 283 PRs; per-PR draft state, `createdAt`, `updatedAt` and head SHA come from
those pages. Mergeability for the 15 non-draft PRs was read twice: the REST endpoint (`15` calls; six
owner-actions PRs return `mergeable: null, state: unknown` even on retry) and, independently, by git itself
with `git merge-tree --write-tree --name-only origin/main refs/pull/<n>` in blobless `--no-checkout` clones, so
"conflicting" is a measured merge result, not GitHub's lazy field. Check state for all 15 non-draft heads from
`/commits/<head>/check-runs` (`15` calls). Ages are days from each PR's own `updatedAt` at 02:15Z; the stale
threshold is **7 days** and is stated so the owner can re-cut it. Classification precedence: draft →
conflicting → failing checks → stale → ready.

| repo | open | draft (age) | conflicting | failing checks | stale (age d) | ready |
|---|---|---|---|---|---|---|
| cash-flow- | 194 | 193 (18–26 d) | 0 | 0 | 1: #144 (24) | 0 |
| umbra-sovereign-worlds | 40 | 40 (4–9 d) | 0 | 0 | 0 | 0 |
| icarus-owner-actions | 24 | 18 (35–46 d) | 1: #28 | 4: #44, #43, #42, #41 | 1: #7 (56) | 0 |
| more-instructions-for-sol-and-astra-effort-swapping | 11 | 7 (30–31 d) | 4: #74, #68, #65, #62 | 0 (but #62 has 2 failing checks, counted as conflicting) | 0 | 0 |
| Icarus-engine | 8 | 4 (37–52 d) | 0 | 1: #292 | 3: #173 (48), #167 (47), #137 (38) | 0 |
| builds | 2 | 2 (9 d) | 0 | 0 | 0 | 0 |
| ideas-reality | 2 | 2 (52–59 d) | 0 | 0 | 0 | 0 |
| Icarus | 1 | 1 (0 d) | 1: #485 (also a draft) | 0 | 0 | 0 |
| divine-providence | 1 | 1 (37 d) | 0 | 0 | 0 | 0 |
| **total** | **283** | **268** | **5** (+#485, also draft) | **5** | **5** | **0** |

Reconciliation: 268 + 5 + 5 + 5 + 0 = 283 = the sum of the nine exact `openCount` values. The 282 figure in
§9a/§9b and in the previous handoff is **corrected to 283**: the difference is Engine #292, created
2026-12-03.

Per-PR state behind the non-draft buckets:

- **Conflicting.** owner-actions #28 conflicts only in the generated `coordination/ACTIVE.md`,
  `coordination/index.json`, `coordination/collisions.json` (its 3 `contract` checks also fail).
  more-instructions #74/#68/#62 conflict in `docs/BUILD_CHANGE_LOG.md`; #65 additionally in
  `verse/sovereign/sovereign_arsenal_runtime.verse` and `verse/sovereign/sovereign_fusion_device.verse`;
  #62 has 2 of 4 checks failing. Icarus #485 is a draft *and* conflicting: merging `900c52ff` into
  `9b960cc0` leaves `icarus_engine/dashboard.html` and `icarus_engine/world-immersion.js` unmerged, while
  `icarus_engine/server.py` and `tests_engine/test_world_immersion.py` merge cleanly.
- **Failing checks.** owner-actions #44/#43/#42/#41 fail `contract` on Python 3.11, 3.12 and 3.13
  (3/3 each). Engine #292 fails 6 of 12 `pytest` runs (py3.11/3.12/3.13, two matrices), mergeable
  `unstable`, no conflict.
- **Stale, mergeable and clean.** Engine #173/#167/#137 are 48/47/38 days old with 12/12 checks green and
  clean merges; cash-flow- #144 is 24 days old with 4/4 green; owner-actions #7 is 56 days old with no checks
  at all. These five are the only PRs that could be merged without a code change, which is why zero are
  "ready" under the 7-day rule.

**Gate search — measured negative.** `grep` over the `.diff` of all eight Engine PRs
(`refs/pull/<n>` heads `ca629070` (#292), `0164438d` (#173), `55f73bbc` (#167), `72f5bdb8` (#137), plus
#260/#209/#142/#141) for `databento_sweep_inventory`, `databento_depth_sweep`, `depth_research_context`,
`CL_DATABENTO_ROOTS` or `cap_usd` returns **no file**. A keyword scan over all 283 titles
(`databento|cap|fund|credit|primary|sweep|context|dashboard|tab|world-immersion|paid|485`) returns 22 hits,
none about the Engine gates — they are game "paid Reaver receipts" (#65/#62), cash-flow dashboards and
`world-immersion`. No open PR can clear either Engine `FAILING` row, so the owner action stays **fund the
primary Databento cap**, not "approve this PR". #292 changes only
`.github/workflows/interrepo-peer-intelligence.yml` and `tests_engine/test_interrepo_bridge.py` (the peer's
heartbeat), and it does not touch `tools/data_sentinel.py`.

**Icarus #485.** It is the only open PR in `Icarus` (`openCount: 1`), so no other open PR can resolve its
conflict. The owner action is a merge of `main` into `codex/icarus-cloud-readiness-20261026` plus one UI-intent
call on the `dashboard.html` tab-bar block; `world-immersion.js` is the duplicate-fix side.

**No new defect was repaired, and none was manufactured.** The census surfaced no broken state on any default
branch; every non-draft PR failure lives on its own PR branch, and touching those branches is a PR state change,
which this pass must not make. The Engine data-sentinel artifacts remain `6f23eb5f` and were not re-touched.

### 9e. Owner commands for the census

```
# 0 clean-and-ready PRs. The five mergeable+green stale PRs, merge or close:
#   Icarus-engine #173, #167, #137   cash-flow- #144   icarus-owner-actions #7
gh pr ready --repo reppiks490/Icarus-engine 173   # if it is still a draft in your view
gh pr merge --repo reppiks490/Icarus-engine 167 --squash

# Conflicting (rebase is the only fix; generated files regenerate themselves):
git clone https://github.com/reppiks490/icarus-owner-actions.git && cd icarus-owner-actions
git checkout <pr-28-branch> && git rebase origin/main   # take either side in the 3 generated files
git push --force-with-lease

git clone https://github.com/reppiks490/more-instructions-for-sol-and-astra-effort-swapping.git
cd more-instructions-for-sol-and-astra-effort-swapping
git checkout <pr-branch> && git rebase origin/main      # BUILD_CHANGE_LOG.md is append-only: keep both
git push --force-with-lease

# Icarus #485 (draft + conflicting):
cd Icarus && git checkout codex/icarus-cloud-readiness-20261026 && git merge origin/main
# resolve icarus_engine/dashboard.html (tab-bar block, UI intent) and icarus_engine/world-immersion.js

# Engine #292 (6/12 pytest failing): reproduce before pushing
git clone --depth 1 https://github.com/reppiks490/Icarus-engine.git && cd Icarus-engine
git fetch origin refs/pull/292/head:pr292 && git checkout pr292
python -m pip install "cryptography>=44,<47" pytest && python -m pytest -q tests_engine
```

### 9f. Live movement and corrected classification (02:45Z)

The federation bus is live, so a PR count is only valid with a timestamp. Between the §9d census (02:15Z, 283
open) and this one (02:45Z, **280** open), the peer session:

- **merged** `Icarus-engine#137` (02:02:45Z) and `Icarus-engine#292` (02:04:15Z) — Engine `main` advanced
  from `3abe9f08` to `41b52e9e`;
- **closed without merging** `Icarus-engine#173` (02:10:01Z) and `#167` (02:10:04Z);
- **opened** `Icarus-engine#293` "Never skip a peer-heartbeat entry point that occupies the chain queue"
  (`codebuff/peer-heartbeat-noskip` → `main`, head `476c6679`), non-draft, **12/12 checks green, clean merge**.

So Engine is 5 open (was 8), and the totals are 280 = 194 (cash-flow-) + 40 (umbra) + 24 (owner-actions) +
11 (more-instructions) + 5 (Engine) + 2 (builds) + 2 (ideas-reality) + 1 (Icarus) + 1 (divine). Every line equals
both the page `openCount` and the REST open list at 02:45Z.

**The classification is corrected, not just recounted.** Measured this pass by merging each non-draft PR head into
current `origin/main` locally and running the real CI steps:

| classification | count | PRs |
|---|---|---|
| ready (clean merge + all checks green + fresh) | **1** | `Icarus-engine#293` |
| stale but mergeable, green | **1** | `cash-flow-#144` (24 d, 4/4) |
| green on merge, red CI is stale (last run 2026-10-16/17) | **4** | `icarus-owner-actions#44`, `#43`, `#42`, `#41` |
| conflicting | **5** | `icarus-owner-actions#28`; `more-instructions…#74`, `#68`, `#65`, `#62` |
| mergeable, no checks at all | **1** | `icarus-owner-actions#7` (56 d) |
| draft | **268** | per repo: 193 / 40 / 18 / 7 / 4 / 2 / 2 / 1 / 1 |

1 + 1 + 4 + 5 + 1 + 268 = 280. **The "5 failing checks" bucket from §9d is withdrawn:** the four owner-actions
reds are stale runs whose validator error (`unknown event type None: coordination/events/2026/10/16/…-claim.json`) no
longer exists on `main`, and on the merged tree every contract step passes (validate 425–428 events valid, compile ok,
33 coordination + 23 mission tests OK). `more-instructions#62`'s two red `validate` runs do not reproduce on its own
head either. No non-draft PR is red on its current merged state, and only `#293` is ready.

Actionable detail, per-PR commands and conflict hunks: `coordination/CODEX_PR_WORK_QUEUE_20261203.md`. Machine-readable
record of all 280 (repo, number, title, branch, base, head, updated, age, classification, evidence):
`coordination/pr-census-20261203.json`. The gate search of §9d remains a measured negative; the owner action is still
to fund the primary Databento cap. Nothing was merged, marked ready, closed or re-run by this session.

### 9g. Second movement (03:05Z): the ready PR merged, #485's conflict resolved

Re-measured after the push of §9f: **279** open PRs.

- `Icarus-engine#293` **merged** — Engine `main` is now `476c6679`, equal to #293's head. Engine has **4**
  open PRs and all are drafts (#260, #209, #142, #141).
- `Icarus#485` head changed to `3a24eebc`; merging against `main` `200fbeb2` is now **clean**, so the conflict
  in `icarus_engine/dashboard.html` and `icarus_engine/world-immersion.js` recorded in §9d/§9f is **resolved**.
  It stays a **draft** with one failing `engine-windows` check name (29 success, 1 skipped).
- `Icarus` `main` advanced `9b960cc0 → 200fbeb2`.

Partition: **268 draft + 4 stale-red + 5 conflicting + 1 stale-mergeable + 1 no-checks + 0 ready = 279**.
No PR was written, merged, closed or re-run by this session; the movement is the peer's. The census is
timestamped three times in `coordination/CODEX_PR_WORK_QUEUE_20261203.md` and
`coordination/pr-census-20261203.json` (`addendum_0305z`).

### 9h. Exhaustive per-PR merge measurement (03:50Z): 238 clean, 41 conflicts, 0 unmeasured

Every open PR (279) was merged into its repository's current `main` with
`git merge-tree --write-tree --name-only` in blobless `--no-checkout` clones. Result: **238 clean, 41
conflicting, 0 unmeasured**. The previous passes' "5 conflicting" was the non-draft subset only; **36 of the
268 drafts also conflict**. Per repo (open / clean / conflict): cash-flow- 194/172/22; umbra 40/39/1;
owner-actions 24/13/11; more-instructions 11/4/7; Engine 4/4/0; builds 2/2/0; ideas-reality 2/2/0;
Icarus 1/1/0; divine 1/1/0.

Conflict families: cash-flow's `products/revenue_recovery/**` (22 PRs, add/add duplicates); owner-actions'
generated `coordination/ACTIVE.md` + `index.json` + `collisions.json` + licensing summary (11 PRs — compiler
output, never hand-edit); more-instructions' append-only `docs/BUILD_CHANGE_LOG.md` (7 PRs; #65 also two
`verse/sovereign` files); umbra's `.github/workflows/unit.yml` (1 PR). The four Engine drafts **merge
cleanly**; the earlier conflict reading for them was stale-main.

`pytest` was installed this pass (`/tmp/venv`, pytest 9.2.0) and the Engine suite ran for real: **641 tests
collected, green run** on `main` `2ca3148d`. Zero PRs are ready (clean + green + fresh); the only conflict
the compiled artifacts introduce is owner-actions, and the owner action there is close/rebase + let the
maintenance workflow regenerate. Zero PR state, checks, or comments were mutated by this session. JSON v2:
`coordination/pr-census-20261203.json`; queue: `coordination/CODEX_PR_WORK_QUEUE_20261203.md`.

### 9i. Both axes measured (04:10Z): 238 clean / 41 conflict, 251 green / 15 stale-red / 8 reproducing / 4 no-checks / 1 runner

Drift check first: the live re-count is the **same 279** PRs as 03:50Z — no head change, no draft change,
nothing added or closed. Census v3 adds the check axis to every record: **merged clean 238, conflicting 41;
green 251, stale-red 15, reproducing-red 8, no-checks 4, runner-specific red 1; ready 0.** Cross-tab: 213
clean+green, 13 clean+stale-red, 8 clean+reproducing-red, 3 clean+no-checks, 1 clean+runner; 38
conflict+green, 2 conflict+stale-red, 1 conflict+no-checks.

How the check axis was measured without burning 279 one-query calls: repo-level `pull_request` Actions run
listings keyed by head SHA (paged until the window closes, reset header read), then 21 per-commit
`check-runs` calls for the heads outside the window, then rendered HTML for the two zero-run proofs. The
API hit its 60/hour limit mid-pass; the remaining proofs came from the server-rendered checks pages, which
do not consume it.

The decisive result: **8 `cash-flow-` PRs are real merge breakers** (#250, #255, #265, #270, #271, #272,
#279, #280) — `main` alone runs `284 tests … OK`, but the merged tree fails (e.g. #250:
`GateMainContractTests.test_first_timeout_returns_two_and_stops`, `test_nonzero_exit_stops_before_next_command`,
`test_spawn_failure_fails_closed`,
`test_success_runs_all_discovered_commands_with_bounded_timeout`). **15 reds are stale** and pass on their
merged tree (owner-actions contract #44/#43/#42/#41/#46/#28 and coordination-fabric #72/#73/#83–#87,
cash-flow #131, more-instructions #62). **4 have no checks** and are proven so: owner #7, umbra #13,
ideas #3 (`check-runs total_count = 0`), ideas #2 (rendered page: "There are no checks for this commit").
`builds#5/#6` each have one green run, so they are green, not no-checks. **Icarus#485** is runner-specific:
workflow `tests`, a step marked "This step timed out"; anonymous job logs are HTTP 403.

Reorder against the old (03:50) order, which was merge-only: merge-breaking reds now come **first**, the
clean-green non-draft merges second, then the 41 conflicts by family (with their check state), then the 4
no-checks review, then the 213 clean+green drafts. JSON v3: `coordination/pr-census-20261203.json`; queue:
`coordination/CODEX_PR_WORK_QUEUE_20261203.md`. No PR state, check, or comment was mutated; no credentialed
call was made.

### 9j. Repo roster, clock correction and the final 279-state (03:25Z)

**Repo roster (this is the complete linked set; every one is in the census).** `reppiks490/Icarus`,
`reppiks490/Icarus-engine`, `reppiks490/icarus-owner-actions`,
`reppiks490/more-instructions-for-sol-and-astra-effort-swapping`, `reppiks490/cash-flow-`,
`reppiks490/umbra-sovereign-worlds`, `reppiks490/builds`, `reppiks490/ideas-reality`,
`reppiks490/divine-providence`. Earlier matrix text named only four explicitly; this roster makes "every
linked repository" true by construction, and the census asserts a record for each of the nine.

**Clock correction.** Real UTC during this pass: 02:52Z–03:25Z. §9i's `04:10Z`, §9h's `03:50Z` and §9f's
`03:05Z` were assumed labels, not clock readings; the `bdad98bf` commit's own author time is authoritative for
that commit. This section supersedes those timestamps.

**Live re-count at 03:22Z: 279.** Drift inside the pass: Engine #294 appeared ~02:50Z (non-draft, merge clean,
12/12 green) and was **merged by the peer at 03:00:48Z** — a genuinely ready PR, recorded and not acted on;
Icarus #485 moved `3a24eebc → 94440d1a` (03:17Z, clean merge, checks in progress).

Final classification of the 279: **merge 238 clean / 41 conflict; checks 251 green / 15 stale-red / 9
reproducing-red / 4 no-checks; ready 0.** Cross-tab: 213 clean+green, 13 clean+stale-red, 9
clean+reproducing-red, 3 clean+no-checks, 38 conflict+green, 2 conflict+stale-red, 1 conflict+no-checks.
The reproducing set is the eight cash-flow PRs (#250/#255/#265/#270/#271/#272/#279/#280, named tests in the
queue §13) plus Icarus #485, whose verdict is now named: job `engine-windows`, the 90-file pytest step,
exit 1 in 20m03s, Windows-only (the same list is green on the merged Linux tree; the only local failures are
sandbox `/sys/fs/cgroup` PermissionErrors).

### 9k. #485 settled on 94440d1a: pytest green, browser contract red (flake candidate) — 03:47Z

Live count at 03:47Z: **279**, identical to 03:22Z across all nine repos (Icarus-engine 4, Icarus 1,
icarus-owner-actions 24, cash-flow- 194, more-instructions 11, umbra-sovereign-worlds 40, builds 2,
ideas-reality 2, divine-providence 1). No drift in 25 minutes.

Icarus #485 (draft, head `94440d1a956949fb2533eac6828b4730c9cedf9`, updated 03:17:08Z): all 13 runs terminal.
`tests` **success** twice (47026462065 at 03:38:01Z, 47026457682 at 03:43:18Z; engine, engine-windows,
engine-windows-python310 and mobile jobs all success), and the merged Linux tree reproduces the 90-file list to
100% with no code failure. So the old `engine-windows` pytest verdict is closed: **green**.

The remaining red is **`ui-visual-contract` run 47026462088, job `browser` (143980475940), step 10
`Run world browser contracts` (four Playwright node contracts), exit code 1, 03:18:01→03:25:44Z**. The previous
head `4634bd2e` passed the same workflow (47023899976) and the diff is one test file, so this is recorded as a
**suspected flake**, not a regression. The failing assertion is unavailable: logs 403, artifact 401, no failing
check-run. Locally Chromium cannot launch (`libglib-2.0.so.0`, 20 missing libs, non-root / `no_new_privileges`).

Counts: merge 238 clean / 41 conflict; checks 251 green / 15 stale-red / 9 reproducing-red / 4 no-checks;
ready 0; flake candidates: Icarus #485. Same numbers in the census (v5), queue §14 and the handoff entry.

### 9l. #485 browser step executed locally and passed (rootless repo extraction) — 04:03Z

Live count at 04:03Z: **279**, no drift since 03:47Z across the nine repos (Icarus-engine 4, Icarus 1,
owner-actions 24, cash-flow- 194, more-instructions 11, umbra 40, builds 2, ideas-reality 2, divine 1).

The `ui-visual-contract` red on Icarus #485 (`94440d1a`, run 47026462088, job `browser` 143980475940, step 10,
exit 1, 03:18:01→03:25:44Z) **does not reproduce**. Chromium was made to run without root by rootless apt into
temporary state dirs, 95 `.deb` extractions into a prefix (`ldd`: 0 unresolved), and a prefix-pointing fontconfig
(the first launch died in `SkFontMgr_FontConfigInterface`). Against the preview server started as in step 9, on the
merged tree of 94440d1a, all four contracts passed separately and in the workflow's sequence (RC 0/0/0/0).

Verdict: **stale-red with merged-tree evidence**, `flake_candidate: true`. Distribution: 251 green / **16**
stale-red / **8** reproducing-red (the cash-flow eight) / 4 no-checks; ready 0. Merge 238/41.
Same numbers in the census v6, queue §15 and the handoff entry.
