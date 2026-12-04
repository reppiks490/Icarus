# Whole-Repository Code Hardening

Status: implemented, locally verified and committed on 2026-12-04 on branch
`freebuff/icarus-reliability-audit-and-claim` at `4e8ac75e`; pushed to origin.
The remote branch head is the authority for push status.

This pass surveyed every Python package in the repository, plus the operator
scripts, tools, studies and static web assets. It removes dead code, closes
latent resource and typing defects, and converts one-off repairs into
repository-wide invariants. It does not change execution authority, arm a
broker, implement OMNIVISION v2 Stage 2, or modify any reserved path
(`.github/workflows/test.yml`, `pyproject.toml`, `LICENSE.md`, root
`README.md`, `icarus_engine/strategy/pulse.py`, `icarus_bridge/**`).

## Scope

- 627 Python files and about 175,000 lines across `icarus_engine`,
  `icarus_agent`, `icarus_control`, `icarus_futures`, `icarus_plant`,
  `icarus_mobile_gateway`, `icarus_bridge`, `tools`, `scripts`, `studies`,
  `tests` and `tests_engine`.
- 35 production JavaScript files plus five `.cjs` test harnesses (40 total),
  seven HTML/CSS assets, and 5,078 JSON documents.
- Ruff pyflakes and defect-class diagnostics, AST invariants, `compileall`,
  `node --check`, JSON parsing, and a security-pattern scan for shell
  execution, unsafe YAML loading, `except: pass`, missing HTTP timeouts and
  dynamically constructed SQL.

## Repairs

- Removed unused imports in editable production modules (re-export imports were
  kept and declared through `__all__`), 27 dead test imports and unused test
  locals, plus dead local calculations: two unused weighted-mean
  denominators in `sibyl.py`, an unused walk-forward cutoff, a leftover history
  filename prefix, and unused tuple unpackings in qualification and learning.
- Annotated eight shared mutable production class attributes with `ClassVar` so
  they cannot be mistaken for per-instance state. The one remaining mutable
  default is inside the byte-pinned vendored native source
  (`icarus_engine/native_subsystems/_divine/nexus/source_health.py`), which is
  intentionally not edited; the hygiene guard exempts it.
- Replaced self-comparison NaN checks with `math.isfinite`/`math.isnan`,
  preserving semantics while making the intent explicit.
- Added `__all__` to the `audit`, `events` and `failure` package re-exports.
- Fixed a leaked file handle in `icarus_plant/cli.py`, made `subprocess.run`
  calls state `check=False` explicitly, removed an unnecessary
  `list()` allocation before `sorted()`, removed a duplicate set member, removed
  a no-op self-assignment, merged duplicate `isinstance` calls, and made two
  implicit-optional annotations explicit.
- Replaced production `assert` statements in the OMNIVISION performance audit
  with explicit `RuntimeError` checks, so `python -O` cannot delete them.
- Bound every loop-captured closure variable found in tests to its
  per-iteration value, removing a latent stored-lambda bug in workspace
  performance routes.
- Fixed exception chaining in `icarus_futures/contracts.py`,
  `icarus_futures/journal.py` and one restart-test assertion, so failures
  preserve their cause instead of silently acquiring context.
- Renamed 13 loop variables that were overwritten inside their own loops (12 in
  production code, one in an ML test), removing a class of aliasing mistake.
- Replaced the process-global event cache in `icarus_engine/trainers/dataset.py`
  with `@lru_cache(maxsize=1)`, so seeded events cannot accumulate across a
  process lifetime.
- Hardened `icarus_engine/bounded_http.py` capacity refusal: already-buffered
  input is drained before the graceful close and socket guards are duck-typed,
  so a refused request with up to 64 KiB of already-buffered input receives its
  503 on Windows instead of an RST, and test doubles cannot raise
  `AttributeError`. Draining is bounded, so a larger unread body can still be
  reset on close.
- Restored the byte-pinned native `source_health.py` after an accidental edit
  was caught by `tests_engine/test_native_subsystem_sources.py`.
- Added explicit environment gates: optional ML modules (`numpy`/`xgboost`) skip
  when absent, and symlink-capability tests skip where Windows cannot create
  symlinks, instead of failing as if the code were wrong.
- Gave the native-validation HTTP cycle test explicit five-second worker
  headroom. Its two Git provenance probes and the fixed worker subprocess share
  one bounded window, and Windows process startup under concurrent load can
  exhaust the two-second production default before the worker starts. The test
  still asserts the full PASS, receipt and no-authority path.
- Raised two thread-coordination waits in the activation-runtime adoption test
  from three to ten seconds. They bound test scheduling, not product behavior;
  three seconds is not reliable on a loaded host.
- Five test imports that Ruff classified as unused are pytest fixtures injected
  as test parameters. They were restored and marked `# noqa: F401`; a one-off
  AST scan confirmed that no imported name used as a test parameter is missing.

## Invariants

`tests_engine/test_code_hygiene.py` now covers every production package and the
operator scripts/tools/studies trees, not only the original six. It also adds
two AST guards: shared mutable class attributes require `ClassVar` (including
initialized and qualified mutable constructor calls, `dict.fromkeys` and
comprehensions), and a variable may not be assigned to itself. `ctypes.Structure._fields_` is exempt because ctypes requires that
mutable class metadata. The byte-pinned vendored native source is also exempt:
its bytes are pinned by `source_manifest.json`, so editing it to satisfy the
lint rule would break the source-integrity contract.

Reserved paths are still scanned read-only; no reserved file was edited. The
remaining `F811` findings are test parameters that shadow imported fixture
names, not dead code: pytest needs the import for fixture injection, and the
parameter is how the test requests it. There are 112 such findings after the
duplicate import in `tests_engine/test_market_universe.py` was removed.

## Verification

- `py_compile` on every changed module: pass.
- Targeted Ruff defect classes (`F401`, `F841`, `F811`, `RUF012`, `RUF059`,
  `B018`, `B023`, `B033`, `PLR0124`, `PLW0127`, `RUF013`, `SIM101`, `SIM115`,
  `C414`, `PLW1510`) over every production package: the only remaining findings
  are five in reserved `icarus_engine/strategy/pulse.py`, two unused imports in
  reserved `icarus_bridge` modules, and one `RUF012` in the byte-pinned native
  source that must not be edited.
- Extended defect sweep (`F821`, `F822`, `F823`, `B006`, `B008`, `B904`,
  `B012`, `B015`, `B017`, `B020`, `PLW0602`, `PLW0603`, `PLW0642`, `PLW2901`)
  over every package including both test trees: clean after the final
  exception-chain and loop-variable fixes.
- `tests_engine/test_code_hygiene.py`: passed.
- `node --check` on all 40 JavaScript files (35 production, five test
  harnesses): pass.
- JSON parse over 5,078 documents: pass.
- Security scan: no `shell=True`, `os.system`, unsafe YAML loader, or
  `except Exception: pass` in production; every non-literal SQL statement is
  assembled from internal constants, generated placeholders, or quoted
  identifiers.
- The five fixture-import modules passed 55 tests after restoration, and an AST
  scan found no remaining missing fixture import. A broader post-restoration
  smoke batch over eight changed test modules passed 294 tests with 5 skipped.
- Targeted regression batches over every behavior-changing module and a second
  route/UI/import batch passed. Exact counts and commands are recorded only in
  `.icarus_loop/state.json` under `whole_repo_hardening` to avoid duplicated
  evidence drifting between documents.
- The `tests/` tree is included in the final sharded run with no failures;
  Windows symlink and private-intake cases skip explicitly.
- `tests_engine/test_engine_server_bounds.py` and
  `tests_engine/test_ingress_resource_guards.py`: 13 passed on the final tree.
- A single clean run of the final tree (`tests` plus `tests_engine`, 304 files)
  passed in all 22 bounded shards with no failures. Exact pass/skip counts,
  the per-shard logs, the test commands and the explicit skip gates are
  recorded in `.icarus_loop/state.json` under `whole_repo_hardening`, so this
  document cannot drift from the evidence. Earlier verification had one
  ingress-delivery failure and one test-harness timeout under a concurrent
  suite; both were fixed and their 14-file shards reran green before this run.
  CI remains the cross-version and ML authority. Shards use the repo-owned
  `scripts/run_tests_sharded.py` runner, which covers every test file once,
  disables failure-retention copies and removes its marked temp child after
  each shard.

## Limits

- `icarus_bridge/**` remains untouched by owner reservation; only its read-only
  hygiene coverage changed.
- The federation's separate repositories are not present in this worktree, so
  no sibling-repository file was edited.
- The work is committed on the branch named above; no merge, deployment,
  provider call, live arming or Stage 2 implementation was performed.
- Optional ML (`numpy`, `xgboost`) is absent from the local virtual
  environment; those tests skip and are not evidence of ML behavior. Windows
  symlink-capability tests skip without Developer Mode or administrator rights.
- Execution authorization and production-decision authorization remain `false`.
