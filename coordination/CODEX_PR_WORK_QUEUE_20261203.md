# Codex work queue — every open PR measured on both axes

**Taken:** 2026-12-03 04:10Z. **Data:** `coordination/pr-census-20261203.json` (schema v3) — one record per
open PR with branch, base, head, **merge status**, **conflict files**, **check verdict** and the evidence for
it. **279 open PRs, 0 unmeasured on either axis.**

**Drift since the 03:50Z census: none.** The live re-count is the same 279 PRs, with no head change and no
draft/default change. Only one thing moved in the federation: the peer's bus keeps merging outside this queue.

Method: merge status by `git merge-tree --write-tree --name-only` against each repo's current `main` in
blobless clones; check state by repo-level `pull_request` Actions runs keyed on head SHA (paged, with the
`X-RateLimit-Reset` header read), 21 per-commit `check-runs` calls for heads outside the window, and rendered
HTML for two zero-run proofs; red verdicts by re-running the failing workflow on the merged scratch tree, plus
a main-alone control run. No credentialed call, no `gh`, no PR write.

---

## 1. The two distributions

**Merge (279):** clean **238**, conflict **41**.

**Checks (279):** green **251**, stale-red **15**, reproducing-red **8**, no-checks **4**, runner-specific
red **1**.

**Both axes together (279):**

| | green | stale-red | reproducing-red | no-checks | runner-specific |
|---|---|---|---|---|---|
| clean merge | **213** | 13 | **8** | 3 | 1 |
| conflicting | 38 | 2 | 0 | 1 | 0 |

**Ready: 0.** No non-draft PR is clean + green + fresh.

## 2. Per repo (open / clean / conflict / green / red / no-checks)

| repo | open | clean | conflict | green | stale-red | reproducing-red | no-checks | runner |
|---|---|---|---|---|---|---|---|---|
| cash-flow- | 194 | 172 | 22 | 185 | 1 | **8** | 0 | 0 |
| umbra-sovereign-worlds | 40 | 39 | 1 | 39 | 0 | 0 | 1 | 0 |
| icarus-owner-actions | 24 | 13 | 11 | 10 | **13** | 0 | 1 | 0 |
| more-instructions… | 11 | 4 | 7 | 10 | 1 | 0 | 0 | 0 |
| Icarus-engine | 4 | 4 | 0 | 4 | 0 | 0 | 0 | 0 |
| builds | 2 | 2 | 0 | 2 | 0 | 0 | 0 | 0 |
| ideas-reality | 2 | 2 | 0 | 0 | 0 | 0 | 2 | 0 |
| Icarus | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 1 (#485) |
| divine-providence | 1 | 1 | 0 | 1 | 0 | 0 | 0 | 0 |
| **total** | **279** | **238** | **41** | **251** | **15** | **8** | **4** | **1** |

## 3. The red PRs, with the verdict that actually decides them

**Eight reproduce and would break `main` — these are the only true merge blockers.** `cash-flow-`
#250, #255, #265, #270, #271, #272, #279, #280: `main` alone is green (`284 tests … OK`), but merging the
PR fails. #250's failures are named:
`backend.test_gate_main_contract.GateMainContractTests.test_first_timeout_returns_two_and_stops`,
`test_nonzero_exit_stops_before_next_command`, `test_spawn_failure_fails_closed`,
`test_success_runs_all_discovered_commands_with_bounded_timeout`; #280 also errors
`backend.test_gate_recursive_discovery.RecursiveDiscoveryContracts.test_symlinked_file_and_directory_are_not_followed`.
Close or fix these; they must not be marked ready.

**Fifteen reds are stale and pass on their merged tree** — the red is a pre-move result:
- `icarus-owner-actions` contract: #44, #43, #42, #41, #46, #28 (merged tree: validate 425–428 events valid,
  compile OK, 33 coordination + 23 mission tests OK; #28 conflicts only in generated files).
- `icarus-owner-actions` coordination-fabric: #72, #73, #83, #84, #85, #86, #87 (merged tree: validate valid,
  compile OK, coordination tests OK).
- `cash-flow-#131` (merged tree: unittest discover OK, `node --check` OK, `node --test` OK).
- `more-instructions #62` (validators pass on head and merged tree; the two red workflows are from
  2026-11-02).

**One red is runner-specific:** `Icarus#485` — workflow `tests`, a step is marked **"This step timed out"**;
anonymous job logs return **HTTP 403**. Reproducing it needs the browser/Chromium runner with its full
timeout, not a logic assertion.

**Four have no checks at all, proven rather than assumed:** `icarus-owner-actions#7`, `umbra#13`,
`ideas-reality#3` (`check-runs total_count = 0`), `ideas-reality#2` (rendered checks page: "There are no
checks for this commit"). Note `builds#5/#6` *do* have one green run each — they are green, not no-checks.

## 4. The 41 conflicts, unchanged in family but now paired with check state

| family | PRs | files | check state |
|---|---|---|---|
| cash-flow product tree | 22: #28, 29, 31, 34, 38, 42, 46, 50, 54, 60, 61, 67, 68, 69, 71, 79, 91, 97, 101, 122, 129, 135 | `products/revenue_recovery/**` | all green |
| coordination generated files | 11: owner-actions #28, 71, 74–81, 88 | `coordination/ACTIVE.md`, `index.json`, `collisions.json`, licensing summary | all green |
| AEONFALL append-only log | 7: more-instructions #62, 65, 68, 74, 92, 97, 102 | `docs/BUILD_CHANGE_LOG.md` (#65 + two `verse/sovereign` files) | 5 green, 2 stale-red |
| umbra CI | 1: #13 | `.github/workflows/unit.yml` | no-checks |

Conflict + red: owner #28 (red stale) and more #62 (red stale). Everything else conflicting is green.

## 5. Action order, reordered against the true verdicts

1. **Close or fix the eight reproducing-red `cash-flow-` PRs** (#250, #255, #265, #270, #271, #272, #279,
   #280). They are the only PRs whose merge is proven to break `main`.
2. **Merge the clean, green non-draft PRs:** `cash-flow-#144` (24 d, 4/4 green, clean) and
   `icarus-owner-actions#7` (clean, no checks — inspect the diff first). Then the four owner-actions
   `contract` reds (#44/#43/#42/#41) after a check re-run.
3. **Close or rebase the 11 conflicting owner-actions PRs**: generated `coordination/*` only; the
   maintenance workflow rebuilds the board from `coordination/events/**` and `sessions/**`. Never hand-edit
   the generated files.
4. **Rebase the 7 conflicting more-instructions PRs** into `docs/BUILD_CHANGE_LOG.md` keeping both entries
   (#65 also takes `main`'s verse files unless the change is still wanted).
5. **Rebase the 22 conflicting cash-flow PRs** — same product, add/add duplicates; keep only the intended
   line of work.
6. **Triage the 4 no-checks PRs** (#7, umbra #13, ideas #2/#3): no signal exists, so the decision is a
   code review, not a CI wait.
7. **The 213 clean + green drafts** are the mark-ready decision: they would merge cleanly today, blocked
   only by draft status. Mark ready only the ones with live intent.
8. **Icarus#485** stays open with a known timeout; reproducing needs the browser runner.
9. **Engine gate rows** still cannot be cleared by a PR; fund the primary Databento cap. The data-sentinel
   fix `6f23eb5f` still needs `contents:write` on Engine.

## 6. What this pass proves and what it does not

Proves: the full population on both axes, drift-free against 03:50Z; 36 draft conflicts were hidden before;
the cash-flow reds are real merge breakers (main alone green); the owner-actions and #62 reds are stale; the
no-checks set is exactly four and each is proven by a zero count or a rendered "no checks" page; the Engine
suite (641 tests) runs green locally.

Does not prove: the exact step text inside `Icarus#485`'s timed-out job (logs 403 anonymously), and the
per-job detail behind the 8 reproducing cash-flow PRs beyond the named failing tests above.

## 7. Timestamps

| time | open PRs | checks measured |
|---|---|---|
| 02:15 | 283 | — |
| 02:45 | 280 | — |
| 03:05 | 279 | — |
| 03:50 | 279 | merge only |
| **04:10** | **279** | **all four verdicts** |
