# Freebuff/Talos cross-repository campaign — handoff for the next agent (2026-12-03)

Everything below is committed and pushed on branch `freebuff/5c9b5e4115b40807a0a3b8c9` of
`reppiks490/Icarus`. Read this first, then the plan doc in §5; the per-repository evidence files are the
authority for their own claims.

## 1. What the campaign fixed in code

The bug: the dashboard and `/api/command-centers/<id>/status` read only the immutable published runner views,
and those advertise which timeframes the cached tape can rebuild (`cached_source_resolutions_minutes`,
`available_from_cache`). Replacing `Runner.subbars` without republishing left the old capabilities cached, so every
other backtest timeframe stayed disabled (`#btTf` options empty, `select_option('1')` timed out).

- **`55dad33064c9b476e456103b894b438210bca4`** — `Runner.subbars` is now a property backed by `_subbars`. Its
  setter takes the runner's existing `threading.RLock` (reentrant, so callers already holding it are fine) and calls
  `publish_read_views()`. Files: `icarus_engine/runtime.py`, `tests_engine/test_workspace_api.py`
  (`test_runner_subbars_change_republishes_status_capabilities`).
- **`726c460e`** — the earlier, narrower fix in the test helper `_job_tape` (lock + explicit republish). It still
  stands, but `_job_tape` can (and does) assign plainly now because the runner owns the invariant.
- Nothing else under `icarus_engine/` changed for this. In-place `append`/`clear` in the feed path were already
  followed by `publish_read_views()` at `runtime.py:990`.

The regression test sets `runner.subbars` directly, with no helper and no explicit publish, and reads the effect
only through HTTP `/api/command-centers/cc1/status` (patched from `[]` → 1m tape → all primary timeframes, then
5m tape → `[5]`). That is the guarantee: no caller can leave the status stale.

## 2. Main Icarus suite, at the tip itself

Designated command (from the plan doc, §4), run verbatim — no `-o addopts=`, no earlier commit substituted:

```
pytest tests_engine tests/test_provider_corpus_intake.py -q
```

| pushed tip | exit | counts |
|---|---|---|
| `d1f032de65e4f5802705ae100404943bb6716842` | 0 | 4422 passed + 111 subtests + 20 skipped, 0 failed |
| `e314dfd836d010bb1c0de564450b2a6ce754eb99` | 0 | 4422 passed + 111 subtests + 20 skipped, 0 failed |
| `7d61d1d3ebbfca7c7dd8b67cb811b3546bac634a` | 0 | 4422 passed + 111 subtests + 20 skipped, 0 failed |
| `cbfcaf240a458d6a52fc5e1cef7c45169327cc50` (final tip with records) | 0 | 4422 passed + 111 subtests + 20 skipped, 0 failed |

Each row is a fresh clone of that exact tip. **Trap:** the suite's session end truncates pytest's own summary
line in redirected output, so if you only capture stdout you see the progress dots and no counts and may wrongly
conclude something is missing. Counts above come from an identical second run with `--junitxml` in the same clone:
4553 entries, 0 failures, 0 errors, 20 skipped. All logs: `coordination/evidence/icarus-main-suite-at-swept-tips.txt`.

## 3. The 20 linked repositories, swept at their own heads

Every repository was cloned fresh at its current head and run with the command the campaign plan designates for it.
Full table, with commands and counts: `coordination/audits/CASH_FLOW_BREAKER_REPAIR_PLAN_20261203.md` (section
"Cross-repository sweep at Icarus tip") and machine-readable `coordination/linked-repos-ci-commands-20261203.json`
(`sweep_against_icarus_tip`, 20 rows with `citation`/`evidence` fields). Aggregate:
`coordination/evidence/sweep-20261203-results.tsv`. One file per repository:
`coordination/evidence/sweep-20261203-<repo>.md`.

Green on the current tip (exit 0): `Icarus-engine` 1459 tests (junit) · `icarus-owner-actions` 35 tests +
`coordination_fabric validate` valid · `divine-providence` 176 (3 skipped) · `icarus-csv-evidence-lab` 17 ·
`aion-parallax-research` 24 · `daedalus-research-os` 59 · `icarus-causal-router` 50 ·
`more-instructions-…` 826 · `cash-flow-` 110 (11 skipped) + 284 + node gates · `builds` 22/0 + worker 200/200 ·
`umbra-sovereign-worlds` 31/0 · `stacks-on-stacks` 64 · `new` 467 passed/14 skipped ·
`all-of-the-build-…-9-26-2026` ALL V3 SMOKE CHECKS PASSED.

No repository code needed repair. Three first-pass failures were sweep-harness errors, not repo failures:

1. `Icarus-engine`: `-o addopts=` erased the repository's required `--import-mode=importlib`
   (`pyproject.toml [tool.pytest.ini_options]`), producing an import-file-mismatch on its two `test_metrics.py`
   (in `tests/` and `tests_engine/`). Run `pytest tests tests_engine -q` and let the repo config apply.
2. `divine-providence`: `ModuleNotFoundError: divine_providence` in a bare clone. Its CI
   (`.github/workflows/icarus-institution.yml:40`) runs `python -m pip install -e .` first.
3. `icarus-csv-evidence-lab`: `ModuleNotFoundError: csv_evidence`. Its CI
   (`.github/workflows/python-package-conda.yml:41-49`) installs the package (`pip install -e .`) before
   `compileall` + `unittest discover`.

## 4. The six "no declared executable surface" repositories — now cited, not assumed

- `csv-data-multi-chart-type` @`4585e1f` — 3 tracked files (`Csv indexes.zip`, `LICENSE.md`, `README.md`);
  census `2 *.md` + `1 *.zip`; no `.github/workflows`, no `pyproject.toml`/`setup.py`/`setup.cfg`/`package.json`/
  `Makefile`/`tox.ini`/`noxfile.py`; no test path. **Note the name:** the first sweep looked for
  `icarus-csv-data-multi-chart-type`, which does not exist; this is the correct repository name.
- `multi-level-csv` @`a441ec1` — 13 files (`9 *.zip` + `4 *.md`), no workflows/manifest/tests.
- `ideas-reality` @`de18f9e` — 326 files, all `246 *.md` + `80 *.json`, no source code; `README.md:34` mentions
  tests only as research policy.
- `big-contracts-tracker` @`0741679` — 3 files (`README.md`, `data/mega_awards_snapshot.md`,
  `schema/contract_record.json`), manual monthly data pull described in the README.
- `skills-scale-institutional-knowledge-using-copilot-spaces` @`464afc9` — **real gate.** The plain-shell check
  `2-step.yml:88-100` ("Check README links all process documents") was run at that head: **exit 1**, eight
  `::error::docs/README.md is missing a link to <doc>` lines, `docs/README.md` absent; the keyphrase check
  (`2-step.yml:79-85`, “project management”) also fails. This is an exercise grader whose starter state is
  intentionally incomplete; the graded path needs the exercise issue + `secrets.GITHUB_TOKEN` (`gh api
  …/commits/…/pulls`, `gh workflow enable/disable`, `GrantBirki/comment`). Do not repair it by writing
  `docs/README.md`: that pre-completes a learner exercise. Verdict: owner/platform-blocked.
- `skills-expand-your-team-with-copilot` @`d26eb91` — **no static gate.** All five workflows are event-scoped:
  `3-prepare-environment.yml:62` `tj-actions/changed-files`, `:67`/`:86` `actions/github-script` reading
  `changed_files`, `:122` `run: exit 1`; `1-assign.yml:143-144` `gh workflow enable/disable` with
  `GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}`; `0-test` files and no manifest. Verdict: owner/platform-blocked.

## 5. Records you must keep true

- Plan doc: `coordination/audits/CASH_FLOW_BREAKER_REPAIR_PLAN_20261203.md` (sweep table, ticked tips, repair
  history, archive `ALL V3 SMOKE CHECKS PASSED` text).
- Machine record: `coordination/linked-repos-ci-commands-20261203.json` (`sweep_against_icarus_tip`,
  `main_suite_at_pushed_tips`, `Icarus-repairs`).
- Evidence: `coordination/evidence/` — 20 `sweep-20261203-*.md`, `sweep-20261203-results.tsv`,
  `icarus-main-suite-at-swept-tips.txt`, earlier gate logs (`icarus-ci-install.txt`,
  `icarus-playwright-install.txt`, `icarus-browser-gate.txt`, `icarus-runner-subbars-*.txt`, …).
- Coordination bus (this repository): `coordination/bus-apply/bus/coordination/` — session
  `sessions/freebuff-20261203-talos-1.json`, plan note and handoff note under
  `events/2026/12/03/freebuff-20261203-talos-1/`.
- If you change anything, update the doc, the JSON and the matching artifact together — they are currently
  byte-identical with the pushed tip and a fresh reader compares them.

## 6. How to reproduce from scratch

```
git clone --branch freebuff/5c9b5e4115b40807a0a3b8c9 https://github.com/reppiks490/Icarus.git
cd Icarus
python -m venv /tmp/venv && /tmp/venv/bin/pip install -e '.[dev,ml,bridge,databento]' 'cryptography>=44,<47'
export TZ=UTC PYTHONPATH=<clone>
/tmp/venv/bin/python -m pytest tests_engine tests/test_provider_corpus_intake.py -q
```

- Browser jobs additionally need a rootless Chromium and libs (rootless here):
  `LD_LIBRARY_PATH=/tmp/sysroot/usr/lib/x86_64-linux-gnu:/tmp/sysroot/lib/x86_64-linux-gnu:/tmp/sysroot/usr/lib`,
  `FONTCONFIG_FILE=/tmp/fonts.conf`, `PLAYWRIGHT_BROWSERS_PATH=/tmp/pw`; the world-immersion gate is
  `ICARUS_REQUIRE_WORKSPACE_BROWSER=1 pytest tests_engine/test_world_immersion.py`.
- `playwright install --with-deps` fails with `sudo: The "no new privileges" flag is set`; `npm install playwright`
  + `npx playwright install chromium` fails to download Chromium 141 build v1194 (`Download failure, code=1`).
  Neither is repo-owned.
- Disk: the suite's pytest basetemps are about 800 MB each; the VM ran out at 9.8 GB (ENOSPC, exit 1) during one
  closing attempt. Pass `--basetemp=/tmp/bt-<name>` and clean `/tmp/pytest-of-*`, `/tmp/bt-*`, old clones.
- Use `-o addopts=` **only** for repositories whose addopts you do not need; for `Icarus-engine` it must not be
  used.

## 7. Still owner-blocked — do not retry, record instead

- `skills-scale-…` graded path and `skills-expand-…` workflow checks: GitHub exercise issue + `secrets.GITHUB_TOKEN`.
- Push credentials for `Icarus-engine` and `cash-flow-`; `divine` publish identity; `PRUNE`'s `RETENTION_DAYS`
  value on `icarus-owner-actions`; the `all-of-the-build-…` root runner; the Node Playwright image download;
  Windows-only jobs (`engine-windows*`); provider/network families (`tools.provider_*`, `cl_lab.feeds.*`,
  `tools.github_native_*`); issue `#250` (Option B decision) and PR state changes.
- Live broker arming remains disabled by owner direction: nothing in this campaign touches it.

## 8. Suggested next work for the next agent

1. Re-read `coordination/START_HERE.md` and `ACTIVE.md` in `reppiks490/icarus-owner-actions`, reopen a session in
   the bus, and publish a PLAN before touching shared code.
2. If `Icarus` main moves, re-run the designated suite there and append the result to the tip table; keep the
   sweep rows pointing at the heads you actually exercised, or re-run those repositories.
3. Owner-blocked items need owner action (credentials/identity/retention values/Windows or provider work); do not
   fabricate results for them.
4. Do not weaken the browser gate, the archive smoke gate, `#250` Option B, the `c560cd37` gate, or the 21-repo
   discovery to make anything look green.
## 9. Most valuable follow-ups — including ones nobody has raised yet

Ordered by risk removed per unit of work. Items 1-3 are new; they are not in the plan doc or any evidence file.

1. **Price the republish — CLOSED (measured).** 20,000-bar 1m tape, 200 rounds each: **3.838 ms** per
   assignment before, **1.685 ms** after the capability-signature short-circuit (2.3x). The short-circuit lived
   in `publish_read_views(unchanged_ok=True)`: an unchanged minute set skips the summary+chart rebuild. The
   residual 1.685 ms is the O(20k) scan that proves the capabilities are unchanged. Explicit
   `publish_read_views()` always rebuilds, so the feed path is untouched. Tape assignment is a test/admin
   operation, not a per-bar one. Evidence: `coordination/evidence/icarus-read-view-contract-20261203.txt`.
2. **Audit sibling state — CLOSED.** The contract now holds for every mutable input the published
   status/capabilities view reads: `subbars` republishes (property), `state`/`warm`/`rewarming` are observed
   live at read time (with `paused`/`errors`/`last_error`), and `spec.chart_tf`, the trade book,
   `_performance_guard`, the bar/overlay/fill tape, `inputs_base`/`inputs` and `chains`/`htf_tfs` each carry a
   one-line mechanism in `STATUS_INPUTS_THAT_CANNOT_GO_STALE` (tested by
   `test_read_view_inputs_without_a_republish_test_have_a_stated_reason`). Every case has an HTTP test:
   `test_every_published_status_input_republishes_or_is_observed_live`.
3. **Prove the lock choice — CLOSED.** `test_concurrent_subbars_assignment_never_publishes_a_half_view`: one
   thread replaces the tape (every 10th assignment re-entrant from inside `with runner.lock:`) while another
   polls `/status`; 60 + 60 iterations, bounded 30 s joins, no half-published capabilities
   (`[1]` always advertises all primaries, `[5]` never advertises `1`) and no deadlock. Repeated 3x green.
4. **Drift check for the evidence itself.** Add a CI job that fails when a per-repository evidence file's command
   no longer matches the command list in `coordination/linked-repos-ci-commands-20261203.json`. Today a stale
   artifact can quietly claim a verification that was never re-run.
5. **Make the counts honest by default.** `--junitxml` was needed because the suite truncates pytest's own
   summary. Put that recipe in the evidence template so no future agent repeats the "counts missing" detour.
6. **Keep the disk reality visible.** Record the ~800 MB per basetemp and the 9.8 GB ENOSPC in the template
   together with `--basetemp=/tmp/bt-*` cleanup; one ENOSPC already turned a green close into exit 1.
7. **Pin the expected numbers.** Store the junit totals (4553 entries, 0 failed, 0 errors, 20 skipped) next to
   the evidence so a future run that suddenly reports more skips is visible as a diff, not as normal.
8. **Make "surface-less" machine-checkable.** Encode the four cited verdicts as a schema in the JSON record so a
   bot can reject any future row claiming no executable surface without a citation or a real run.

## 10. The read-view contract as it now stands (2026-12-03)

Enforced, in `icarus_engine/runtime.py`:

- `publish_read_views(*, unchanged_ok=False) -> bool` runs under the runner's `RLock`, memoises the
  capability signature `(bool(tape), tuple(sorted({minutes})))` and returns whether it rebuilt. Only the
  `subbars` setter passes `unchanged_ok=True`; every explicit call rebuilds.
- `summary(nonblocking=True)` patches `paused`, `errors`, `last_error`, `warm`, `rewarming` and `state`
  (`_state_view()`, the same `_STATE_VIEW_KEYS` filter `_summary()` uses) from live attributes, so those
  can never be served stale. `state` in place is still written per bar by the strategy and published at
  bar end; the live patch covers direct assignment (for example tests and admin code).
- `test_every_published_status_input_republishes_or_is_observed_live` (7 cases) and
  `test_unchanged_capabilities_publish_for_free` fail with the runtime change stashed, so they are
  mutation-proven, not decorative.

Measured: 3.838 -> 1.685 ms per tape assignment on a 20k-bar tape (2.3x). Concurrency:
60 assignments (10 re-entrant) x 60 `/status` polls, 3x green, no half-published view, no deadlock.

Still open from §9: the evidence drift check (4), pinning the counts (7), the schema for surface-less
verdicts (8); `--junitxml` and the disk/basetemp notes (5, 6) live in §6 rather than as checks.

### Full suite at the read-view tip (`ba6659ea`), verbatim

`pytest tests_engine tests/test_provider_corpus_intake.py -q` in the documented rootless browser
environment (`PLAYWRIGHT_BROWSERS_PATH=/tmp/pw`,
`LD_LIBRARY_PATH=/tmp/sysroot/usr/lib/x86_64-linux-gnu:/tmp/sysroot/lib/x86_64-linux-gnu:/tmp/sysroot/usr/lib`,
`FONTCONFIG_FILE=/tmp/fonts.conf`): **exit 0**. Companion run with `--junitxml`: **4563 entries, 0 failed,
0 errors, 20 skipped, 4543 passed** — i.e. the previous 4553-entry baseline plus the 10 new contract tests,
same 20 skips. The 11 contract cases (7 parametrised status inputs + the reason map + the free-publish
short-circuit + the concurrency test + the pre-existing `subbars` regression) all appear in the run.

**Trap, new:** without `LD_LIBRARY_PATH`/`PLAYWRIGHT_BROWSERS_PATH`, the browser-backed tests do not just
skip — 123 of them skip and two (`test_connections_layout_browser.py::..._fit_narrow_viewport[320|390]`)
**fail** with `chrome-headless-shell: error while loading shared libraries: libglib-2.0.so.0`, surfacing as
`TargetClosedError`. That is a missing-libs environment failure, not a code failure: the same module passes
(`..`) with the rootless environment. Always run the suite in the environment §6 describes before calling a
browser failure a regression.

## 11. Carrying the read-view standard to the 20 linked repositories (2026-12-03)

Full evidence: `coordination/evidence/linked-read-view-audit-20261203.md` (+ `.tsv`, one row per repo).

**Enumeration** (not guessed): `coordination/linked-repos-ci-commands-20261203.json` `sweep_against_icarus_tip`
(20 rows) == the §3 table; `git remote -v` shows only Icarus, no `.gitmodules`, no sibling checkout. All 20
cloned fresh this pass — **none unreachable**. Push is owner-blocked everywhere outside Icarus:
`git push --dry-run` -> `fatal: could not read Username for 'https://github.com'` (probed on
Icarus-engine, cash-flow-, new, daedalus-research-os, icarus-csv-evidence-lab).

**Result: the stale-view defect class is Icarus-only.** Every linked status/capabilities surface found is
computed per request from the source of record:
Icarus-engine `Portfolio.status()` (`runtime.py:1287-1299`) calls `r.summary()` per call; `market_sources.status()`
(`:200-205`) and `orchestration.status()` (`:129`, `:224`) query SQLite per call; `mcp_control.status()` (`:345`)
reloads JSON per call; `adaptation.status()` (`:106-112`) `self._read()` per call. divine-providence: janus
`core.py:2484` SQL per call, `engine.py:54` is an HTTP client, `observatory/publish.py:528` writes files.
daedalus `shadow.py:299` SQL per call. cash-flow- has no status function in package code. `new`'s only caches are
`@lru_cache(maxsize=1)` loaders of static authored assets (`app/studio/parameters.py:11`,
`app/studio/body_edits.py:13`), which nothing writes at runtime. Nine repos have no status/publish function at
all; four have no code at all; the two `skills-*` repos are owner/platform-gated exercise repos.
No stale-view defect existed outside Icarus, so nothing needed a fix there; and nothing could be pushed there
(no credentials), so the one-line test-site reasons live in the Icarus evidence record with file:line citations.

**Per-repo suites run this pass** (verbatim): Icarus 4563/0/0/20 · Icarus-engine `aca654b4` 1459/0/0/0 (its head
moved to `de74a575` during the audit; the repo is actively pushed to) · divine-providence 176/0/0/3 ·
daedalus 59/0/0/0 · new 467 passed/14 skipped · more-instructions 826 Ran OK · causal-router 50 Ran OK ·
owner-actions 35 Ran OK then `coordination_fabric validate` exit 1 **pre-existing** (chatgpt session's bus event
with unqualified paths) · stacks 64 Ran OK · aion 24 Ran OK · umbra `pass 31 fail 0` · csv-evidence-lab 17 Ran OK ·
cash-flow- py OK + src OK(skipped=11) + node 26 pass 0 fail · builds 22 passed/0 failed + worker 200/200 ·
all-of-the-build ALL V3 SMOKE CHECKS PASSED · csv-data-multi-chart-type / multi-level-csv / ideas-reality /
big-contracts-tracker no executable surface (cited) · skills-scale real gate exit 1 (exercise grader) ·
skills-expand no static gate (event-scoped).

**Closed by this pass:** the earlier "audit sibling state" item is now closed across the federation, not just in
Icarus. **Still open:** the four uncited-or-graded repo verdicts above, the pre-existing owner-actions validate
failure, and porting the contract into any linked repo that later adopts a cached read view — the template is
`tests_engine/test_workspace_api.py` here.

### Re-run of the suite at the read-view audit tip (`1ed097fa`)

`pytest tests_engine tests/test_provider_corpus_intake.py -q` in the same rootless environment, run again
in this pass at `1ed097fa` (code unchanged since `ba6659ea`; only records moved): **exit 0, 4563 entries,
0 failed, 0 errors, 20 skipped, 4543 passed**, no `FAILED` line in the log. So the counts above are not
carried over: they were reproduced at the tip that is pushed.

