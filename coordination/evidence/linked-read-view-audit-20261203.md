Linked-repository read-view audit (2026-12-03)
=================================================

Question this pass answers: does any repository linked to Icarus publish a cached, immutable read view
(status / capabilities / summary) derived from mutable state, and so carry the stale-view bug Icarus had?
Answer, from commands run in this pass: **no**. Every linked status/capabilities surface found computes
its answer per request from the source of record (in-process summaries, SQLite, or the published file).
Only Icarus keeps an immutable published view, and that is the repo fixed on 2026-12-03.

How the set was enumerated (not guessed)
----------------------------------------
- `coordination/linked-repos-ci-commands-20261203.json` -> `sweep_against_icarus_tip.repos` (20 entries) and
  the campaign handoff §3 table. Both list the same 20.
- `git remote -v` in this repository: only `origin https://github.com/reppiks490/Icarus.git`; no `.gitmodules`,
  so nothing arrives through submodules or sibling checkouts.
- Each repo was cloned fresh (`git clone --depth 1 https://github.com/reppiks490/<repo>.git`): **20/20 clones
  succeeded**, so no linked repository is unreachable with the credentials available.

Reachability and push, measured
-------------------------------
- Clone: 20/20 succeed.
- Push: `git push --dry-run origin HEAD` in a fresh clone fails for every linked repository with
  `fatal: could not read Username for 'https://github.com': No such device or address`
  (probed: Icarus-engine, cash-flow-, new, daedalus-research-os, icarus-csv-evidence-lab). Only Icarus has a
  managed credential, so **any change in a linked repository is owner-blocked at the push**, and none was made.

Per-repository verdicts (audited at the head named, this pass)
--------------------------------------------------------------
Icarus (this repo) — FIXED + TESTED.
  Published views: `AssetRunner._public_views = (_summary(), _chart())`. Cached from mutable state: yes.
  Fixed earlier this pass: `subbars` setter republishes; `state`/`warm`/`rewarming` observed live at read;
  `publish_read_views(unchanged_ok=True)` short-circuit. Suite: 4563 entries, 0 failed, 0 errors, 20 skipped.

Icarus-engine @`aca654b4` (head moved to `de74a575` during this audit: the repository is actively pushed to)
  No cached view. `Portfolio.status()` (`icarus_engine/runtime.py:1287-1299`) builds `rs = [r.summary() for r
  in self.runner_list()]` on every call; `market_sources.status()` (`:200-205`) queries SQLite per call;
  `orchestration.status()` (`:129-136`, `:224-231`) queries SQLite per call; `mcp_control.status()` (`:345`)
  reloads contract/events JSON per call; `adaptation.status()` (`:106-112`) calls `self._read()` under the
  mutex per call. Nothing caches the answer, so a mutable attribute cannot be served stale.
  Suite: `python -m pytest tests tests_engine -q` exit 0; junit 1459 entries, 0 failed, 0 errors, 0 skipped.

divine-providence @`c7d57c3`
  No cached view. `janus_infinity/core.py:2484` `status()` issues SQL counts per call;
  `systems/daedalus/.../shadow.py:299` `status_history()` queries SQLite per call;
  `src/divine_providence/engine.py:54` `status()` is an HTTP client for `/status/public`;
  `scripts/observatory/publish.py:528` writes files, it does not cache a view in process.
  Suite: `pip install -e . && pytest -q tests` exit 0; junit 176 entries, 0 failed, 0 errors, 3 skipped.

daedalus-research-os @`b40ac86c`
  No cached view: `src/daedalus/shadow.py:299-305` `status_history()` queries SQLite per call.
  Suite: `compileall + pytest -W error::ResourceWarning -q` exit 0; junit 59 entries, 0 failed, 0 errors, 0 skipped.

cash-flow- @`6601497`
  No status/publish function in package code (`grep 'def status|def publish' --include='*.py'` -> only a test
  helper `status_for_host` that issues an HTTP GET). Status answers are HTTP responses computed per request.
  Suites: products/revenue_recovery unittest exit 0 (`OK`), `PYTHONPATH=src` unittest exit 0 (`OK (skipped=11)`),
  node `--test` in `products/revenue_recovery/web` exit 0 (26 tests, pass 26, fail 0).
  (My first harness ran the node gate from the clone root and reported "Could not find test_app.mjs ...": path
  error in the harness, not a repository failure; re-run from `web/` passes.)

new @`4bdd647`
  No status/publish view function (`grep 'def status|def publish' --include='*.py'` -> 0 files). The only caches
  are `@lru_cache(maxsize=1)` zero-arg loaders of static authored assets
  (`app/studio/parameters.py:11` -> `web/data/human.json`; `app/studio/body_edits.py:13` ->
  `web/data/body_region_masks.json`). Nothing writes those files at runtime, so no mutable state feeds them.
  Suite: `pip install -e '.[dev]' && pytest -q -W error` exit 0; 467 passed, 14 skipped.

icarus-owner-actions @`c1fd07c0`
  No status/publish view function; the repo is the coordination bus (12 py / 50 md / 600 json).
  `python -m unittest discover -s tests -p 'test_coordination*.py' -v` exit 0 (Ran 35 tests, OK), then
  `python -m coordination_fabric validate` exit 1: **pre-existing**, not ours —
  `ValueError: unqualified paths require exactly one repo:
  coordination/events/2026/12/03/chatgpt-20261203-trading-risk-numeric-qualification/20261203T120507Z-handoff-trading-verification.json`
  written by the chatgpt session. Out of scope for this pass (owned by that session's note).

more-instructions-for-sol-and-astra-effort-swapping @`9725ba4`
  No status/publish function. Suite: `python -m unittest discover -s tests -v` exit 0; Ran 826 tests, OK.

icarus-causal-router @`3239192`
  No status/publish function. Suite: `compileall + unittest discover` exit 0; Ran 50 tests, OK.

aion-parallax-research @`60954aa`
  No status/publish function. Suite: `compileall + unittest discover` exit 0; Ran 24 tests, OK.

stacks-on-stacks @`f37cf0f`
  No status/publish function. Suite: `unittest discover -s tests -v` exit 0; Ran 64 tests, OK.

umbra-sovereign-worlds @`b18d8a1`
  No status/publish function (9 py files). Suite: `npm test` exit 0; node --test `pass 31, fail 0`.

icarus-csv-evidence-lab @`317b5262`
  No status/publish function. Suite: `pip install -e . && compileall && unittest discover` exit 0; Ran 17 tests, OK.

builds @`99787e10`
  No status/publish function. `node test.cjs` exit 0: `{"passed":22,"failed":0,"version":15}`;
  `DISH_STEPS=200 DISH_MAX_MS=20000 node worker.cjs` exit 0: `{"ok":true,"ran":200,...,"units":61}`.

all-of-the-build-as-they-are-as-of-2-13am-9-26-2026 @`c6fd858a`
  No status/publish function. `python tests/smoke.py` exit 0: `ALL V3 SMOKE CHECKS PASSED`.

No declared executable surface (cited, unchanged from the campaign):
  csv-data-multi-chart-type @`4585e1f` (3 files), multi-level-csv @`a441ec1` (13 files, zip+md),
  ideas-reality @`de18f9e` (326 md/json, no source), big-contracts-tracker @`0741679` (3 files),
  skills-scale-institutional-knowledge-using-copilot-spaces @`464afc9` (real gate exit 1: exercise grader,
  needs the exercise issue + GITHUB_TOKEN), skills-expand-your-team-with-copilot @`d26eb91` (event-scoped
  changed-files/gh workflows only). None has a view or a status surface.

What this changes about the Icarus standard
--------------------------------------------
- The stale-view defect class is **Icarus-only** among the 20 linked repositories. Everywhere else the
  read/derived surface is computed per request, which cannot go stale by construction.
- Because pushes are owner-blocked (`could not read Username`), the "reason at the test site" for those
  repositories cannot be committed there. The reasons live here, with the file:line evidence above, until the
  owner restores push credentials for them; then a one-line test-site note can be added verbatim.
- If a linked repository later adopts a cached published view, the Icarus contract (`tests_engine/
  test_workspace_api.py`: `STATUS_INPUTS_THAT_CANNOT_GO_STALE`, the 7-case republish test, the
  unchanged-input short-circuit and the concurrency test) is the template to port.
