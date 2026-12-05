# Whole-repository hardening — Codex handoff (2026-12-04)

Read `AGENTS.md` first for the federation, coordination and execution rules.
This handoff is the current entry point for the whole-repository hardening lane.

## Status

- Branch: `freebuff/icarus-reliability-audit-and-claim`
- Commit: `4e8ac75e` (the commit that introduced this handoff), pushed to
  `origin/freebuff/icarus-reliability-audit-and-claim`. Verify the remote head
  with `git ls-remote origin refs/heads/freebuff/icarus-reliability-audit-and-claim`.
- State: implemented, locally verified, committed and pushed.
- Execution authorization: `false`. Production decision authorization: `false`.
- No live broker arming, provider call, deployment, merge, reserved-path edit or
  Stage 2 implementation was performed.
- Coordination records were prepared and validated only in the local bus
  checkout. They were not published to the canonical bus remote in this
  session and are not claimed as published.

## What changed

The pass surveyed 627 Python files across every editable production package,
operator tool and test tree, plus 40 JavaScript files and 5,078 JSON documents.
It repaired:

- Dead imports, dead locals and re-exports (re-exports declared through
  `__all__`), including five pytest fixture imports restored and marked
  `# noqa: F401`.
- Eight shared mutable production class attributes annotated `ClassVar`; the
  byte-pinned vendored native source is exempt and was restored from HEAD after
  an accidental edit was caught by `test_native_subsystem_sources.py`.
- Self-comparison NaN checks replaced with `math.isfinite`/`math.isnan`.
- Exception chaining in `icarus_futures/contracts.py`,
  `icarus_futures/journal.py` and one restart-test assertion.
- Thirteen loop-variable overwrites (12 production, one ML test).
- The process-global event cache in `icarus_engine/trainers/dataset.py`,
  replaced by `@lru_cache(maxsize=1)`.
- The Windows capacity-refusal path in `icarus_engine/bounded_http.py`:
  already-buffered input is drained before the graceful close and socket guards
  are duck-typed, so a refusal delivers its 503 instead of an RST. Draining is
  bounded at 64 KiB; a larger unread body can still reset on close.
- Explicit environment gates for absent ML dependencies and unavailable Windows
  symlink privileges, instead of false failures.
- Test-harness timing headroom: the native-validation HTTP test now allows a
  5-second worker window (its two Git probes and the fixed worker share one
  bounded window), and the activation-runtime adoption test waits up to
  10 seconds for thread coordination. Product timeouts and assertions were not
  changed.
- Repository-wide AST invariants in `tests_engine/test_code_hygiene.py`:
  `ClassVar` for shared mutable class state (including initialized and
  qualified constructors), no self-assignment, no locale-dependent text IO,
  no production `assert`, no bare `except`, and no dynamic code/unsafe
  deserialization. The guard covers all production packages plus `tools`,
  `scripts` and `studies`.

The same working tree also contains the previously completed research-only
whole-system evolution fabric (`icarus_engine/evolution/`, its tests and docs)
and the Stage 2 plan. The evolution fabric is research-only; the Stage 2 plan is
`PLAN_ONLY_NOT_IMPLEMENTED` and still requires explicit authorization.

## Verification (fresh, final tree)

- Full local tree, 304 test files, 22 bounded shards:
  **4,503 passed, 305 skipped, 113 subtests passed, every shard exit 0**,
  runner reported `all shards passed`. Observed 2026-12-04T17:33:42Z.
  - Command:
    `python scripts/run_tests_sharded.py --basetemp C:/tmp/is --logdir C:/tmp/icarus-shards-final3`
  - The repo-owned runner covers every `test_*.py` under `tests` and
    `tests_engine` once, runs with `tmp_path_retention_policy=none`, and removes
    its marked temp child after each shard. The clean run preceded a
    temp-handling hardening that does not change test selection; the updated
    runner was revalidated with a smoke shard.
  - Per-shard logs: `C:/tmp/icarus-shards-final3/shard-01.log` … `shard-22.log`
    on the local host. They are not committed.
- `tests_engine/test_engine_server_bounds.py` and
  `tests_engine/test_ingress_resource_guards.py`: 13 passed.
- `tests_engine/test_code_hygiene.py`: 7 passed.
- Selected defect sweep (`F821`, `F822`, `F823`, `B006`, `B008`, `B904`,
  `B012`, `B015`, `B017`, `B020`, `PLW0602`, `PLW0603`, `PLW0642`, `PLW2901`)
  over every package including both test trees: clean.
- `py_compile` on changed modules, `git diff --check`: pass.
- `node --check` on all 40 JavaScript files (35 production, five `.cjs` test
  harnesses): pass.
- 5,078 JSON documents parse; the security scan found no `shell=True`,
  `os.system`, unsafe YAML loader or `except Exception: pass` in production.

### Skips are environment gates, not passes

The 305 skips include optional `numpy`/`xgboost` ML modules, 104 POSIX-only
corpus-intake tests (no-follow directory opens), 18 POSIX-only as-is launcher
tests (POSIX shell harness), 11 Windows-only private-intake tests, Windows
symlink-privilege cases, and optional Node/Chromium/Playwright,
cryptography/Databento/torch/fastapi, Python 3.10 rehearsal and
PowerShell-launcher cases. CI remains the cross-version and ML authority.

## Known remaining static findings

- Five Ruff findings in reserved `icarus_engine/strategy/pulse.py` and two
  unused imports in reserved `icarus_bridge` modules. Reserved paths were not
  edited.
- 112 `F811` findings in tests: imported fixture names shadowed by test
  parameters. Pytest needs the imports for injection; removing them breaks
  collection (the earlier F401 sweep demonstrated this).
- One `RUF012` in
  `icarus_engine/native_subsystems/_divine/nexus/source_health.py`. The file is
  byte-pinned by `source_manifest.json`; editing it would break provenance, so
  the hygiene guard exempts it.

## CI requalification (2026-12-05)

The first exact-head CI run (`bf04f876`, run `47390116080`) failed for two
dependency reasons that are independent of the hardening diff:

- `engine`: 39 tests across `test_bridge_ingress.py`,
  `test_intelligence_gateway_{security,sse,transport,review}.py`,
  `test_intelligence_command_plane.py` and
  `test_auth_boundary_failclosed.py` raised
  `TypeError: get_logger() takes 1 positional argument but 3 positional
  arguments (and 1 keyword-only argument) were given` at
  `fastapi/telemetry/_asgi.py:332`. CI resolved `fastapi 0.165.1` with
  `opentelemetry-api 1.46.0`; the green local venv had 0.165.0 with 1.45.3.
- `mobile`: `npx expo install --check` rejected `expo@57.0.31`,
  `expo-constants@57.0.22` and `expo-notifications@57.0.24` against the
  installed SDK 57 expectations.

### Root cause and pin

FastAPI 0.165.x declares `opentelemetry-api>=1.44.0` with no upper bound and
calls `opentelemetry._logs.get_logger("fastapi", __version__,
logger_provider, schema_url=...)` positionally. OpenTelemetry 1.46.0 moved the
implementation to `opentelemetry.logs` and made every parameter after `name`
keyword-only, so the pair raises on the first instrumented request; 1.46.1
restored positional compatibility. The `bridge` extra pins the verified line:
`fastapi>=0.165,<0.166` on Python 3.11+ (FastAPI 0.165 requires 3.11),
`fastapi>=0.162.5,<0.163` on Python 3.10, and
`opentelemetry-api>=1.44,<1.46` on every interpreter. Both FastAPI lines ship
the same telemetry call, so the OpenTelemetry bound is not conditional.

Reproduction in a clean venv outside the repository:

| Pair | Result |
| --- | --- |
| fastapi 0.165.1 + opentelemetry-api 1.46.0 | `TypeError` at `_asgi.py:332` on the first `TestClient` request |
| fastapi 0.165.0 + opentelemetry-api 1.46.0 | same `TypeError`; downgrading FastAPI alone is not a fix |
| fastapi 0.165.1 + opentelemetry-api 1.45.3 | `HTTP 200` |

`pip install -e ".[dev,bridge]"` from the pinned `pyproject.toml` resolves
`opentelemetry-api 1.45.3`, and all 39 test IDs that failed in CI pass in that
clean venv.

Checked with the installed Python 3.10.11 interpreter, the same resolution
installs `fastapi 0.162.5` with `opentelemetry-api 1.45.3` and serves
`HTTP 200`. FastAPI 0.162.5 carries the identical positional call, so the
OpenTelemetry bound must apply there too; 1.46.0 raises the same `TypeError`
on 3.10, while 1.46.1 serves 200.

### Python 3.10 correction

The first fix commit `943aa08b` made `engine` and `mobile` pass but broke
`engine-windows-python310-restart-setup`, because FastAPI 0.165 requires Python
3.11 and that job installs the `bridge` extra under 3.10. The conditional
requirements above keep 3.10 on the last FastAPI line that supports it and were
verified with a real 3.10 venv, not with pip's `--python-version` flag alone
(which filters `Requires-Python` but does not evaluate PEP 508 markers against
the target).

### Mobile

`npx expo install --fix`, with the lock regenerated by npm 10.9.2 (the npm
major CI uses), moved the project to `expo 57.0.34`,
`expo-constants 57.0.25` and `expo-notifications 57.0.26`. `npm ci`,
`expo install --check`, `tsc --noEmit` and both `expo export` targets pass
locally. The lock also carries the transitive Expo/CLI refresh those SDK
patches require, including major bumps in `glob`, `path-scurry` and
`regjsparser`; every changed package is either a root dependency in
`package.json` or reachable from the Expo SDK graph (`expo`/`expo-*` plus
`babel-preset-expo`), and the root dependency set matches `package.json`.

### Result

Run `47499894658` (run_number 8187) at `ec7633a0` finished `success`, and all
four jobs passed: `engine`, `engine-windows`,
`engine-windows-python310-restart-setup` and `mobile`. The intermediate run
`47497953646` at `943aa08b` passed `engine` and `mobile`, failed the 3.10
restart-setup step, and cancelled `engine-windows`; the conditional FastAPI
line fixed the 3.10 failure. A second full matrix, run `47507936718`
(run_number 8195), finished `success` with all four jobs on `ef7c22ed`.

Residual risk: the 3.10 job exercises the restart/setup path but never issues
an instrumented request, so the `fastapi 0.162.5` runtime pair is covered by
the local 3.10.11 venv rather than by CI. Closing that needs a change to
`.github/workflows/test.yml`, which this pass deliberately left untouched.

## Limits and stopping point

- CI at `bf04f876` failed on the dependency drift described above. The
  exact-head `tests` matrix at `ec7633a0` is green (run `47499894658`); the
  local Windows Python 3.11.9 suite remains the broader local evidence. The
  3.10 job never issues an instrumented request, so its FastAPI/OpenTelemetry
  runtime pair is verified locally only.
- The worktree had no canonical coordination-bus remote access; the local bus
  was updated and validated only.
- The federation's sibling repositories are not present in this worktree.
- Do not arm live execution, bypass authority gates, edit byte-pinned native
  sources, or implement Stage 2 without explicit owner authorization.

## Coordination

Local bus session: `freebuff-20261204-whole-repo-hardening` in
`reppiks490/icarus-owner-actions` at `/tmp/icarus-bus` on the local host.
Events and a terminal summary record the same evidence; `coordination_fabric
validate` reported `valid: true`. The records were not published to the
canonical bus remote.

## Next steps for Codex

1. Re-run the `tests` matrix on any later head; `ec7633a0` is green (run
   `47499894658`) and is the cross-version/ML authority.
2. Review the committed diff, especially `icarus_engine/bounded_http.py`,
   `tests_engine/test_code_hygiene.py`, the test timing headroom, and the
   research-only evolution fabric.
3. Keep `execution_authorized=false`; Stage 2 remains plan-only until the owner
   explicitly authorizes it.
4. Do not edit the byte-pinned native subsystem sources to satisfy lint.
