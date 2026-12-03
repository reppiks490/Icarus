# Codex work queue — every open PR in the federation, measured

**Taken:** 2026-12-03 between 02:45Z and 03:05Z. **Replaces** the sampled picture in
`coordination/audits/FEDERATION_REPO_MATRIX_20261202.md` §9a/§9d for the *classification*, and the JSON
manifest next to this file, `coordination/pr-census-20261203.json`, for the *data* (280 records: repo, number,
title, branch, base, head, updated, age, classification, evidence).

This document is written for Codex, or any owner with write access. **This session made no PR change**: no
merge, no mark-ready, no close, no check re-run, no comment, no branch push to any PR. Everything below was
measured read-only, locally, and is stated so you can act on it.

---

## 0. The bus moved while we were measuring — read this first

The census is *live*. Between the 02:15Z pass (283 open) and this pass (02:45Z) the peer session changed
`reppiks490/Icarus-engine`:

| event | PR | time (UTC) | result |
|---|---|---|---|
| merged | #137 "R01-C2: pre-register FR-1, the win-rate frontier (for Codex …)" | 02:02:45 | `main` advanced |
| merged | #292 "Keep the federation peer packet fresh with a self-sustaining heartbeat" | 02:04:15 | `main` advanced |
| closed (not merged) | #173 "Coordination: …" | 02:10:01 | gone |
| closed (not merged) | #167 "Coordination: refresh …" | 02:10:04 | gone |
| opened | **#293** "Never skip a peer-heartbeat entry point that occupies the chain queue" | 02:17Z | **12/12 green, clean merge** |

Engine `main` is now **`41b52e9e`** (was `3abe9f08`). Totals: **280**, not 283 and not 282. Do not treat
any older figure in the matrix or handoff as current; a PR count in this federation is a timestamped fact.

---

## 1. Manifest at 02:45Z

| repo | open | draft | ready | stale-but-mergeable | stale-red / green-on-merge | conflicting | mergeable, no checks |
|---|---|---|---|---|---|---|---|
| cash-flow- | 194 | 193 | 0 | 1 (#144) | 0 | 0 | 0 |
| umbra-sovereign-worlds | 40 | 40 | 0 | 0 | 0 | 0 | 0 |
| icarus-owner-actions | 24 | 18 | 0 | 0 | **4** (#44, #43, #42, #41) | 1 (#28) | 1 (#7) |
| more-instructions-for-sol-and-astra-effort-swapping | 11 | 7 | 0 | 0 | 0 | **4** (#74, #68, #65, #62) | 0 |
| Icarus-engine | 5 | 4 | **1 (#293)** | 0 | 0 | 0 | 0 |
| builds | 2 | 2 | 0 | 0 | 0 | 0 | 0 |
| ideas-reality | 2 | 2 | 0 | 0 | 0 | 0 | 0 |
| Icarus | 1 | 1 (#485) | 0 | 0 | 0 | 0 | 0 |
| divine-providence | 1 | 1 | 0 | 0 | 0 | 0 | 0 |
| **total** | **280** | **268** | **1** | **1** | **4** | **5** | **1** |

268 + 1 + 1 + 4 + 5 + 1 = 280.

Each repo line equals the page `openCount` and the REST `state=open` list at 02:45Z. Method: page
`/pulls?page=N` (no quota), REST `/pulls` for branch refs, `git merge-tree --write-tree` for conflicts,
`/commits/<head>/check-runs` for check names, and local clone merges + test runs for the red CI.

---

## 2. Do these first — the seven PRs that need no code change

In this order. All commands assume `gh` is authenticated as an owner with write access.

1. **`Icarus-engine#293`** — "Never skip a peer-heartbeat entry point that occupies the chain queue",
   branch `codebuff/peer-heartbeat-noskip` → `main`, head `476c6679be43e6af54f7a993a070b5431405ecd4`.
   12/12 checks **success**, `git merge-tree` clean. It is the peer's own heartbeat follow-up (#292, the
   previous one, merged 02:04Z); merge it and the live chain keeps moving.
   ```
   gh pr view 293 --repo reppiks490/Icarus-engine --json mergeable,mergeStateStatus,statusCheckRollup
   gh pr merge 293 --repo reppiks490/Icarus-engine --squash
   ```
2. **`icarus-owner-actions#44`, `#43`, `#42`, `#41`** — their red `contract` checks are **stale**, not
   real. Each branch is based on 2026-10-16/17 and its last run is from the same period (up to 47 days ago);
   the validator failure those runs show (`unknown event type None: coordination/events/2026/10/16/...-claim.json`)
   no longer exists on current main. I merged each PR head into current `origin/main` locally:
   - `#44` → merge clean; `validate` → `{"events": 426, "sessions": 61, "summaries": 27, "valid": true}`,
     `compile` → `{"active": 34, "collisions": 0, "stale": 33, "terminal": 28}`, 33 coordination tests OK,
     23 mission-compiler tests OK.
   - `#43` → clean; `427 events`, same compile, all tests OK.
   - `#42` → clean; `428 events`, `{"active": 33, …}`, all tests OK.
   - `#41` → clean; `425 events`, same compile, all tests OK.
   They are green-on-merge. The only thing between them and `main` is a **re-run of `coordination-fabric`
   on the merge ref**, which is a PR write action this session was not allowed to make:
   ```
   gh pr merge 44 --repo reppiks490/icarus-owner-actions --squash --auto   # queues once checks pass; or
   gh workflow run coordination-fabric.yml --repo reppiks490/icarus-owner-actions -f pr=44   # then merge by hand
   ```
   If you do not want to re-run CI on four old branches, closing them costs nothing measured: each PR adds
   only coordination JSON records (`sessions/`, `events/`, `summaries/`), and the maintenance workflow rebuilds
   the board from what is on `main`.
3. **`cash-flow-#144`** — 24 days old, 4/4 green, merge clean, no conflict. It is the only green PR in
   `cash-flow-` among 194. Merge or close it; leaving it open keeps it in the stale bucket by definition.
   ```
   gh pr view 144 --repo reppiks490/cash-flow- --json mergeable,mergeStateStatus,statusCheckRollup
   gh pr merge 144 --repo reppiks490/cash-flow- --squash
   ```
4. **`icarus-owner-actions#7`** — 56 days old, clean merge, and **no check-runs at all**: there is no
   signal to wait for. Inspect the diff, then merge or close.
   ```
   gh pr diff 7 --repo reppiks490/icarus-owner-actions
   ```

After those seven, the only work left is the five conflicting PRs (§3) and the 268 drafts (§5).

---

## 3. The five conflicts — exact files

Measured with `git merge-tree --write-tree --name-only origin/main refs/pull/<n>/head` in blobless clones, and
reproduced with a real local `git merge --no-commit`. None of these is a semantic disagreement; four are the
**append-only change log**, one is **generated files**.

| PR | conflicted files | what it is |
|---|---|---|
| `icarus-owner-actions#28` | `coordination/ACTIVE.md`, `coordination/index.json`, `coordination/collisions.json` | all three are **generated** by `python -m coordination_fabric compile`; the maintenance workflow rewrites them every 5 minutes |
| `more-instructions…#74` | `docs/BUILD_CHANGE_LOG.md` | append-only log; PR test files are green (3/3) |
| `more-instructions…#68` | `docs/BUILD_CHANGE_LOG.md` | append-only log; PR test files are green (5/5) |
| `more-instructions…#65` | `docs/BUILD_CHANGE_LOG.md`, `verse/sovereign/sovereign_arsenal_runtime.verse`, `verse/sovereign/sovereign_fusion_device.verse` | log + two Verse files rewritten by a later PR |
| `more-instructions…#62` | `docs/BUILD_CHANGE_LOG.md` | append-only log; 2 red `validate` runs are **stale** (see §4) |

**#28** — the conflict in generated files is not a decision: `main` regenerates them from
`coordination/events/**` and `coordination/sessions/**` alone. Either close #28 and let its new event/session
JSON land through a fresh commit, or rebase and take **either** side of the three generated files (the
compiler overwrites them). Note `validate` passes even on the conflicted tree: `{"events": 444, "sessions": 63,
"valid": true}`.

**#74 / #68 / #65 / #62** — the log is a "newest first" append list, so the fix is always the same: rebase
onto `origin/main`, and in `docs/BUILD_CHANGE_LOG.md` keep **both** the incoming entry and the entries that
arrived on `main`. The conflict region for #62 starts at line 66 of the merged file:
```
62-remain unverified.
63-
64-# Build change log
65-
66:<<<<<<< HEAD
67-## 2026-11-01 — Runtime Forge: eliminate stale native-character target effects
...
```
For **#65**, the two Verse files were later rewritten on `main` — rebase and take `main`'s version of
`sovereign_arsenal_runtime.verse` and `sovereign_fusion_device.verse` unless the PR's change is still wanted,
in which case re-apply it on top of `main`'s file by hand. Commands:
```
git clone https://github.com/reppiks490/more-instructions-for-sol-and-astra-effort-swapping.git && cd ...
gh pr checkout 74        # or 68, 65, 62
git rebase origin/main    # keep both entries in docs/BUILD_CHANGE_LOG.md
git push --force-with-lease
```
After a rebase, `python tools/validate_verse_static.py`, `python tools/migrate_session_services.py --check`
and `python tools/test_session_services.py` are the three steps of `verse-static-validation.yml`; all three
already pass on #62's own head, so the rebase does not need to touch code for that PR.

**`Icarus#485`** — still the only open PR in `Icarus` (1/1), so no other open PR can resolve it. It is a draft
*and* conflicting: merging its head `900c52ff` into `main` `9b960cc0` leaves `icarus_engine/dashboard.html` and
`icarus_engine/world-immersion.js` unmerged (`server.py` and `tests_engine/test_world_immersion.py` merge
cleanly). The tab-bar block in `dashboard.html` is a UI-intent decision — call it, then merge or close.

---

## 4. Measurement corrections — the "5 failing checks" bucket was wrong

The previous pass reported 5 PRs as "failing checks". Re-measured this pass:

- **owner-actions #44/#43/#42/#41**: green on merge (§2.2), red only because their last run is from
  2026-10-16/17 and the CI tree they ran against no longer exists. Their check names are all
  `contract (3.11)`, `contract (3.12)`, `contract (3.13)`.
- **more-instructions #62**: check names are `source-package` (skipped), `validate` ×3 (two `failure`, one
  `success`). On its own head `3314fe08` all three local steps pass (`VERSE STATIC VALIDATION PASSED`,
  `38 services; 0 files need migration`, 18 tests OK) and its only conflict is the log. The red is stale.
- **`Icarus-engine#292`** (the previously red Engine PR) **merged** at 02:04Z; its 6/12 `pytest` failures
  were resolved by the peer before merging.

So **zero non-draft PRs are red on their current merged state**. The old statement "5 failing checks" is
withdrawn. Use the `pr-census-20261203.json` classification, not the §9d table, as the current truth.

---

## 5. The 268 drafts — per repo, and what to do

| repo | drafts | draft age (days) |
|---|---|---|
| cash-flow- | 193 | 18–26 |
| umbra-sovereign-worlds | 40 | 4–9 |
| icarus-owner-actions | 18 | 35–46 |
| more-instructions-for-sol-and-astra-effort-swapping | 7 | 30–31 |
| Icarus-engine | 4 (#260, #209, #142, #141) | 37–52 |
| builds | 2 | 9 |
| ideas-reality | 2 | 52–59 |
| Icarus | 1 (#485, also conflicting) | 0 |
| divine-providence | 1 (#61) | 37 |

Drafts cannot merge without being marked ready, and marking ready is a PR state change. Two honest options:

1. **Triage by consensus, not by count.** Pick the ones that are near-finished — the Engine drafts are
   stacked (`#142 → #141` targets `claude/r01-fr1-code`, not `main`; `#260` targets `main`; `#209` targets
   `claude/r01-fr1-code`) and the status-check, never mark them ready blind:
   ```
   gh pr view 260 --repo reppiks490/Icarus-engine --json mergeable,isDraft,files
   ```
2. **Leave them as an archive.** 268 drafts across nine repos is not a merge queue; it is a design decision
   about which lines of work are still alive. The maintenance workflow does not depend on any of them.

Marking all 268 ready would need ~600 REST calls (list + one call per PR); it is outside this session's
limits and is not a fix.

---

## 6. What stays a measured negative

- **Neither Engine `FAILING` gate row can be cleared by a PR.** Re-checked against the current 280: no Engine
  PR diff contains `databento_sweep_inventory`, `databento_depth_sweep`, `depth_research_context`,
  `CL_DATABENTO_ROOTS` or `cap_usd`. The lane is unfunded (`CAP_REACHED`, `bought: []`, 22 missing paid
  days); the owner action is **fund or raise the primary Databento cap**, then dispatch `cl-depth-sweep`. Do not
  re-run the title scan unless an Engine PR touches `tools/data_sentinel.py` — that file is not touched by
  #293 either.
- **`Icarus#485`** cannot be resolved by another PR (it is Icarus's only open PR).
- **No default branch is broken.** Every non-draft failure lives on its own PR branch. So there was no new
  defect to fix in this pass, and none was manufactured.

---

## 7. Engine's fix artifact — where it is and is not

`6f23eb5f` does **not** exist in `reppiks490/Icarus-engine` (git refuses it as "not our ref"). The data-sentinel
fix is a commit on this coordination branch in **`reppiks490/Icarus`**, with the receipt at
`coordination/engine-fix/ENGINE_FIX_RECEIPT_20261203.md` and the restore-proven bundle. Engine's `main` moved
from `3abe9f08` to `41b52e9e` during this pass without that fix; landing it in Engine is still the
**`contents:write`** owner action, unchanged. The fix is not re-touched here.

---

## 8. Exact reproduction kit (all read-only, no creds)

```
# census without API quota (page payloads, 25 per page)
curl -s https://github.com/reppiks490/<repo>/pulls?page=1 | grep -o '"openCount":[0-9]*'

# conflict state measured by git, in blobless clones
git clone --filter=blob:none --no-checkout https://github.com/reppiks490/<repo>.git mt_<repo> && cd mt_<repo>
git fetch origin main '+refs/pull/<n>/head:refs/heads/pr<n>'
git merge-tree --write-tree --name-only origin/main pr<n>     # exit 0 = clean, 1 = conflict

# merged-state reproduction of the owner-actions contract job
git checkout -f -q origin/main && git merge --no-commit --no-ff pr44
python -m coordination_fabric validate && python -m coordination_fabric compile
python -m unittest discover -s tests -p 'test_coordination*.py' -v
python -m unittest tests.test_mission_compiler -v

# more-instructions verse-static-validation job
python tools/validate_verse_static.py
python tools/migrate_session_services.py --check
python tools/test_session_services.py
```
Local Python is 3.12.3; `pytest` is not installed in this workspace, so the Engine suite was not re-run
locally this pass (the check-runs already show 12/12 green on #293).

---

## 9. Limits and timestamps

- Census at 02:45Z. Everything before 02:45Z in the matrix/handoff has an older total (283, 282) — a PR count
  is only valid with its timestamp.
- API: the unauthenticated budget reset at 02:25Z (60 core calls); this pass used ~26 on branch refs, check
  names, vanished-PR states and four conflict states. No credentialed call, no GraphQL.
- Draft PRs were not individually merge-checked (268 calls); their draft blocker is decisive.
- `gh` was not used at all: every command above is read-only and local or unauthenticated.
- `execution_authorized=false` throughout. Nothing merged, marked ready, closed, re-run or commented.

---

## 10. Addendum 03:05Z — the peer consumed the ready work, and #485's conflict is gone

The bus moved again within twenty minutes. Re-measured **279** open PRs (was 280 at 02:45Z):

- **`Icarus-engine#293` merged.** Engine `main` is now `476c6679`, exactly #293's head. Engine has **4**
  open PRs, and **all four are drafts** (#260, #209, #142, #141). The one ready PR of this sweep is gone —
  merged by the peer before this session could act, which is the correct outcome for the bus.
- **`Icarus#485` no longer conflicts.** Its head changed to `3a24eebc` (branch
  `codex/icarus-cloud-readiness-20261026`) and against `main` `200fbeb2` the merge is **clean**
  (`git merge-tree --write-tree` exits 0). It is still a **draft**, and its check list now has 29 success,
  1 skipped and one failing name (`engine-windows`, plus a duplicate entry from a re-run) — so the
  "conflicts in `dashboard.html` / `world-immersion.js`" statement in §3 and §9d is **no longer true**.
  Re-measure before acting on it.
- **Icarus `main` advanced** `9b960cc0 → 200fbeb2`.

So the partition is now: **268 draft + 4 stale-red (owner-actions) + 5 conflicting + 1 stale-mergeable
(#144) + 1 no-checks (#7) + 0 ready = 279**.

The order in §2 changes accordingly: **#293 is done**; start with `cash-flow-#144`, then
`icarus-owner-actions#7`, then the four owner-actions stale reds (§2.2), then the conflicts (§3), then the
draft triage decision (§5). The two Engine gate rows still cannot be cleared by a PR — fund the primary
Databento cap.

A PR count in this federation is valid only with its timestamp, and this file now has three:
**283 at 02:15Z → 280 at 02:45Z → 279 at 03:05Z**.
