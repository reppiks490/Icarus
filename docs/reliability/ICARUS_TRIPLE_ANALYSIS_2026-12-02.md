# ICARUS triple analysis — 2026-12-02

Whole-repository pass over `reppiks490/Icarus`, from its first commit to the current head,
run by RELIABILITY worker 3 of 4 on branch `freebuff/4b49acd7fe3c1274dd3f3872`.
Three independent analytic passes, six parallel disjoint-file workers, then three adversarial
audits of the combined result.

Scope limits honoured: `execution_authorized=false`; no broker arming, no live restart, no
trading-authority change, no provider collection, no merge. Reserved files
(`.github/workflows/test.yml`, `pyproject.toml`, `LICENSE.md`, root `README.md`) were not edited.

## 1. Method

| Pass | What it did | Scale |
|---|---|---|
| Mechanical | `ruff` bugbear/pyflakes/bandit/refactor selections plus an AST scan for locale-dependent IO, bare `except`, `eval/exec/pickle`, missing subprocess timeouts | 268 Python files, ~86k LOC, 298 initial findings |
| Semantic | Money/credential/state boundaries: SQL identifiers, token canonicalisation, text encodings on the owner's Windows host (cp1252 default), exception transparency, swallowed errors, crash/restart edges | ~70 hand-read modules, all 30 `S608` SQL sites, all 29 `S110` sites, all 40 text-IO sites |
| Adversarial | Tests for previously untested leaf modules, probing zero/negative/None/malformed boundaries; churn-weighted review of the three hottest files | 9 new test files, 48 new tests |

Churn hotspots, highest regression risk, all touched this pass: `icarus_engine/server.py` (141
recent commits), `icarus_engine/learning_fabric.py` (60), `icarus_engine/runtime.py` (58).

## 2. Defects found and repaired

### 2.1 Crash paths and silent wrong answers

| Defect | Fix |
|---|---|
| `runtime.py` used `Sequence` without importing it — `NameError` on the annotation path | import restored (pyflakes `F821` now zero) |
| Malformed forecast row raised `KeyError` and aborted the whole intelligence feed | row becomes an explicit `MALFORMED_FORECAST_ROW` unprojected entry; no raise |
| `result["claims"]` ignored `as_of` while `claim_count` filtered — counts and payload disagreed | returned claims now filtered by the same boundary |
| `HOLD.bars(0)` divided by zero; negative/NaN/Inf/string timeframes were accepted | `_positive_minutes` validation raises `ValueError` for every non-positive/non-finite/non-numeric timeframe |
| A 30-minute chart could ask about a hold shorter than the configured floor (`round(target/2)`) | horizon floor is `max(floor, target // 2)` |
| `intelligence_coordination.match(None)` raised `TypeError` | explicit `ValueError` |
| Production `assert`s vanished under `python -O`: feeds registry, brain sync, discovery registry, decomposition | replaced with explicit `ValueError` checks; hygiene test enforces zero production asserts |
| Late-binding closures in `events/calendar.py` could emit the last loop value | bound as default arguments (`B023` now zero) |

### 2.2 Portability — the owner runs Windows

40 text-mode `open`/`read_text`/`write_text` calls omitted `encoding`, so asset names, notes and
provider labels containing non-ASCII were decoded with cp1252 or corrupted. All 40 now declare
UTF-8, in `account_connections`, `process_identity`, `server`, `audit/run`, `trainers/*`,
`failure/losers` and the other affected modules. A repo-wide AST test (`test_code_hygiene.py`)
keeps the invariant, and a child process with `PYTHONUTF8=0` round-trips `café–NQ session`
through the restart-defaults and paper-workspace helpers.

### 2.3 Security and boundary hardening

- **SQL identifiers:** `apex/store.py` `id_field` is allow-listed, `failure/losers.py` quotes the
  chosen table, `discovery_registry/store.py` refuses non-identifier table names. All remaining
  `S608` sites were reviewed: values are parameterised, table names come from closed constants.
- **Archive intake:** `unzip_batches.py` now passes `--`, rejects option-like paths, and bounds
  the subprocess with `timeout=600`.
- **Exception chains:** 7 `raise ... from None` sites (`B904`) now preserve or deliberately
  suppress context in `cli`, `databento` and the mobile gateway auth.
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
34 passed   new coverage suites (feed, operator-duration, coordination)
 4 passed   test_code_hygiene.py
48 tests    in the 9 new files (collected)
101 passed, 1 skipped   test_dashboard_js.py + test_workspace_research_panels.py
174 passed              test_account_connections.py (+ panels, dashboard groups)
```

`ruff --select E9,F,B,PLE,PLW,S` over the three production packages: **zero** `F821`, `B023`,
`B904`, `S101`. Remaining findings are the reviewed/deferred classes below.

Each repaired defect was checked non-vacuously: remove only the new guard, watch the regression
fail, restore the file, compare sha256.

### Deliberately not changed

| Class | Count | Why |
|---|---|---|
| `B905` `zip()` without `strict` | 75 | `strict` raises on length mismatch; changing it alters runtime behaviour and needs per-site review |
| `F401` unused imports | 32 | several are intentional re-exports; bulk removal risks import breaks |
| `S110` silent cleanup | 11 | best-effort close/cleanup paths in feed shutdown; logging them adds noise without changing state |
| `S608` dynamic SQL | 30 | reviewed: identifiers are closed constants or allow-listed, values are bound |
| `S310`/`S603` | 27 / 12 | external provider URLs/subprocesses; all subprocess calls are argument lists, all urllib calls carry timeouts |

## 4. Residual risks and follow-ups

- **H1 (reserved):** `.github/workflows/test.yml` still lists tests manually per OS, so the nine
  new test files do not run on the Windows CI job until the workflow owner releases the
  reservation. The Windows-specific risks they cover are therefore verified locally only.
- **Bus publication:** the canonical `reppiks490/icarus-owner-actions` needs a push credential
  this worker does not have; the UPDATE event is staged in
  `coordination/outbox/reliability-ultra-3-20261201/`.
- **Environment-only gaps:** the Databento SDK is absent, `cryptography` is not in the dev
  extras (the three encrypted-store tests pass once it is installed), and `python3.10` on this
  host cannot see tzdata. None are product defects.
- **Deferred classes** in the table above; `zip(strict=True)` is the highest-value next sweep,
  ideally module by module with tests that assert equal lengths.
