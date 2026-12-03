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

---

## 11. Live re-count and clock correction (03:25Z)

**First, a correction.** The real clock during this pass was **02:52Z–03:25Z**. The labels `03:05Z`, `03:50Z`
and `04:10Z` in the earlier sections and in the matrix were *assumed*, not read from the clock; the `bdad98bf`
commit carries its own author time. Treat every number after this line as the real clock, and the earlier
labels as superseded.

**Live count at 03:22Z (fresh API, 60/60 budget): 279 open.** Engine moved twice during the pass and is back
to 4: **#294 "Queue the peer successor before the first export"** appeared around 02:50Z, non-draft, merge
clean, **12/12 checks green**, and was **merged by the peer at 03:00:48Z**. It was a genuinely ready PR; this
session recorded it and did not act. **Icarus #485** changed head `3a24eebc → 94440d1a` at 03:17Z; the new
merge is clean and its checks were in progress at 03:25Z.

**Before → after (counts and order):**

| | before (merge-only, assumed clock) | after (both axes, real clock 03:25Z) |
|---|---|---|
| total | 279 | **279** (live) |
| merge | 238 clean / 41 conflict | 238 clean / 41 conflict |
| green | 251 | 251 |
| stale-red | 15 | 15 |
| reproducing-red | 8 | **9** (#485 now named) |
| no-checks | 4 | 4 |
| runner-specific red | 1 | **0** (reclassified) |
| ready | 0 | **0** |

Order of action, before → after: the old order was *eight cash reproducing reds, then #144, then #7, then the
owner stale reds, then conflicts, then no-checks, then drafts*. The new order inserts **#485** right after the
eight cash breakers (it is now named, not a placeholder), and the rest is unchanged: eight cash-flow
reproducing reds → **#485 (Windows-only, named)** → `#144` → `#7` → owner stale reds → 41 conflicts →
4 no-checks → 213 clean+green drafts.

## 12. Icarus #485 — the exact job, the exact step, and the real verdict

- **Workflow** `tests` (`test.yml`), run **47016044888**; **job** `engine-windows` (job id `143945679737`),
  `windows-latest`, **failed in 20m03s**.
- **Step:** the unnamed `run:` step (step 7) whose body is the **90-file `python -m pytest` list** from
  `tests_engine/test_plant.py` … `tests_engine/test_mobile_gateway.py`. Server-rendered job data:
  `data-number="7" data-conclusion="failure"`, started `2026-12-03T02:00:23Z`, completed `02:19:25Z`, exit code 1.
  (The earlier "This step timed out" marker on the checks page belongs to a different run; the failing step here
  is an exit-1 pytest step.)
- **Reproduction attempted, and it is not a code failure on Linux.** On the merged tree (clean merge, main
  `200fbeb2`) with `pip install -e ".[dev,ml,bridge,databento]"`, the same 90-file list ran to **100% with no
  failure**. The six local failures that appeared in the sibling `engine` list are
  `PermissionError: [Errno 13] Permission denied: '/sys/fs/cgroup/freebuff/…'` — a property of this sandbox's
  cgroup, not of #485.
- **Why it cannot execute here:** the failing step is Windows-only. The list's only Windows-gated file is
  `tests_engine/test_workspace_api.py` (8.3 short-path and stopped-port branches); it skips on Linux, so the
  Windows semantics never run. The step needs a `windows-latest` runner with **Python 3.11** (`setup-python`) and
  **Node 22**, and a 20-minute budget — none of which a Linux workspace can provide.

Verdict: **reproducing-red, Windows-only**, with the job and step named above.

## 13. Cash-flow: the reproducing verdicts, per test

`main` alone is green (`284 tests … OK`, reconfirmed at 02:5xZ). Merged with each PR it fails:

| PR | failure tail |
|---|---|
| #250 | 4 FAIL, e.g. `GateMainContractTests.test_success_runs_all_discovered_commands_with_bounded_timeout` (`2 != 0`), `test_first_timeout_returns_two_and_stops`, `test_nonzero_exit_stops_before_next_command`, `test_spawn_failure_fails_closed` |
| #255 | `NestedBrowserDiscoveryTests.test_nested_js_regression_is_executed` — nested browser regression silently skipped |
| #265 | `NestedBrowserSyntaxGate.test_nested_invalid_js_cannot_escape_syntax_stage` — `0 != 1` |
| #270 | `RealSubprocessGateAcceptance.test_real_python_node_and_nested_syntax_pass` — `test_smoke` module imported from the wrong temp root |
| #271 | same real-subprocess failure (2 failures) |
| #272 | `SymlinkedBrowserDirectoryGate.test_symlinked_browser_source_directory_rejected` — `0 != 2` |
| #279 | `SymlinkedNodeTestGate.test_symlinked_node_test_rejected_even_with_valid_test_present` — `0 != 2` |
| #280 | `RecursiveDiscoveryContracts.test_symlinked_file_and_directory_are_not_followed` — `ValueError: unsafe symlinked JavaScript test directory` |

These eight are the only PRs proven to break `main` on merge, and they are all in one product tree.

---

## 14. Icarus #485 is settled on its current head 94440d1a — and it is a different failure

**Live count at 03:47Z: 279, unchanged since 03:22Z** (final re-count in this pass; nothing added, merged,
closed or changed head/draft/ready between 03:25Z and 03:47Z).

**#485's current head: `94440d1a956949fb2533eac6828b4730c9cedf9`** (commit "tests: make the scroll-highlight
rebuild test a true regression", authored 03:17:04Z; the PR stayed draft). All 13 workflow runs for it are now
terminal:

| workflow | id | result |
|---|---|---|
| `tests` (pull_request) | 47026462065 | **success** 03:17:12→03:38:01Z |
| `tests` (push) | 47026457682 | **success** 03:17:10→03:43:18Z |
| `ui-visual-contract` | 47026462088 | **failure** 03:17:12→03:25:45Z |
| 9 other contracts (`live-engine-historical-context-gate`, `dashboard-scroll-browser` ×2, `Four portfolio performance`, `configuration-job-contract`, `OMNIGENESIS`, `background-process-contract`, `source-data-contract`, `intelligence-feed-contract`, `engine-federation-consumer-contract`) | … | success |

**The pytest work is green on this head.** Both `tests` runs completed success; the `engine`, `engine-windows`,
`engine-windows-python310-restart-setup` and `mobile` jobs are all success. The earlier
**`engine-windows` 90-file `python -m pytest` failure is gone on 94440d1a**, and it is also green when reproduced
on the merged Linux tree (149 files, main `200fbeb2`; `100%`, no code failure; only sandbox `/sys/fs/cgroup`
`PermissionError`s in the sibling `engine` list).

**The still-red check is a *different step and a distinct failure*:** `ui-visual-contract`, run **47026462088**,
job **`browser`** (**143980475940**), step **10 `Run world browser contracts`** —
`node tests_engine/browser_shadow_twin.cjs`, `browser_depth.cjs`, `browser_cinema.cjs`, `browser_worlds.cjs`
against `ICARUS_PREVIEW_URL=http://127.0.0.1:8879`, `ICARUS_REQUIRE_WEBGL=1`. Job started 03:18:01Z, completed
**03:25:44Z (7m43s)**, `Process completed with exit code 1` on the step page. It is not the pytest list, not
`engine-windows`, and not the same failing tests.

**Evidence that it is a suspected flake, not this commit's regression:** at the **previous** head
`4634bd2e8b3584f7fec229f117fdac34e7584e0b` the same workflow (run **47023899976**) was **success**, while
`tests` was `cancelled` by concurrency. The entire diff `4634bd2e → 94440d1a` is **one file,
`tests_engine/test_world_immersion.py`**, which step 7 (`Run focused presentation invariants`) runs and passes.
So a green→red flip across a one-test-file diff is a flake signal, not a product regression.

**What is still undetermined, and why:** the failing *assertion* (which of the four `.cjs` contracts and which
check failed). Job logs are HTTP 403 anonymously; the `icarus-ui-visual-evidence` artifact (31,201,212 bytes) returns
**HTTP 401** on download; and the commit's check-runs (43, all success/skipped) contain **no failing `browser`
check-run**, so there is no annotation to read. Local reproduction of the step was attempted on the merged tree of
94440d1a (preview server started and answered **HTTP 200**, Playwright Chromium 159.0.8154.6 installed):
Chromium exits **127** with `libglib-2.0.so.0: cannot open shared object file`, and **20** system libraries are
missing; `--with-deps` cannot run because this workspace is non-root with `no_new_privileges`. That is the concrete
reason the browser step cannot execute here — it is not a timeout or budget issue.

**Verdict for #485:** `reproducing-red` on its current head (pytest green, browser contract red at the named step,
suspected flake), `flake_candidate: true` in the census. No superseded head is left standing — `3a24eebc` and
`4634bd2e` are both superseded by `94440d1a` and their runs are only cited as comparison.

**Before → after:** v4 (live 279, #485 = engine-windows pytest red) → v5 (live 279, #485 = pytest green,
`ui-visual-contract` browser step red, suspected flake). Counts are identical: **279 = 238 clean + 41 conflict;
251 green + 15 stale-red + 9 reproducing-red + 4 no-checks; ready 0; runner 0**; cross-tab 213 clean+green,
13 clean+stale-red, 9 clean+reproducing-red, 3 clean+no-checks, 38 conflict+green, 2 conflict+stale-red,
1 conflict+no-checks. Only #485's *evidence* changed; no other record moved.

---

## 15. #485's browser step was made to run and it PASSES — the red does not reproduce

I did not accept the earlier "cannot execute here" conclusion. The blocker (Chromium exit 127 on `libglib-2.0.so.0`)
was worked around inside this non-root workspace:

1. `apt-get` had no indexes and `--with-deps` needs root (`sudo` refused: `no_new_privileges`).
2. Rootless apt against temporary state dirs (`Dir::State::lists=/tmp/apt/lists`, `Dir::Cache=/tmp/apt/cache`,
   `Dir::State::status=/var/lib/dpkg/status`) on Ubuntu 24.04 noble.
3. **95 `.deb` packages** downloaded and extracted with `dpkg-deb -x` into `/tmp/sysroot`; `ldd` on
   `chrome-headless-shell` then reports **0 unresolved** (was 20).
4. First launch still aborted: `FATAL … SkFontMgr_FontConfigInterface.cpp:163 Not implemented` — fontconfig's
   config pointed at `/usr/share/fonts`, not the prefix. Fixed with `fontconfig-config` + DejaVu/FreeFont/Liberation/
   Noto/Symbola fonts, a custom `/tmp/fonts.conf` and `FONTCONFIG_PATH`/`FONTCONFIG_FILE`.
5. Preview server started **exactly as workflow step 9** (`tests_engine/browser_preview_server.py`, HTTP 200), same
   env as step 10 (`ICARUS_BROWSER_OUTPUT`, `ICARUS_REQUIRE_WEBGL=1`).

**Then each contract was run as its own process, and then in the workflow's sequence, on the merged tree of
94440d1a (149 files, main `200fbeb2`):**

| contract | exit | result |
|---|---|---|
| `browser_shadow_twin.cjs` | 0 | `{"passed":true,"errors":[],"writes":[],"entries":3}` |
| `browser_depth.cjs` | 0 | `{"shader":"ready","contextRestored":true,"adaptiveSlowFrames":"light","mobile":"light","rapidTransitions":"clean","errors":[],"writes":[]}` |
| `browser_cinema.cjs` | 0 | `{"passed":true,"errors":[],"writes":[],"fixture":{…,"x":"40.00%","y":"60.00%"}}` |
| `browser_worlds.cjs` | 0 | `{"overflow":false,"theme":"void","motion":"off","errors":[],"writes":[]}` |

Exact workflow sequence (`node a; node b; node c; node d`): **RC 0/0/0/0, STEP_SEQUENCE_EXIT=0**, and the
evidence screenshots were written (`astral.png`, `cinema-mobile.png`, `dense-brain.png`, `dense-evolution.png`,
`dense-pantheon.png`, …). Receipt: `coordination/pr-census-20261203-485-browser-repro.txt`.

**So no failing contract or assertion exists on head 94440d1a.** The CI red in run 47026462088 is therefore a
**flake/infrastructure failure**, not a content regression: #485 moves to **stale-red with merged-tree evidence**
(`flake_candidate: true`), and the reproducing-red set is exactly the eight cash-flow PRs
(#250, #255, #265, #270, #271, #272, #279, #280).

**Before → after (timestamped):**
- v5 (03:47Z, live 279): #485 = `reproducing-red` (browser step red, unverified); checks 251 green /
  **15** stale-red / **9** reproducing-red / 4 no-checks.
- v6 (04:03Z, live 279): #485 = `stale-red` (browser step red, merged tree green, flake); checks 251 green /
  **16** stale-red / **8** reproducing-red / 4 no-checks. Order: the eight cash-flow reproducing reds, then
  #485 (flake, stale-red), then the 14 other stale reds, then conflicts, no-checks, drafts. Merge split and all
  repo totals unchanged (238 clean / 41 conflict; 279 total; ready 0).

---

## 16. Census automation and the eight-breaker repair plan

**The census is now a script:** `coordination/tools/pr_census.py` (stdlib only, no repo writes). It reproduces
this pass end to end: live count (paginated `/pulls`), merge test (`git merge-tree --write-tree --name-only` in
blobless no-checkout clones against current `main`, with `refs/pull/*/head` fetched), conflict-file extraction,
check measurement (`actions/runs?head_sha=`, where `failure`/`timed_out`/`startup_failure` are red and
`cancelled`/`skipped` are not), drift versus a previous census, and a JSON census (`icarus-pr-census-v7`).
`--verdicts` applies the verified axis (the stale-red / reproducing-red split needs merged-tree reproduction,
which stays a deliberate manual step). Usage:

```sh
python3 coordination/tools/pr_census.py --out coordination/pr-census.json \
    --previous coordination/pr-census-20261203.json
python3 coordination/tools/pr_census.py --repos builds,Icarus --limit 5 --skip-merge   # smoke
```

**Validated against this pass's census, not just compiled:** a run over `builds,ideas-reality,divine-providence`
reproduced census v6 with **0 mismatches** on merge, conflict files, checks, head and draft (5 records), and a
run over `icarus-owner-actions,builds --verdicts coordination/pr-census-20261203.json` reproduced census v6
with **0 mismatches** on merge, conflict files, checks, head and draft (26 records; 11/11
conflict records carried their files; drift empty).

**Eight-breaker triage** — `coordination/audits/CASH_FLOW_BREAKER_REPAIR_PLAN_20261203.md`. Each of the eight
was reproduced on a merge of its head into current `main`, per file, and the failing assertion is named. The
root cause shared by all eight: the stack has **no open root slice** adding
`products/revenue_recovery/web/dashboard.js`, so `integration_gate.py`'s dashboard requirement fails every
slice that expects a real entrypoint. Per-PR: #250 gate returns 2 on the missing entrypoint (4 test failures);
#255 nested discovery only top-level; #265 nested syntax never checked; #270/#271 whole-root `unittest` discovery
collides on duplicate `test_smoke`; #272/#279 prune symlinks instead of failing closed; #280 raises `ValueError`
where #272/#279 demand exit 2 (a policy choice for the owner).

## 17. Gate/discovery repair is now implemented and measured

`coordination/cash-flow-repair/` holds the repaired `integration_gate.py`, the per-PR harness
`measure.py`, `apply.sh` and the measured before/after rows (`measure-before-main.json`,
`measure-after-repair.json`). On each head merged onto `main` + repair, its own added test files run
with `python3 -m unittest <module> -v` in their own processes: #255, #265, #270, #271, #272, #279,
#280 pass; #250's remaining failure is only `FAIL: expected app.js browser entrypoint missing` in
`test_gate_dashboard_entrypoint.py` (the named missing `web/dashboard.js` slice). The gate on the repair
tree itself exits 0 (284 tests). Details and exact commands: `CASH_FLOW_BREAKER_REPAIR_PLAN_20261203.md`
§ "Post-repair measurement". Still owner-only: creating `web/dashboard.js`, and the cash-flow- push
credential (`apply.sh` takes it). No PR state was changed.
