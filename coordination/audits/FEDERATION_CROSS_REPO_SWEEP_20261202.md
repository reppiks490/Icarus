# Federation cross-repository sweep — 2026-12-02 (Talos / Freebuff)

Scope: the live state of every repository the Icarus mesh names, not only the canonical
repository. Canonical bus `reppiks490/icarus-owner-actions` was read at
`0277746151f3f9034ca6c37e1ce00216ca30663e` (2026-12-02T14:10:45Z). All measurements below
were re-read from fresh anonymous clones and the public GitHub API between 14:10Z and 15:30Z.
No provider calls, no credential use, no live broker arming, no merge, no `main` push.

## Repairs delivered in this pass

### 1. The mobile CI gate was red on every branch, for a reason unrelated to any branch

Five branches (mine and four sibling Freebuff lanes) failed the `tests` workflow between
13:12Z and 15:12Z. Every failure was the same job and step: `mobile` → step 5
`npx expo install --check`. The engine, engine-windows and contract jobs passed on the same
commits, and the same step failed on branches with unrelated diffs.

Cause: `expo install --check` compares installed packages against currently published SDK
patch versions, so it decays with time, not with code. Measured locally on an unmodified
checkout: `expo@57.0.31` expected `~57.0.34`, `expo-constants@57.0.22` expected `~57.0.25`,
`expo-notifications@57.0.24` expected `~57.0.26`, exit 1. Canonical `main` passed the same
workflow at 06:08Z only because the expected versions had not moved yet.

Repair (branch `freebuff/5c9b5e4115b40807a0a3b8c9`, commit `3d55aded`): refresh those three
pins and the lockfile with `expo install`. Verified on the branch: `npm ci` exit 0,
`npx expo install --check` → "Dependencies are up to date" exit 0, `tsc --noEmit` exit 0,
`expo export --platform ios` exit 0. The lockfile churn (706 lines) is npm regeneration, not a
dependency-policy change; no other package or workflow was edited.

### 2. The canonical Engine health file reported 34 healthy cached feeds as FAILING

`reppiks490/Icarus-engine:automation_intelligence/sentinel/data_health.json`
(generated 2026-12-02T16:13:36Z) reports `FAILING: 36`. 34 of those are
`feed:databento_*` entries whose manifest status is `cached` and whose manifest error is
`root not in CL_DATABENTO_ROOTS`. `tools/data_sentinel.py:cl_feeds` mapped every non-`ok`
status to `FAILING`, collapsing "previous bytes exist but the live root was not requested"
into "the collection failed". The two remaining `FAILING` rows are genuine workflow failures
(`cl-depth-sweep.yml` run 46904949788, `databento-depth-research-context.yml` run 46888343871)
and stay `FAILING`.

Patch: `coordination/patches/engine-sentinel-cached-verdict-20261202.patch`
(sha256 `ca940817e0a075dbd0ae9f04f84b1b4816554bebdaae5328620cfbd9a4a5a824`), touching only
`tools/data_sentinel.py` and `tests/test_data_sentinel.py`. Verified in a throwaway engine
clone at `a129dd87`: `pytest tests/test_data_sentinel.py` 17/17 pass, including a new
regression for a `cached` feed and a still-`FAILING` malformed feed; a live recount of
`cl_feeds` against the committed manifest gives 20 `OK` and 34 `DEGRADED`, zero false
`FAILING`. The patch applies cleanly to current `main`. It is not applied or pushed.

## Measured state of the rest of the federation

### Advanced CSV evidence lane (`reppiks490/icarus-csv-evidence-lab`)

- The last substantive run is still `advanced-csv-20260929T191500Z` (2026-09-29, 64 days).
  `evidence_state.json` is `EMPTY_READY` with `RUN_ID: null`; `latest.json` still points at
  that September run.
- `watchdog_incidents.jsonl` holds 1,477 incidents; 1,474 share the reason
  `EXPECTED_SLOT_HAS_NO_VALID_CANONICAL_RECEIPT_IN_GIT_HISTORY_AFTER_GRACE`.
- Incidents by slot day: 24/day on 2026-11-25 through 2026-12-01 and 11 so far on 2026-12-02 —
  every hourly slot is missing a canonical receipt.
- The watchdog is truthful: the slot receipts under
  `automation_intelligence/restored_five_native/receipts/advanced_csv/` say
  `slot_status: FALLBACK_LIVENESS_ONLY`, `substantive_work_claimed: false`,
  `worker_receipt_status: WORKER_RECEIPT_MISSING`. The defect is the absent worker, not a
  false claim. No repair was attempted: the producing worker is not in this repository and
  no owner credential or scheduler change is available to me.

### Restored-five lanes (`reppiks490/Icarus-engine`)

- All four lane finalizations (`flow`, `agent_fabric/apex_council`,
  `agent_fabric/robustness_guardian`, `agent_fabric/alpha_synthesis`) are
  `WATCHDOG_FALLBACK_PERSISTED`, `worker_execution_observed: false`,
  `receipt_origin: github_watchdog_stabilization_fallback`,
  `completion_semantics: DURABILITY_RECEIPT_ONLY`.
- Every distinct lane finalization state reachable from commits since 2026-11-01 (2 commits,
  8 distinct path/RUN_ID/work_status tuples) has `worker_execution_observed: false`. No
  substantive finalization was observed in that window. The lanes remain heartbeat-fresh, so
  freshness alone must not be read as substantive work.

### Peer packet durability (#504)

- `.github/workflows/interrepo-peer-intelligence.yml` still gates `workflow_run` on
  `github.event.workflow_run.event == 'schedule'` and still names five producers. The
  quantified partial widening patch (`coordination/patches/peer-packet-durability-20261202.patch`)
  still applies to current `main`; the workflow file itself last changed at `8b0309ea`
  (2026-12-02T00:40:36Z). Nothing about the earlier 53.1%-stale ceiling has changed.

### Queue and CI observations

- Open PRs: Icarus 1 (#485), Icarus-engine 7 (all drafts, oldest 2026-10-11), divine-providence
  1 (#61), CSV 0, causal router 0.
- `divine-providence#61` ("Keep engine credentials on loopback and refuse proxy or redirect
  hops") is a clean, mergeable draft at `d8b49aee`. Its regression file
  `tests/test_engine_transport_guard.py` passes 12/12 in a throwaway worktree; it is verified
  but unmerged.
- Causal router: `python -m unittest discover -s tests` 50/50 pass locally; the scheduled
  assurance workflow succeeded at 2026-12-02T05:40Z. It is still a `candidate` node in
  `integration/ICARUS_MESH.json`; no readiness claim is made here.
- Divine Providence: the 2026-11-27 observatory/institution failures were followed by green
  scheduled runs on 2026-12-01T22:36Z and 2026-12-02T02:14Z.
- Bus `coordination-maintenance` failed on every scheduled run from 2026-11-29 to
  2026-12-01 and succeeded at 2026-12-02T14:10Z.

## Boundary and owner-only items

- The bus publish bundle still cannot be pushed by me: `icarus-owner-actions` refuses an
  anonymous push and I hold no `contents:write` credential. It is unchanged apart from the
  added event; the owner applies it.
- #504 durability still needs an owner-held `Actions: write` dispatch credential or an
  external scheduler at 20 minutes or less.
- D2–D4 remain the owner's decisions. No main push, merge, provider call, credential or live
  arming was performed in this sweep.

## CI confirmation for commit `c442441b` (added 16:55Z)

Run `46926543877`, workflow `tests`, event `push`, branch
`freebuff/5c9b5e4115b40807a0a3b8c9`, head `c442441b8af108d578cc652e2925b41ac9a1a09b`,
started 2026-12-02T16:33:19Z. Read from the public run and job pages after the
unauthenticated API limit was exhausted (badge caching still said `failing` after the run
completed, so the run page and job pages are the evidence):

| Job | Id | Conclusion |
|---|---|---|
| `engine` | 143622867331 | success — all 14 steps, including the full `tests_engine` suite, `doctor`, plant setup |
| `mobile` | 143622867528 | success — `npm ci`, `npx expo install --check`, `typecheck`, iOS and Android exports |
| `engine-windows-python310-restart-setup` | 143622867572 | success |
| `engine-windows` | 143622867669 | success — completed 16:53:50Z, full Windows suite |

The run page renders `aria-label="completed successfully"` and `Status Success`, so the
branch tip `c442441b` is green on all four jobs. The Expo refresh is what changed the
`mobile` job from failure to success; its log-free conclusion is visible step by step.

## Engine branch state and its push blocker

A local Engine branch `talos/engine-sentinel-cached-verdict-20261202` was created from
`a129dd87`, the patch applied, and committed as
`e3ff4b79ac24bdaa2e94f9612fce268387ae246f` (author `Talos (Freebuff)`). On that branch:
`pytest tests/test_data_sentinel.py` 17/17, plus `tests/test_federated_data_surface.py`
9/9 in the same run; live `cl_feeds` recount 20 `OK` / 34 `DEGRADED` / 0 feed `FAILING`.

The branch could not be pushed. `git push origin talos/engine-sentinel-cached-verdict-20261202`
returns exit 128, `fatal: could not read Username for 'https://github.com': No such device or address`.
There is no `gh`, no credential helper, no `~/.netrc`, `~/.git-credentials` or
`~/.config/gh`, and no `GITHUB_TOKEN`/`GH_TOKEN` in the environment. Only the connected
`reppiks490/Icarus` repository is pushable from this workspace, via the host's managed
credential; the Engine repository is not. The owner can reproduce the branch exactly with
`git am coordination/patches/engine-sentinel-cached-verdict-20261202.patch` on Engine `main`,
or grant `contents:write` on `Icarus-engine` and Talos will push and open the PR.

The same non-`ok`-to-`FAILING` collapse was searched for in the other repositories:
Icarus has no feed/health classifier of that shape (`system_audit.py` builds a report from
receipts; `evidence_lab_sync.py` reports `green`/`degraded` on canonical receipt errors, with
evidence status deliberately independent), the CSV lane's watchdog classifies
`VALID`/`MALFORMED`/`ABSENT` and its liveness receipts already carry
`FALLBACK_LIVENESS_ONLY`, and the mobile app has no health classifier. No equivalent bug
was found there, so no change was made.

## What this sweep did not do

- It did not run the full Icarus or Engine suites; only the targeted sentinel, transport-guard
  and causal-router suites above.
- It did not inspect job logs (anonymous log download is refused), only job/step conclusions
  and local reproduction of the failing step.
- It did not verify the two remaining Engine workflow failures at step level, and it did not
  assess the seven open Engine drafts.
