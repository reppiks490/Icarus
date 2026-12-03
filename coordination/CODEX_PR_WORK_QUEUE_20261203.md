# Codex work queue — every open PR in the federation, merge-measured

**Taken:** 2026-12-03 03:50Z. **Data:** `coordination/pr-census-20261203.json` (schema v2) — one record
per open PR with branch, base, head, age, **merge status**, **conflict files**, and classification.
**Status:** 279 open PRs, **0 unmeasured**.

Method: each PR head was merged into *that repository's current `main`* in a blobless `--no-checkout`
clone, with `git merge-tree --write-tree --name-only`. No checkout of the PR, no branch created, no push.
Conflict files are parsed from the tool's `CONFLICT … Merge conflict in <path>` lines. API used only to
list open PRs and branch refs and read 11 check-run sets; the rest is git, locally.

This session made **no PR change**: no merge, mark-ready, close, check re-run, comment, or `gh` mutation.
The standing rules (`execution_authorized=false`) are unchanged.

---

## 1. The headline: the drafts were hiding 36 conflicts

| | count |
|---|---|
| open PRs, all repos | **279** |
| **merge clean** against current main | **238** |
| **conflict** against current main | **41** |
| unmeasured | **0** |
| clean, non-draft | 6 |
| conflict, non-draft | 5 |
| clean, draft | **232** |
| conflict, draft | **36** |
| ready (clean + all checks green + < 7 d) | **0** |

The last pass reported 5 conflicting PRs; that was true only of the non-draft eleven. **36 of the 268 drafts
also conflict**, so the real conflict count is **41**. That is the hole this pass was asked to close, and it is
now measured rather than inferred.

## 2. Per repository

| repo | open | draft | clean | conflict | conflict share |
|---|---|---|---|---|---|
| cash-flow- | 194 | 193 | 172 | **22** | 11% |
| umbra-sovereign-worlds | 40 | 40 | 39 | **1** | 2.5% |
| icarus-owner-actions | 24 | 18 | 13 | **11** | 46% |
| more-instructions-for-sol-and-astra-effort-swapping | 11 | 7 | 4 | **7** | 64% |
| Icarus-engine | 4 | 4 | 4 | 0 | 0% |
| builds | 2 | 2 | 2 | 0 | 0% |
| ideas-reality | 2 | 2 | 2 | 0 | 0% |
| Icarus | 1 | 1 (#485) | 1 | 0 | 0% |
| divine-providence | 1 | 1 (#61) | 1 | 0 | 0% |
| **total** | **279** | **268** | **238** | **41** | 15% |

`Icarus-engine`'s four drafts (#141, #142, #209, #260) **all merge cleanly** — the earlier conflict result
for them was a stale-main artefact; re-measured against current `main` they are clean.

## 3. The 41 conflicts, by file family

The conflicts cluster into five families, and the fix for each is mechanical:

| family | PRs | files |
|---|---|---|
| **cash-flow product tree** | 22: #28, 29, 31, 34, 38, 42, 46, 50, 54, 60, 61, 67, 68, 69, 71, 79, 91, 97, 101, 122, 129, 135 | `products/revenue_recovery/**` — mostly `backend/app.py`, `web/app.js`, `PROJECT_LEDGER.md`, `ARCHITECTURE.md`, `README.md`, `commercial/scenario_calculator.py`, plus add/add test files |
| **coordination generated files** | 11: icarus-owner-actions #28, 71, 74, 75, 76, 77, 78, 79, 80, 81, 88 | `coordination/ACTIVE.md`, `coordination/index.json`, `coordination/collisions.json`, `coordination/summaries/codex-20261025-icarus-licensing.json` |
| **AEONFALL append-only log** | 7: more-instructions #62, 65, 68, 74, 92, 97, 102 | `docs/BUILD_CHANGE_LOG.md` (#65 also `verse/sovereign/sovereign_arsenal_runtime.verse`, `verse/sovereign/sovereign_fusion_device.verse`) |
| **umbra CI** | 1: umbra #13 | `.github/workflows/unit.yml` |
| **none** | — | Icarus-engine, Icarus, builds, ideas-reality, divine-providence: 0 conflicts |

Disposition:

- **cash-flow**: these are one product (`products/revenue_recovery`) built by parallel PRs that each added the
  same files. Rebase only the ones you intend to keep; the rest are duplicates by construction. The
  add/add conflicts mean two branches created the same file independently — the later one should be closed or
  rebased to keep `main`'s layout.
- **owner-actions**: all 11 conflicts are **generated** (`ACTIVE.md`, `index.json`, `collisions.json`,
  summary). `main`'s `coordination-maintenance` workflow regenerates them every 5 minutes from
  `coordination/events/**` and `coordination/sessions/**`; the PRs must not hand-edit them. Close or land the
  event/session JSON via a fresh commit and let the bot compile.
- **more-instructions**: `docs/BUILD_CHANGE_LOG.md` is an append-only "newest first" list — keep **both**
  entries. For #65, take `main`'s verse files unless the change is still wanted, then re-apply on top.

## 4. Action order for codex or a human owner

1. **Six clean non-draft PRs** (no code change needed):
   - `cash-flow-#144` — 24 d old, 4/4 green, clean merge. Merge or close.
   - `icarus-owner-actions#44/#43/#42/#41` — clean merge; **stale red `contract` (3.11/3.12/3.13)** from
     2026-10-16/17. I merged each into current `main` and ran the job: `validate` 425–428 events valid,
     `compile` OK, 33 coordination + 23 mission tests OK. Re-run the check, then merge.
   - `icarus-owner-actions#7` — 56 d, clean merge, **no checks at all**. Inspect the diff, merge or close.
2. **The five conflicting non-draft PRs** — owner-actions #28, more-instructions #62/#65/#68/#74 (see §3).
3. **232 clean drafts** — the triage decision, not a merge queue. They would merge cleanly today; they are
   blocked only by draft status. Mark ready only the ones you still intend, then the normal checks decide.
4. **The 36 conflicting drafts** — rebase before marking ready, using the file family in §3.
5. **The two Engine gate rows** still cannot be cleared by any PR: fund the primary Databento cap (owner
   action), then dispatch `cl-depth-sweep`. The Engine data-sentinel fix `6f23eb5f` still needs
   `contents:write` on `Icarus-engine`.

## 5. What the fresh census proves

- **No PR is ready.** Zero of the 279 are clean + green + fresh. The one ready PR of the previous pass
  (`Icarus-engine#293`) was merged by the peer at ~03:05Z.
- **The conflict surface is 8× larger than the sampled estimate** (41 vs 5). Drafts dominate it (36).
- **The draft backlog is not a merge queue.** 232 of 268 drafts merge cleanly, i.e. the backlog's blockers are
  policy (draft status) and authorship intent, not git.
- **The federation is coherent where it is generated.** All owner-actions conflicts are compiler output, not
  hand-written logic; fixing them by hand would be wrong.

## 6. Engine suite — the missing tool is installed and the answer is real

`pytest` was absent in the previous pass; this pass installed it in `/tmp/venv` (`pytest 9.2.0`) and ran the
Engine suite on a worktree of current `main` (`2ca3148d`):

- `pytest --collect-only tests_engine` → **641 tests collected**;
- `pytest tests_engine` → **green run to 100%, no failure lines**.

So the Engine suite is runnable locally and green on main. The four Engine draft PRs merge cleanly, so the
question for them is not conflicts but intent.

## 7. What could not be determined, and why

- **Check state for the 268 drafts** was not individually fetched (268 REST calls against a 60/hour budget).
  Their merge status *is* measured for all of them, and draft status is the decisive blocker regardless of
  checks.
- **`Icarus#485`'s single failing `engine-windows` check** was not reproduced here: it needs the Windows job,
  not the Linux worktree. Its merge is clean.
- **The owner-actions coordination bus could not be joined by this session**: publishing a session requires
  write access to `reppiks490/icarus-owner-actions`, which this session does not have (only `Icarus` is
  pushable). Read of the bus shows a live peer session `codebuff-20261203-blocker-sweep` reserving Engine's
  peer workflow and Icarus's `dashboard.html` / `world-immersion.js`; this pass touched **none** of those
  targets.

## 8. Reproduction kit

```
# one repo, all open PRs, real merge test
git init q && git remote add origin https://github.com/reppiks490/<repo>.git
git fetch --filter=blob:none origin main
git fetch --filter=blob:none origin '+refs/pull/*/head:refs/pr/*'
git merge-tree --write-tree --name-only origin/main refs/pr/<n>   # exit 0 clean, 1 conflict
# Engine suite, for real
python3 -m venv /tmp/venv && /tmp/venv/bin/pip install pytest
git worktree add --detach /tmp/engwt origin/main && /tmp/venv/bin/python -m pytest -q tests_engine
```

## 9. Timestamps (the bus moves)

| time (UTC) | open PRs | note |
|---|---|---|
| 02:15 | 283 | census by page payloads |
| 02:45 | 280 | Engine #293 opened, #137/#292 merged, #173/#167 closed |
| 03:05 | 279 | Engine #293 merged |
| **03:50** | **279** | this pass; every PR merge-measured, Engine `main` at `2ca3148d` |

A count is only valid with its timestamp. Before acting on any PR, re-measure.
