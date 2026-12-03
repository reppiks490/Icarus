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
base (bundle `6468ce00…`, restore executed from published bytes, 28/28 tests) and the fix is measured on live
inputs: baseline recount reproduces `{6,3,37,35,5}` exactly, patched recount is `{6,37,2,35,6}`.
`umbra-sovereign-worlds`'s 2026-12-03 push is an empty `telemetry/myriad-live` ref update, not `main`. Details:
`coordination/audits/FEDERATION_HEALTH_DEEP_20261203.md` and
`coordination/engine-fix/ENGINE_FIX_RECEIPT_20261203.md`. No `main` push, merge, provider call or credential.
`execution_authorized=false`.
