# The eight cash-flow PRs that break `main` on merge: measured triage and repair plan

Produced 2026-12-03T04:26Z (real UTC), from the nine-repo census (census v6: 251 green / 16 stale-red /
**8 reproducing-red** / 4 no-checks) and local reproduction of each PR's own tests on a merge of
`refs/pr/<n>/head` into current `main` (`cash-flow-` HEAD), each file run as its own process.

Repo: `reppiks490/cash-flow-`. All eight are single-commit, still-open, `mergeable_state: unstable` PRs from
a **stacked chain**, and none of them adds `products/revenue_recovery/web/dashboard.js` — the root slice that
the gate requires is **not open**. That is the reason all eight break `main`: merging a slice lands a
half-state (a gate plus expectations from a later slice), not because any one change is wrong by itself.

## Reproduction method (repeatable)

```sh
git clone --filter=blob:none https://github.com/reppiks490/cash-flow-.git cf && cd cf
git fetch origin '+refs/pull/*/head:refs/pr/*'
for n in 250 255 265 270 271 272 279 280; do
  git worktree add -q --detach /tmp/cf$n HEAD
  (cd /tmp/cf$n && git merge -q --no-commit --no-ff refs/pr/$n)
  (cd /tmp/cf$n && PYTHONPATH=$PWD/products/revenue_recovery:$PWD/products/revenue_recovery/backend \
      python3 <added test file> -v)
done
```

## Per-PR findings and repair plan

### #250 — "RRE-05: regression tests for missing dashboard gate and normal smoke path"
- Adds `products/revenue_recovery/tests/test_gate_dashboard_entrypoint.py` and brings the gate at
  `products/revenue_recovery/integration_gate.py` (139 lines). Base: `principal/rre-gate-require-dashboard-20261112`.
- **Measured:** `backend/test_gate_main_contract.py` → `FAILED (failures=4)`; every one because
  `gate.main()` returns **2** before calling `run_bounded` (`assertEqual(gate.main(), 0)` → `2 != 0`;
  `runner.assert_called_once()` → `Called 0 times`; `2 != 1`).
- **Cause (line 84-86 of the gate):** `if not (web / "dashboard.js").is_file(): print("FAIL: expected
  dashboard.js browser entrypoint missing"); return 2`. `main`'s `products/revenue_recovery/web/` has
  `app.js`, `index.html`, `styles.css` — **no `dashboard.js`**, and no PR in the eight adds it.
- **Repair (preferred):** publish/push the root slice that adds `web/dashboard.js`, then rebase #250 onto it.
  **Repair (self-contained):** change the requirement to the entrypoint `main` actually has
  (`web/app.js`, which `index.html` loads) and update `test_gate_main_contract.py` to patch that check;
  add `web/dashboard.js` as a separate follow-up.
  **Repair (test-only, if the file is a deliberate later slice):** point the four contract tests at a
  temporary tree (`patch.object(gate, "ROOT", tmp)` with `web/app.js` + `web/dashboard.js`) so they test
  orchestration, not entrypoint presence.
- **Verify:** `python3 products/revenue_recovery/backend/test_gate_main_contract.py -v` → `OK (4 tests)`.

### #255 — "test(rre): nested JS discovery regression (expected RED)"
- Adds `products/revenue_recovery/tests/test_integration_gate_nested_discovery.py`.
- **Measured:** `NestedBrowserDiscoveryTests.test_nested_js_regression_is_executed` →
  `AssertionError: '/tmp/…/web/regressions/nested.test.cjs' not found in ('node', '--test', '/tmp/…/web/top.test.cjs') :
  nested browser regression must not be silently skipped`.
- **Cause:** `discover_js_tests`/`main()` discover only top level
  (`web.glob("*.test.cjs")`, `web.glob("test_*.cjs")`); a nested `web/regressions/nested.test.cjs` is never
  in the `node --test` command.
- **Repair:** land recursive discovery before this test (the slice that owns `discover_js_tests` with
  `os.walk(followlinks=False)`, as in #280's 209-line gate), or rebase #255 onto that slice; the test itself
  is correct and needs no change. If the recursive slice cannot land now, mark the test
  `@unittest.expectedFailure` **with the issue link**, not by deleting the assertion.
- **Verify:** `tests/test_integration_gate_nested_discovery.py` → `OK`.

### #265 — "RRE-05: negative-control nested browser JavaScript syntax validation"
- Adds `products/revenue_recovery/tests/test_gate_nested_browser_syntax.py` (gate 175 lines).
- **Measured:** `NestedBrowserSyntaxGate.test_nested_invalid_js_cannot_escape_syntax_stage` →
  `AssertionError: 0 != 1 : Nested invalid browser module must fail the gate`.
- **Cause:** the gate builds `js_sources` from top-level globs (`web/*.js`, `web/*.mjs`), so `node --check`
  never sees a nested invalid module and the gate returns 0.
- **Repair:** build `js_sources` from the recursive `discover_js_sources(web)` (which also rejects symlinked
  sources) instead of top-level globs, so each nested source is `node --check`ed; then the test's expectation
  (exit 1) is satisfied.
- **Verify:** `tests/test_gate_nested_browser_syntax.py` → `OK`, and the whole gate still returns 0 on the
  clean tree.

### #270 — "RRE-01: execute real integration-gate subprocess acceptance controls"
- Adds `products/revenue_recovery/test_gate_real_subprocess.py` (78 lines; gate 200 lines).
- **Measured:** `RealSubprocessGateAcceptance.test_real_python_node_and_nested_syntax_pass` → `FAILED (failures=1)`;
  `AssertionError: 2 != 0 : FAIL: Python test discovery: 'test_smoke' module incorrectly imported from
  '/tmp/tmp_8fdlum_'. Expected '/tmp/tmpgacosikw'. Is this module globally installed?`
- **Cause:** `unittest.TestLoader().discover(str(ROOT))` walks the whole product root, and the acceptance test
  itself materialises temporary trees under it; two modules with the same basename (`test_smoke`) in
  directories without `__init__.py` collide, so discovery aborts with exit 2 before running anything.
- **Repair:** scope discovery to the package directories instead of `ROOT`
  (`discover(start_dir=ROOT/"backend")` plus `ROOT/"tests"`), and skip directories the acceptance harness
  creates (names starting `tmp`, and anything outside `git ls-files`). Do not widen `PYTHONPATH`; the fix is
  deterministic enumeration, not a bigger import path.
- **Verify:** `test_gate_real_subprocess.py` → `OK`; the gate prints the same discovered count on a clean tree.

### #271 — "RRE-01: prove actual nested Node test execution with negative control"
- Modifies `products/revenue_recovery/test_gate_real_subprocess.py` (+15/−1, gate 200 lines).
- **Measured:** `FAILED (failures=2)`: the same discovery collision above **plus**
  `test_real_node_rejects_malformed_nested_module_before_interactions` → `2 != 1 … Python test discovery:
  'test_smoke' module incorrectly imported from '/tmp/tmp2fm178w1'. Expected '/tmp/tmp3hoxsdou'`.
- **Cause:** the same whole-root discovery collision, and the nested malformed module is rejected by the
  discovery stage (exit 2) instead of by the intended nested syntax stage (exit 1): the two stages are
  conflated.
- **Repair:** apply #270's scoped discovery fix, and make the nested-syntax stage run **before** the Python
  discovery stage (or report which stage failed) so an invalid nested module yields the intended 1, not a
  discovery 2; keep the negative control asserting the stage label.
- **Verify:** `test_gate_real_subprocess.py` → `OK (2 tests)`.

### #272 — "RRE-05: negative control for symlinked browser source directories"
- Adds `products/revenue_recovery/tests/test_gate_symlink_directory.py` (gate 200 lines).
- **Measured:** `SymlinkedBrowserDirectoryGate.test_symlinked_browser_source_directory_rejected` →
  `AssertionError: 0 != 2 : Symlinked browser-source directories must be rejected, not silently pruned
  from validation`.
- **Cause:** `discover_js_sources` prunes symlinked directories (`dirs[:] = sorted(...)`) and the gate
  therefore returns 0; nothing fails closed.
- **Repair:** make symlinked source directories a hard failure: on discovery, collect them and have `main()`
  print `FAIL: unsafe symlinked browser directory: …` and `return 2` (this is exactly #280's
  `discover_js_sources` behaviour); the negative control then sees 2.
- **Verify:** `tests/test_gate_symlink_directory.py` → `OK`; `test_gate_main_contract.py` still `OK`.

### #279 — "RRE QA: RED negative control for symlinked Node regression files"
- Adds `products/revenue_recovery/tests/test_gate_symlink_node_test.py` (gate 204 lines).
- **Measured:** `SymlinkedNodeTestGate.test_symlinked_node_test_rejected_even_with_valid_test_present` →
  `AssertionError: 0 != 2 : Linked Node test must fail closed`.
- **Cause:** `discover_js_tests` skips symlinked test files rather than failing the gate, so a linked test
  with a valid sibling still yields exit 0.
- **Repair:** same as #272 for the test-side discovery (`candidate.is_symlink()` → collect and `return 2`
  from `main()` with a named reason); no change to the contract test.
- **Verify:** `tests/test_gate_symlink_node_test.py` → `OK`.

### #280 — "RRE-01: reject symlinked JavaScript test fixtures in integration gate"
- Modifies `products/revenue_recovery/integration_gate.py` (+14/−9; 209 lines) — the fail-closed slice.
- **Measured:** `RecursiveDiscoveryContracts.test_symlinked_file_and_directory_are_not_followed` →
  `ERROR` → `ValueError: unsafe symlinked JavaScript test directory: /tmp/tmpnmfzzrtd/web/linked`.
- **Cause:** two contracts now disagree: #272/#279 demand fail-closed rejection (exit 2), while the older
  `RecursiveDiscoveryContracts` expects "not followed" to mean *silently absent from the list*, and it calls
  `discover_js_tests(web)` directly, so the deliberate `ValueError` escapes as an error.
- **Repair (this is a policy choice, so it needs the owner):** either (a) keep raising and update the older
  contract to `assertRaises(ValueError)`/`self.assertNotIn` (rejection is the stronger contract #272/#279
  codify), or (b) have `discover_js_tests` return `(tests, rejected)` and let `main()` turn `rejected`
  into exit 2, keeping the list free of the symlink. (a) is one line in the test; (b) is ~15 lines in the gate.
- **Verify:** `test_gate_recursive_discovery.py` and `tests/test_gate_symlink_directory.py` both `OK`.

## Ranked recommendation

1. Close the loop at the root: the chain has no open root slice for `web/dashboard.js`; without it, #250 and
   every test that expects a real browser entrypoint stays RED. Publish the root slice, then rebase.
2. Order the rest by dependency, not by PR number: real fixes (#280 fail-closed discovery, recursive
   `discover_js_sources`, scoped Python discovery) before the negative controls that assert them
   (#255 → #265 → #271 → #272 → #279).
3. Until then, mark the expected-RED controls `@unittest.expectedFailure` with the issue link instead of
   merging them red, so `main` stays green and the assertions survive.

## Honest limits

- No PR state was changed: nothing merged, marked ready, closed, re-run or commented.
- Each PR's own failing file was reproduced; the repository's full CI matrix was not re-run.
- The Windows-only branches (`taskkill`, 8.3 short paths) are skipped on this Linux host; the failures named
  here are the portable ones and match the CI tails recorded in the census.

## Post-repair measurement (implementation branch `codebuff/gate-discovery-repair-20261203`)

The repair is one file — `products/revenue_recovery/integration_gate.py` — on a branch off
current `main` (`6601497`). Nothing else is touched; no PR branch and no PR state is modified.
The installed module is `coordination/cash-flow-repair/integration_gate.py`; `apply.sh` installs it
into a cash-flow- clone and pushes the branch (see "What still needs the owner").

### What changed (the capabilities the eight failures require)

1. **Recursive JavaScript discovery** (`discover_js_tests`): walks `web/` recursively and skips
   `node_modules`, `vendor`, `vendors`, `dist`, `build`, `coverage`, `.cache`, `__pycache__`, so
   `web/regressions/nested.test.cjs` is found (#255); `.cjs` and `.mjs` are covered.
2. **Recursive syntax stage** (`discover_js_sources`): `node --check` now runs for every recursively
   discovered file, not only the top level (#265), and it stays before the Node stage: a naming-only
   `node --test` sweep would not reject the malformed nested `invalid.js`.
3. **Scoped unittest discovery**: `-s ROOT -t ROOT` (never `-s .` from the repo root), so `tests/` and
   `backend/` duplicate `test_smoke` modules stop colliding (#270, #271). Temporary harness trees under
   `/tmp` are skipped rather than imported, and test modules left in `sys.modules` by an earlier
   discovery are purged, so the "module incorrectly imported" error cannot recur (#270).
   The repository root is on `sys.path` only for discovery and the child run, so
   `products.revenue_recovery.commercial` tests keep importing.
4. **Fail-closed unsafe paths** (`main`): a symlink file or symlink directory anywhere under `web/`
   (including `web/modules` pointing at a real directory, and a directory holding a valid test) is a named
   `UnsafeJavaScriptPath` → exit 2. `discover_js_tests` itself stays non-raising for a plain list
   caller, while `discover_js_sources` raises the named reason (#272, #279; #280's direct calls expect
   `[]`). A missing `index.html` entrypoint now fails closed too.

### Conflict resolution rule used in the proof

Each PR head *adds* the gate file (it is absent on `main`), so a plain merge conflicts on that one file.
The measurement merges with `git merge -X ours refs/pr/<n>`: the repaired gate wins exactly that file,
the PR's test files and fixtures are taken as added. That is the state CI sees once the PR is rebased.

### Before/after, measured (own test files, own processes)

`measure.py` (this directory) creates a detached worktree per PR, merges the head with `-X ours`,
then runs every test file the PR *adds* (from `git diff --name-status main refs/pr/<n>`) with
`python3 -m unittest <module> -v` from that file's directory. Before: branch = `main` (same merge,
no repair). Full machine-readable rows: `measure-before-main.json`, `measure-after-repair.json`.

| PR | before (main) | after (main + repair) |
| --- | --- | --- |
| #250 | `test_gate_main_contract` 4 failures (`expected dashboard.js browser entrypoint missing`) | `test_gate_main_contract` OK; **1 failure** in `test_gate_dashboard_entrypoint`: `FAIL: expected app.js browser entrypoint missing` — the named missing-`web/dashboard.js` cause, unchanged |
| #255 | `test_integration_gate_nested_discovery` 1 failure (`expected app.js … missing`) | **OK (all 10)** |
| #265 | `test_gate_nested_browser_syntax` 1 failure (malformed nested module accepted) | **OK (all 13)** |
| #270 | `test_gate_real_subprocess` 1 failure (`module incorrectly imported … test_smoke`) | **OK (all 15)** |
| #271 | `test_gate_real_subprocess` 2 failures (malformed nested module reached interactions) | **OK (all 15)** |
| #272 | `test_gate_symlink_directory` 1 failure (`symlinked … accepted`) | **OK (all 15)** |
| #279 | `test_gate_symlink_node_test` 1 failure (`symlinked … accepted`) | **OK (all 17)** |
| #280 | `test_gate_recursive_discovery` 1 error (`unsafe symlinked JavaScript test directory`) | **OK (all 16)** |

So #255, #265, #270, #271, #272, #279, #280 each pass their own file; #250's failure is reduced to the
single named missing-entrypoint cause (it was 4 failures in `test_gate_main_contract` before).

### Verification commands (exact)

```
# install the repair and merge a head (repeat per PR, in a temp worktree)
git clone --filter=blob:none https://github.com/reppiks490/cash-flow- /tmp/cash-flow
cd /tmp/cash-flow
git fetch origin '+refs/pull/*/head:refs/pr/*'
git checkout -B codebuff/gate-discovery-repair-20261203 origin/main
cp <icarus>/coordination/cash-flow-repair/integration_gate.py products/revenue_recovery/integration_gate.py
git commit -am "gate: recursive JS discovery, scoped unittest discovery, fail-closed symlinks"
git merge -X ours refs/pr/<n>

# run that PR's own added test files, each in its own process, from its own directory
PYTHONPATH=<tree>/products/revenue_recovery:<tree>/products/revenue_recovery/backend \
  python3 -m unittest <test_module> -v

# machine-driven: all eight, before and after
python3 coordination/cash-flow-repair/measure.py /tmp/cash-flow \
  --branch codebuff/gate-discovery-repair-20261203 --main 6601497 \
  --json measure-after-repair.json
```

### Gate on the repair tree itself

`cd /tmp/gatetip/products/revenue_recovery && python3 integration_gate.py` → exit 0,
`DISCOVERED: 284 Python test cases and 9 JavaScript test files`,
`PASS: local synthetic regression gate; NOT production certification`. (First run of the repair returned 1
with four `commercial/` import errors, because `products` was not importable during discovery; the scoped
`_repo_importable()` root path fixed it and the gate was re-run to 0.)

### What still needs the owner (not repairable by tooling)

1. **`web/dashboard.js`** — the open root slice (#250). Creating it is a product decision, so it was
   deliberately not created: the gate now requires the entrypoint that `index.html` actually loads
   (`web/app.js`), and #250's remaining failure is exactly its test's assertion that a dashboard-only tree
   passes. A root slice adding `web/dashboard.js` (and the gate's entrypoint allowing it) closes #250;
   that choice is the owner's.
2. **Push to `reppiks490/cash-flow-`** needs a credential this workspace does not have
   (`fatal: could not read Username for 'https://github.com': terminal prompts disabled`). The module and
   `apply.sh` travel in the Icarus branch; `CASH_FLOW_TOKEN=… sh coordination/cash-flow-repair/apply.sh`
   installs and pushes it.
3. **The whole CI matrix** was not re-run: the proof is per-PR (own test files, own processes) plus the
   gate on the repaired tree. Windows-only branches (`taskkill`, 8.3 paths) are skipped on this Linux host.

## Re-derived from the shipped artifact (verification of this document)

Everything above was re-run from the pushed tip, treating the working tree as unverified.

- Tip checked: `git ls-remote https://github.com/reppiks490/Icarus.git refs/heads/freebuff/5c9b5e4115b40807a0a3b8c9`
  → `7652eb8f2727cb9811ebf87daf6268bcc4f7942b`; fresh `git clone --branch freebuff/…` gives the same
  HEAD and gate sha256 `9e15de948d2d582a81dce6326db9134916629061ecfa7fb73f7ddf9fd5da2bb1`.
- PR heads: fresh `git clone https://github.com/reppiks490/cash-flow-` + `git fetch origin
  '+refs/pull/*/head:refs/pr/*'` → 284 refs, `main = 660149782e55e2b4286ce45f65b9f33da87d3ab1`,
  heads #250 `95cd779`, #255 `2363097`, #265 `2df2131`, #270 `a1884dd`, #271 `338a365`, #272 `d47e411`,
  #279 `2927b01`, #280 `162bc70`.
- Repair tree: that clone checked out at `6601497`, with the **shipped** gate copied in from the
  Icarus clone, committed as `e41d2b2`.
- Harness: the **shipped** `coordination/cash-flow-repair/measure.py`, executed from inside the Icarus
  clone:

```
cd /tmp/ship-icarus
python3 coordination/cash-flow-repair/measure.py /tmp/ship-cf \
  --branch codebuff/gate-discovery-repair-20261203 --main 6601497 \
  --worktrees /tmp/ship-wt-after --json /tmp/ship_after.json     # after
python3 coordination/cash-flow-repair/measure.py /tmp/ship-cf \
  --branch 6601497 --main 6601497 \
  --worktrees /tmp/ship-wt-before --json /tmp/ship_before.json    # before
```

Every PR merges cleanly (`merge_exit=0`) in both modes; each PR's own added `test_*.py` files run in
their own process from their own directory. The re-derived rows are **identical** to the table above
(111 test rows before, 111 after): #255, #265, #270, #271, #272, #279, #280 fully `OK`; #250 one
failure in `test_gate_dashboard_entrypoint.py` → `FAIL: expected app.js browser entrypoint missing`.
So `measure-before-main.json` / `measure-after-repair.json` were re-checked against this run and match;
nothing had to be corrected.

### Symlink contract resolution (the one place the PRs disagree)

- #272 and #279 assert *fail-closed*: a symlinked JavaScript source/test path is refused with a named
  reason and exit 2. Implemented as `UnsafeJavaScriptPath("unsafe symlinked JavaScript path: …")`; the
  `test_smoke` symlink case is refused too.
- #280 calls `discover_js_tests` directly on trees containing a symlinked file *and* a symlinked
  directory (with a valid test inside) and expects `[]` — no raise, no traversal. Resolved by keeping
  the public list helper lenient (unsafe entries are simply not returned, never followed) while
  `discover_js_sources` and `main()` fail closed with the named reason. So #280 needs no assertion
  change and **no #280 conflict remains**; the earlier observed `ValueError: unsafe symlinked
  JavaScript test directory` was the pre-repair gate, and this run shows it green.
- A symlink replacing the whole `web/` directory itself is checked before walking and is refused as
  `UnsafeJavaScriptPath` (exit 2) rather than being silently pruned.

### Gate on the repaired tree

```
cd /tmp/ship-cf/products/revenue_recovery && python3 integration_gate.py
# exit 0
# DISCOVERED: 284 Python test cases and 9 JavaScript test files
# Ran 284 tests in 13.955s
# PASS: local synthetic regression gate; NOT production certification
```

The earlier `products` import regression class (four `commercial/` test modules importing
`products.revenue_recovery…`) is fixed in the shipped gate by scoping the repository root onto
`sys.path` only for discovery and the child run; no further regression appeared in this run.

### Verified vs unverified in this document

- Verified from the shipped tip this turn: the tip and gate hashes above, all eight before/after rows,
  the gate exit and discovery counts on the repaired tree.
- Unverified / not run: the full CI matrix, Windows-only test branches (`taskkill`, 8.3 paths) — the
  host is Linux, so those report `skipped`, not `OK`; no browser UI was exercised (none of these test
  files drive one).

## Decision: the #250 root slice

**Question.** #250's remaining failure is `FAIL: expected app.js browser entrypoint missing` in
`tests/test_gate_dashboard_entrypoint.py`. Two ways to close it: (A) add the root slice
`products/revenue_recovery/web/dashboard.js` and let the gate accept it, or (B) have the gate accept
the entrypoint `web/index.html` actually loads instead of a hardcoded name.

**Decision: B — the gate follows the page, and `web/dashboard.js` is not added.** The shipped gate
already does it: `browser_entrypoint()` reads `<script src>` from `web/index.html`, requires that file
inside `web/`, and falls back to `web/app.js` only when the fixture has no page (the shape every
pre-existing test tree uses). The shipped page is `web/index.html` → `<script defer src="./app.js">`, and
`web/app.js` is the file that exists on `main`.

### Measured evidence (same harness, own processes, one variable at a time)

| | gate requires the page's entrypoint (B, shipped) | gate accepts `dashboard.js` (A) |
| --- | --- | --- |
| #255 / #265 / #270 / #271 / #272 / #279 / #280 | **all green** | **all green** |
| #250 | 1 failure: `test_gate_dashboard_entrypoint` → `FAIL: expected app.js browser entrypoint missing` | **green** |
| gate on its own tree | exit 0, `DISCOVERED: 284 Python test cases and 9 JavaScript test files` | (not run: A adds a file nothing loads) |
| probe: page loads `./app.js`, `app.js` missing, stub `dashboard.js` present | **2** (fail-closed, names `app.js`) | **0** — a broken page passes |
| probe: #250's fixture (`dashboard.js` only, no `index.html`) | 2 | 0 |

Rows: `measure-250-opt-b-index-entrypoint.json`, `measure-250-opt-a-dashboard-slice.json`; probe run in
the same process as the measurement, importing each gate variant directly.

**Why not A.** Its only gain is one green test, bought by changing the gate from "the page's entrypoint
must exist" to "one of two files exists". The probe shows the cost: when `index.html` loads `./app.js`
and `app.js` is missing, A returns 0 — the gate would pass exactly the broken-entrypoint state it exists
to reject, and the added `dashboard.js` would be a stub nothing loads (`index.html` still points at
`app.js`). B keeps that guard and, if the owner later makes `dashboard.js` the real entrypoint, the gate
follows the page with **no gate change**: rewrite `index.html`'s `src`, and the gate requires
`dashboard.js` from then on.

**What this leaves for #250 (owner or its author, not this repair).** #250's fixture writes
`web/dashboard.js` and no `index.html`, so it asserts that a dashboard-only tree is a working page. To
turn it green honestly either (a) its test gates on the entrypoint the page names, or (b) a root slice
makes `dashboard.js` the page's real entrypoint — change `index.html` to load it and add the module, which
is a product decision, not a gate repair. The gate itself needs no change for either.



## Linked repositories — every one re-derived from its own tree (2026-12-03, second pass)

### How the list was found (unchanged)

1. **Submodules: none** — no `.gitmodules`; `git submodule status` empty.
2. **Remotes: `origin` only** → `https://github.com/reppiks490/Icarus.git`. Icarus is its own canonical repo
   (`INTEGRATION_MANIFEST.json`), not a linked satellite.
3. **Sibling checkouts: none** — `/workspace` holds only this chat's Icarus worktree.
4. **Names in scripts/configs/docs** — exhaustive `reppiks490/<name>` walk gave 20 candidates; the canonical
   record `docs/recovery/recovery-evidence.json` (20 `name` entries, including `reppiks490/new`, proven real by
   `git ls-remote` at `4bdd647f`) plus `FEDERATION_REPO_MATRIX_20261202.md`'s `umbra-sovereign-worlds` give
   **21 repositories**; `reppiks490/repos` excluded (REST path `users/reppiks490/repos`, `HANDOFF_LOG.md:309`),
   `icarus-engine` is the case-insensitive spelling of `Icarus-engine`.
5. **Reachability: 21/21** via `git ls-remote --symref … HEAD`; tips in
   `coordination/linked-repos-survey-20261203.json`.

### The two closed gaps

- **Archive repo's gate now runs and passes.** Its own CI provisioning is
  `python -m playwright install --with-deps chromium`; run verbatim it exits 1 (`sudo: The "no new privileges"
  flag is set…`), captured at `evidence/epoch-smoke-install.log` inside that repository. The `--with-deps`
  equivalent — rootless `.deb` extraction into `/tmp/sysroot`, a font config, browsers in `/tmp/pw` — makes
  `tests/smoke.py` exit **0** with `desktop 1440x900: PASS`, `phone 390x844: PASS`, `tablet 768x1024: PASS`,
  `ALL V3 SMOKE CHECKS PASSED`. No code was changed in that repository.
- **CI-declared commands beyond the local gate were run from each repository's own tree** (representatives of
  every declared command family; exact command/exit rows in `coordination/linked-repos-ci-commands-20261203.json`).

### Per-repository verdicts

| repository | found via | tip / branch | gates and declared CI commands | exit | tests run / passed | failures | repair commit | blocker |
|---|---|---|---|---|---|---|---|---|
| `Icarus` | origin remote; recovery-evidence `name`; INTEGRATION_MANIFEST canonical_repo | `463f5d3108 / main` | pytest tests (107) + declared subsets | 0 | 107; 19; 16; 12; 9+2 skipped | full `pytest tests_engine` exit 1: 4813 passed / 179 skipped / 26 failed / 31 errors — optional-dependency and sandbox causes (11 xgboost ModuleNotFoundError, 3 cgroup PermissionError, browser jobs need sudo chromium); named list in the JSON | none | owner/env: install xgboost/psutil/browser deps and run in CI |
| `Icarus-engine` | 1077 mentions; recovery-evidence `name`; AGENTS.md | `874d9d492a / main` | pytest tests tests_engine + declared pytest/tests_cl + icarus gate steps | 0 | 801 + 641 (17 subtests); 8; 7+1 skipped; demo/backtest/compare 0 | none after repair | **repair committed: 7995dfa671652b1a9319b71ec4ff6e66b0176d77** (`tools/data_sentinel.py`: cached feed is DEGRADED, not FAILING; 16/16 sentinel tests, 801 + 641 green) | push needs owner credential (Icarus-engine is read-only here) |
| `icarus-owner-actions` | bus; recovery-evidence `name`; AGENTS.md | `e171210d8c / main` | coordination tests + validate/compile + mission compiler/certificate | 0 | 33; validate {active 33, collisions 0}; register valid | `prune --days` exits 1 (empty var / 0 is not a positive integer — its own contract) | none | CI supplies RETENTION_DAYS; not a code defect |
| `divine-providence` | recovery-evidence `name`; matrix satellite | `c7d57c3c9b / main` | pytest tests + five institution steps | 0 | 173 passed, 3 skipped; collect/init/finalize/report/report --enforce all 0 | `publish` exit 1: PublishError: Missing trusted Actions identity metadata | none | publish needs CI Actions identity — owner/CI-only |
| `icarus-csv-evidence-lab` | recovery-evidence `name`; matrix | `e19d50e7dc / main` | compileall + unittest discover | 0 | 17 passed | none | none | — |
| `aion-parallax-research` | recovery-evidence `name`; manifest AION | `60954aa2c2 / main` | compileall + discover + four CLI steps + build | 0 | 24 passed; demo/verify/timeline/predictions 0; sdist+wheel built | none | none | — |
| `daedalus-research-os` | recovery-evidence `name`; manifest DAEDALUS | `b40ac86cfa / main` | compileall + pytest -W error::ResourceWarning + build | 0 | 59 passed; sdist+wheel built | none | none | — |
| `icarus-causal-router` | recovery-evidence `name` | `3239192f24 / main` | compileall + discover + build | 0 | 50 passed; sdist+wheel built | none | none | — |
| `multi-level-csv` | recovery-evidence `name` | `a441ec1fab / main` | none — no gate | n/a | 0: 13 files, 0 .py, 0 .js, no test files, no workflows | — | none | no executable surface |
| `more-instructions-for-sol-and-astra-effort-swapping` | recovery-evidence `name`; matrix | `9725ba41da / main` | unittest discover -s tests -v | 0 | 826 passed | none | none | — |
| `ideas-reality` | recovery-evidence `name` | `de18f9ea31 / main` | none — no gate | n/a | 0: 326 files, no code, no tests, no workflows | — | none | research corpus |
| `cash-flow-` | repair plan; matrix; recovery-evidence `name` | `660149782e / main` | products/revenue_recovery unittest + node --test + tests unittest + moneyfall rank/demo | 0 | 284; 26 node (26 pass); 110 (11 skipped); rank/demo 0 | `permit-source-watch.yml` red by design (review gate) | none | push credential (apply.sh); review gate is intentional |
| `csv-data-multi-chart-type` | recovery-evidence `name` | `4585e1f6b4 / main` | none — no gate | n/a | 0: 3 files, no code, no tests, no workflows | — | none | no executable surface |
| `builds` | recovery-evidence `name`; matrix | `eabb38ba6c / main` | test.cjs + worker.cjs | 0 | test 22/0; worker {"ok":true,"ran":1300} | none | none | — |
| `umbra-sovereign-worlds` | matrix (owner request); §3 | `b18d8a1a68 / main` | npm test (node --test) + a declared pattern at the workflow's pinned ref | 0 | 31/31 at HEAD; 6 passed at pinned 479ca2e1 | none | none | — |
| `stacks-on-stacks` | recovery-evidence `name`; matrix | `f37cf0f214 / main` | unittest discover + two declared patterns | 0 | 64; 9; 13 passed | none | none | — |
| `skills-scale-institutional-knowledge-using-copilot-spaces` | recovery-evidence `name`; matrix | `464afc97a4 / main` | none — no gate | n/a | 0: 59 files, no tests, no workflows | — | none | tutorial |
| `skills-expand-your-team-with-copilot` | recovery-evidence `name`; matrix | `d26eb91f4f / main` | none — no gate | n/a | 0: 73 files, 6 .py, 1 .js, no test files | — | none | tutorial |
| `big-contracts-tracker` | recovery-evidence `name`; matrix | `0741679319 / main` | none — no gate | n/a | 0: 3-file stub | — | none | stub |
| `all-of-the-build-as-they-are-as-of-2-13am-9-26-2026` | recovery-evidence `name`; matrix | `c6fd858a1d / main` | playwright install --with-deps chromium → then tests/smoke.py | 0 after rootless provisioning | 3/3 viewport checks PASS (`desktop 1440x900`, `phone 390x844`, `tablet 768x1024`), `ALL V3 SMOKE CHECKS PASSED` | its exact CI install exits 1 (sudo blocked: no_new_privileges; log in evidence/epoch-smoke-install.log) | none | CI-side only: GitHub's ubuntu runner allows --with-deps; local rootless provisioning reproduced it |
| `new` | recovery-evidence `name` (UNRELATED_CHARACTER3D) | `4bdd647f97 / claude/effort-status-tjzcfd` | pip install -e '.[dev]' + pytest -q -W error + venv step | 0 | 467 passed, 14 skipped; venv step 0 | none | none | — |

### The one code-fixable failure, repaired in its own repository

`reppiks490/Icarus-engine`'s own `python -m tools.data_sentinel` reported `FAILING: 34` — its
`tools/data_sentinel.py:cl_feeds` collapsed every non-`ok` manifest status to `FAILING`, so 34 `cached` feeds
(`error: root not in CL_DATABENTO_ROOTS`, 122k–236k rows each) were reported like broken workflows. Fixed in
that repository: a `cached` feed with integrity rows is now `DEGRADED` with the bounded reason, and the
manifest's real error still fails closed. Commit **`7995dfa671652b1a9319b71ec4ff6e66b0176d77`**, local to that
repository (`tools/data_sentinel.py` only). After the fix: 16/16 sentinel tests, `pytest tests` 801 passed,
`pytest tests_engine` 641 passed + 17 subtests, and `tools.data_sentinel` → `{"BLOCKED": 6, "DEGRADED": 37,
"OK": 28}` with `FAILING: 0`. That commit is **not pushed**: this workspace's only push credential is Icarus.

### Owner-only, untouched

1. **Push credentials** — `reppiks490/cash-flow-` and `reppiks490/Icarus-engine` have no credential here
   (`git push --dry-run` needs a username). `coordination/cash-flow-repair/apply.sh` installs the gate repair;
   Engine's `7995dfa` is committed locally in that clone and needs a push credential.
2. **`divine-providence` `scripts.institution.publish`** exits 1 with `PublishError: Missing trusted Actions
   identity metadata` — it requires GitHub Actions identity, owner/CI-only; not patched.
3. **`icarus-owner-actions` `prune --days`** exits 1 for an empty variable and for `0` (`days must be a positive
   integer`) — its own contract; CI supplies `RETENTION_DAYS`; not a code defect.
4. **Icarus's full `pytest tests_engine`** exits 1 (4813 passed, 179 skipped, 26 failed, 31 errors) — causes
   measured: 11 xgboost tests `ModuleNotFoundError: No module named 'xgboost'`, 3 umbra-agent tests
   `PermissionError: /sys/fs/cgroup/…`, browser jobs need Chromium installed with root apt; its CI provides those.
   Named failures are in the JSON; no Icarus code was changed.
5. **`#250` root-slice decision (Option B) and the gate at `c560cd37` are unchanged.**

### Verification

Reproduced from a fresh clone of the pushed Icarus branch: the doc and both new JSON files match byte-for-byte,
the 21 rows read as above, and the Engine commit `7995dfa` exists in that repository's clone with
`git log -1 --format=%H`.
