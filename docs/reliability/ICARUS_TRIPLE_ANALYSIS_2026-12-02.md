# ICARUS triple analysis — 2026-12-02

Whole-repository pass over `reppiks490/Icarus`, from its first commit to the current head,
run by RELIABILITY worker 3 of 4 on branch `freebuff/icarus-reliability-audit-and-claim`.

Scope: the **production runtime** (`icarus_engine`, `icarus_mobile_gateway`, `icarus_plant`,
268 Python files / ~86k LOC) was read semantically; the **mechanical scan** covered all
604 tracked Python files / ~167k LOC, including `icarus_bridge`, `tools`, `studies` and the
test suites. Test files were mechanically checked but not semantically audited — they do not
run in production.

Three analytic passes, six parallel disjoint-file workers, then adversarial audits of the
combined result. Limits honoured: `execution_authorized=false`; no broker arming, no live
restart, no trading-authority change, no provider collection, no merge. Reserved files
(`.github/workflows/test.yml`, `pyproject.toml`, `LICENSE.md`, root `README.md`) were not edited.

## 1. Method

| Pass | What it did | Scale |
|---|---|---|
| Mechanical | `ruff` bugbear/pyflakes/bandit/refactor selections plus AST scans for locale-dependent IO, bare `except`, `eval/exec/pickle`, missing subprocess timeouts | 604 files, 298 initial findings |
| Semantic | Money/credential/state boundaries: SQL identifiers, token canonicalisation, text encodings on the owner's Windows host (cp1252 default), exception transparency, swallowed errors, crash/restart edges | ~70 hand-read production modules, all `S608` SQL sites, all `S110` sites, every text-IO site in non-test code |
| Adversarial | Tests for previously untested leaf modules, probing zero/negative/None/malformed boundaries; churn-weighted review of the three hottest files | 9 new test files, 69 new tests |

Churn hotspots, highest regression risk, all touched this pass: `icarus_engine/server.py` (141
recent commits), `icarus_engine/learning_fabric.py` (60), `icarus_engine/runtime.py` (58).

## 2. Defects found and repaired

### 2.1 Crash paths and silent wrong answers

| Defect | Fix |
|---|---|
| `runtime.py` used `Sequence` without importing it — `NameError` on the annotation path | import restored (pyflakes `F821` now zero) |
| Malformed forecast rows raised `KeyError`/`ValueError`/`TypeError` and aborted the whole feed; an empty class forecast was counted as projected with zero claims | full per-row schema validation (target enum, positive integer horizon, finite probability, parseable instants, string evidence, non-empty class mass), with projection wrapped per row; malformed rows become `MALFORMED_FORECAST_ROW` and the projected count counts rows that actually produced claims |
| `result["claims"]` ignored `as_of` while `claim_count` filtered — counts and payload disagreed | returned claims now filtered by the same boundary |
| `HOLD.bars(0)` divided by zero; negative/NaN/Inf/string timeframes were accepted | `_positive_minutes` validation raises `ValueError` for every non-positive/non-finite/non-numeric timeframe |
| A 30-minute chart could ask about a hold shorter than the configured floor (`round(target/2)`) | horizon floor is `max(floor, target // 2)` |
| `intelligence_coordination.match(None)` raised `TypeError` | explicit `ValueError` |
| Event forecasts encoded P(true) as confidence for both stances, so a false event was weighted 0.7 instead of 0.3 | negative-stance confidence is now `1 - p`, matching the learning fabric |
| Production `assert`s vanished under `python -O`: feeds registry, brain sync, discovery registry, decomposition, bridge tunnel reader | replaced with explicit `ValueError`/guards; hygiene test enforces zero production asserts |
| Late-binding closures in `events/calendar.py` could emit the last loop value | bound as default arguments (`B023` now zero) |

### 2.2 Portability — the owner runs Windows

Seven production text-mode `read_text`/`write_text` calls omitted `encoding`, so asset names,
notes and provider labels containing non-ASCII were decoded with cp1252 or corrupted; one
comment was actually corrupted during the sweep (`failure/losers.py`, now restored). All
production sites now declare UTF-8, as do 13 sites in `tools/` and `studies/`.
`tests` and `tests_engine` still contain 248 test-only sites (245 read/write calls and 3 bare `open` calls); those never run in the product.

A repo-wide AST test (`test_code_hygiene.py`) enforces the invariant across the six non-test
trees, and a child process with `PYTHONUTF8=0` round-trips `café–NQ session` through the
restart-defaults and paper-workspace helpers.

### 2.3 Security and boundary hardening

- **SQL identifiers:** `apex/store.py` `id_field` is allow-listed, `failure/losers.py` quotes the
  chosen table, `discovery_registry/store.py` refuses non-identifier table names. All remaining
  `S608` sites were reviewed: values are parameterised, table names come from closed constants.
- **Archive intake:** `unzip_batches.py` now passes `--`, rejects option-like paths, and bounds
  the subprocess with `timeout=600`.
- **Exception chains:** `raise ... from None` / `from ex` sites (`B904`) preserve or deliberately
  suppress context in `cli`, `databento`, mobile gateway auth and the bridge webhook.
- **Exception transparency:** `BaseException` catches narrowed to `Exception` in the intelligence
  gateway WebSocket/SSE paths; best-effort cleanups in `learning_fabric`,
  `research_brain_sync`, `engine_control`, `ascendancy/autopilot`, `possibility`,
  `commissioning` and `corpus` now log at DEBUG/WARN instead of vanishing.
- **Recovery:** 16 earlier reliability findings (R1–R16, H5) remain in force — refused starts are
  side-effect free, a refusal cannot stop the engine, relay framing is bounded, CSV symlinks are
  contained, plant birth tokens are enforced.

### 2.4 Test-integrity repairs found by the analysis

- `test_every_advertised_dashboard_command_has_a_ui_dispatch_case` matched `def serve_forever`
  and swallowed the whole server module, so `event-id`/`loop-id` **argument examples** were
  reported as dead commands. The registry is now captured at its real closing bracket; the test
  is meaningful again and passes.
- The linked-private-state research test assumed symlink privileges the Windows runner does not
  hold; it now skips with a clear reason instead of failing. The security assertion is unchanged
  and still executes on Linux CI.
- A short-lived test wrote real entries into the repository's `HANDOFF_LOG.md`; the pollution was
  reverted and the remaining encoding tests write only into `tmp_path`.

## 3. Verification

Executed on the Windows host with `.venv/Scripts/python.exe` (Python 3.11):

```
33 passed   new feed + hygiene suites (feed: 29, hygiene: 4)
69 tests    in the 9 new files (collected)
101 passed, 1 skipped   test_dashboard_js.py + test_workspace_research_panels.py
174 passed              test_account_connections.py (+ panels, dashboard groups)
840 passed, 3 failed, 5 skipped   consolidated runtime/feed/SQL/exception/plant/bridge suites
```

The 3 consolidated failures are environment-only: two restart-defaults tests need the
`python3.10` binary with tzdata (this host's 3.10 cannot see `America/New_York`) and one
The Databento doctor test is now isolated from SDK installation; its SDK-dependent skip is separate. The bridge `.env` test and the three
encrypted-store tests pass once the optional `python-dotenv` and `cryptography` packages are
installed (both were installed for this run).

`ruff --select E9,F,B,PLE,PLW,S`: **zero** `F821`, `B023`, `B904`, `S101` in every non-test
tree. Remaining findings are the reviewed/deferred classes below.

Each repaired defect was checked non-vacuously: remove only the new guard, watch the regression
fail, restore the file, compare sha256.

### Sweep status

| Class | Count | Why |
|---|---|---|
| `B905` `zip()` without `strict` | 0 (was 81) | **Resolved:** per-site review, 71 strict and 10 intentional non-strict; representative contracts tested |
| `F401` unused imports | 34 | several are intentional re-exports; bulk removal risks import breaks |
| `S110` silent cleanup | 0 (was 20) | **Resolved:** best-effort close/cleanup paths now log at DEBUG |
| `S608` dynamic SQL | 32 | reviewed: identifiers are closed constants or allow-listed, values are bound |
| `S310`/`S603` | 34 / 14 | external provider URLs/subprocesses; subprocess calls are argument lists, urllib calls carry timeouts |

**Update 2026-12-02:** the `B905` and `S110` classes above are now zero. All 81 `zip()` sites
were reviewed per site (71 strict, 10 explicit non-strict for adjacent pairs/short CSV rows),
and the swallowed cleanup paths now log at DEBUG. The full-suite evidence and the one strict
regression it caught (short CSV rows) are in `ICARUS_HISTORY_EXPANSION_2026-12-02.md`.

## 4. Residual risks and follow-ups

- **H1 (reserved):** `.github/workflows/test.yml` still lists tests manually per OS, so the nine
  new test files do not run on the Windows CI job until the workflow owner releases the
  reservation. The Windows-specific risks they cover are verified **locally only**; CI does not
  yet provide Windows evidence for them.
- **Bus publication:** the canonical `reppiks490/icarus-owner-actions` needs a push credential
  this worker does not have; the UPDATE event is staged in
  `coordination/outbox/reliability-ultra-3-20261201/`.
- **No configured git remote** in this worktree, so every reliability commit exists locally
  only. The branch is `freebuff/icarus-reliability-audit-and-claim`.
- **Environment-only gaps:** the Databento SDK and `cryptography` are absent from the dev extras (the Databento doctor contract is now tested with an injected spec),
  and `python3.10` on this host cannot see tzdata. None are product defects.
- **History expansion:** the follow-up pass over all 4,827 commits, the day-one bridge ingress
  and previously untested modules is recorded in `ICARUS_HISTORY_EXPANSION_2026-12-02.md`.
- **Deferred classes** in the table above; unused imports and reviewed dynamic SQL are the
  remaining non-test sweep candidates. `B905` and `S110` are closed.
