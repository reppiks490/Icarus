# Source integrity and blind-spot tranche - Codex handoff

Date: 2026-12-04
Repository: `reppiks490/Icarus`
Branch: `codebuff/source-integrity-20261204`
Pull request: #525 "feat: enforce whole-fabric source integrity across every module"
Coordination session: `codebuff-20261204-source-integrity` on the owner-actions bus
Execution boundary: unchanged - no live broker arming, `execution_authorized=false`

## Where the work stopped

This is a deliberate stopping point, not an abandoned branch.

- Everything is committed and pushed; `origin/codebuff/source-integrity-20261204`
  equals local HEAD and both worktrees are clean.
- The branch sits on `origin/main` at `18ba53a4`, linear with no merge commits
  (count it with `git rev-list --count origin/main..HEAD`). It was rebased onto
  that base by the coordinating process on 2026-12-04 (11:10 local), after this
  file was first written. Before the rebase it carried a merge of an earlier
  main; the one conflict there was
  `icarus_mobile_gateway/server.py`, and the resolution -- main's outage backoff
  plus this branch's failure recording -- is what the rebase preserved, file for
  file. Do not go looking for the merge commit; it no longer exists.
- Local verification on head `6ae69e7e`: gate conformant (0 errors, 98
  warnings), 326 tests passed, 1 skipped across every affected suite. Every
  commit after it touches documentation only; confirm with
  `git diff 6ae69e7e..HEAD -- '*.py' '*.js' '*.yml' '*.json'`, which prints
  nothing.
- CI runs on each push; the `integrity` job (this branch's own gate) takes about
  20 seconds. Check the PR before merging; do not treat a saved run as current.
- No further code changes are planned in this tranche. The next useful work is
  listed under "Deliberately not done".

Merge is the owner's decision. The branch is ready for review; it is not
self-merging.

## What this branch does

One instrument plus a first debt payment, in four parts.

### 1. The gate - `icarus_engine/source_integrity.py`

One offline, deterministic pass over every Python and JavaScript file in the
repository. It never imports the code it inspects; it reads, parses and reports.

- 13 error rules with budget zero: syntax errors, compiler warnings, bare
  `except`, mutable defaults, unreachable code, `return` in `finally`, wildcard
  imports, unguarded `eval`, `os.system`, `shell=True`, identity comparison
  against literals, dead duplicate definitions, hardcoded credentials.
- 10 warning rules, ratcheted per rule **and** package in `WARN_CEILINGS`.
  A count may fall without a ledger edit; it may never rise.
- Single verdict owner: `Report.blocking_reasons()`. `--check`, the human report
  and the JSON summary all read it, so an exit code cannot disagree with the
  report.
- `--check` fails when JavaScript exists but was not verified. `--no-js` is the
  explicit way to accept that gap.
- Workflow: `.github/workflows/source-integrity.yml`.
- Full contract: `docs/ascendancy/SOURCE_INTEGRITY.md`.

Commands (from the repository root; `PYTHONPATH=.` matters on this machine):

```bash
PYTHONPATH=. python -m icarus_engine.source_integrity            # human report
PYTHONPATH=. python -m icarus_engine.source_integrity --check    # exit 1 if not conformant
PYTHONPATH=. python -m icarus_engine.source_integrity --json     # machine report
PYTHONPATH=. python -m icarus_engine.source_integrity --print-ratchet
PYTHONPATH=. python -m icarus_engine.source_integrity --print-coverage
```

Last measured output on the branch tip:

```text
source integrity: 735 files, 195147 lines (javascript syntax check: ok)
errors: 0   warnings: 98
vendored (byte-pinned, not editable): 2 findings suppressed (missing-module-docstring x2)
```

Warnings by rule: `silent-except` 83, `print-in-library` 8,
`async-without-await` 6, `dynamic-exec` 1.

The digest is deliberately not recorded here. The gate hashes file bytes, so a
CRLF checkout and the LF blob CI checks out give different digests for the same
source; compare digests within one checkout, never across machines.

### 2. Ledger and what it moved

`WARN_CEILINGS` in `icarus_engine/source_integrity.py` owns the numbers; print
them with `--print-ratchet`. This is the measured snapshot at handoff, not a
second copy to maintain:

```text
async-without-await : icarus_engine 2, tests_engine 4
dynamic-exec        : tests_engine 1
print-in-library    : icarus_engine 5, studies 2, tools 1
silent-except       : icarus_agent 1, icarus_bridge 10, icarus_engine 48,
                      icarus_futures 2, icarus_mobile_gateway 9,
                      icarus_plant 5, tests_engine 5, tools 3
```

Two categories were moved in this tranche and are worth knowing about:

- `missing-module-docstring` was cleared to **zero** and its ledger entry
  deleted, so a new module without a docstring breaches instead of joining a
  baseline. The only exceptions are the four byte-pinned vendored files below.
- The two former blind spots were fixed, not merely documented:
  `icarus_plant` `silent-except` 8 -> 5 and `icarus_mobile_gateway` 10 -> 9.
  `async-without-await` in `icarus_engine` fell 6 -> 2 when the fabric became
  thread-safe.

Regenerate the block with `--print-ratchet` after any intentional change; never
hand-edit a count to make a branch green.

### 3. The two blind spots

**Plant supervisor** (`icarus_plant/supervisor.py`, `icarus_plant/cli.py`)

- The maintenance loop used to drop ingest and status-write failures with
  `except Exception: pass`. `Plant.record_failure` / `record_success` now keep
  the last error per operation: message with exception class, count, `at`,
  `ok`, and `last_ok_at` after recovery.
- Every `status.json` carries `failures` and `degraded`; `ok` is false while any
  operation is degraded.
- `plant status` builds a fresh `Plant`, so it can never see what the loop
  observed. `cmd_status` merges `persisted_failures(root)` from `run/status.json`
  with its live service rows and prints each failure.
- A `status.json` that exists but cannot be read (truncated, non-object, or a
  `failures` value of the wrong shape) is reported as a failing `status_record`
  row and exits 1. A missing file is still "nothing published yet", not a
  failure.

**Mobile gateway** (`icarus_mobile_gateway/push.py`, `server.py`)

- `PushDeliveryStats` counts attempts, sent messages, failures, and keeps the
  last error with its exception class. `/healthz` publishes them plus the
  sampler's callback failure count under `notifications`.
- One failed alert no longer aborts the rest, and a raising notification sink no
  longer kills the snapshot sampler: the callback failure is counted instead of
  silently passed.
- Snapshot backoff came from main (outage backoff, cursor stability within an
  outage). **One addition belongs to this branch:** the
  error cursor used only `time.monotonic_ns()`, which is millisecond-granular on
  Windows, so two outages in one tick shared a cursor and a long-polling client
  missed the second. The cursor now carries an outage ordinal
  (`error-<ns>-<n>`); a frozen-clock test pins it. This is why
  `tests_engine/test_mobile_snapshot_backoff.py` has six tests instead of five.

### 4. `IntelligenceFabric` is thread-safe

`icarus_engine/intelligence_fabric.py` opened its SQLite connection
thread-affine, which forced four FastAPI routes to stay `async` to avoid
`sqlite3.ProgrammingError`. The fabric now:

- opens by path with `check_same_thread=False`;
- holds one `threading.RLock` and takes it in `_create_schema`, `publish`,
  `get`, `replay`, `query`, `inbox` and `close` (`thread` delegates to `query`);
- documents that a **caller-supplied connection keeps its own thread policy** -
  open it with `check_same_thread=False` if workers will use it.

Consequently `command_list_work`, `command_get_work`, `read_incident` and
`council_view` are plain `def`, and all eleven converted gateway routes run in
Starlette's worker threadpool. A counting-lock test asserts every public method
acquires the lock (a timing test passes even with the lock deleted); an
eight-thread test publishes and queries one fabric.

## Verification (copy-paste)

```bash
PYTHONPATH=. python -m icarus_engine.source_integrity --check
PYTHONPATH=. python -m pytest \
  tests_engine/test_source_integrity.py \
  tests_engine/test_plant.py \
  tests_engine/test_mobile_gateway.py \
  tests_engine/test_mobile_gateway_status_auth.py \
  tests_engine/test_mobile_snapshot_backoff.py \
  tests_engine/test_intelligence_fabric.py \
  tests_engine/test_intelligence_fabric_integrity.py \
  tests_engine/test_native_subsystem_sources.py \
  tests_engine/test_intelligence_command_plane.py \
  tests_engine/test_intelligence_gateway.py \
  tests_engine/test_intelligence_gateway_review.py \
  tests_engine/test_intelligence_gateway_security.py \
  tests_engine/test_intelligence_gateway_sse.py \
  tests_engine/test_intelligence_gateway_transport.py \
  tests_engine/test_intelligence_review_regressions.py \
  tests_engine/test_bridge_journal.py
```

Do not append `-q`: `pyproject.toml` already passes it, and a second one
(`-qq`) suppresses the summary line, so a green run prints no counts at all.

Last result on head `6ae69e7e`: **326 passed, 1 skipped in 55.26s**. The skip is
`tests_engine/test_plant.py::test_yahoo_launcher_uses_existing_install_and_ecosystem_assets`
(line 353), which calls `pytest.skip("PowerShell launcher executes on Windows
CI")` when `shutil.which("pwsh")` is `None`. The reason string is misleading:
the test needs PowerShell 7 on PATH and skips wherever it is absent, including
this Windows host. Treat it as a coverage gap, not a platform-only test.

Do **not** run the whole local `tests_engine` suite on this machine; it stalls
on Windows in unrelated network/process tests. Run the set above.

## Decisions that must not be undone casually

1. **The vendored exemption is severity-aware and path-exact.**
   `VENDORED_FILES` in `source_integrity.py` is exactly the four paths in
   `icarus_engine/native_subsystems/source_manifest.json`, asserted by a test.
   Those bytes must match upstream git blobs byte-for-byte
   (`tests_engine/test_native_subsystem_sources.py`), so **warnings** there are
   suppressed and printed as `vendored`; **errors are never suppressed**. An
   earlier commit in this PR added docstrings to two of those files and turned
   the engine job red - do not edit them. The `_divine/__init__.py` adapters are
   ICARUS-owned and are checked normally.
2. **Do not raise a ceiling to make a branch green.** Counts move down by fixing
   code and regenerating with `--print-ratchet`; up is a reviewed decision with
   a comment saying why.
3. **The gate's verdict has one owner.** Keep `blocking_reasons()` authoritative;
   do not compute conformance anywhere else.
4. **`--root <subdir>` measures but does not judge.** The ledger and the vendored
   list are repository-root-relative, so a subtree's ceilings will not match.
   This is documented in `--root --help` and in the doc.
5. **The PR body is ASCII-only.** `gh pr edit --body-file` on Windows has twice
   mangled non-ASCII text through a cp1252 round trip. Write ASCII, LF endings,
   and re-read the body with `gh pr view --json body` to confirm.

## Boundaries and ownership

This branch touched only its own scope. Other sessions in flight on
2026-12-04:

- `#522` owns `federation_index.py`.
- `#523` owns `subsystem_realization.py`, `brain.py`, `.github/workflows/test.yml`.
- `#524` owns UTF-8 I/O work.
- `#516` owns `restart_defaults.py` and `workspace_tools.py`.

`print-in-library` warnings in `workspace_tools.py` (5 of the 8) were left
untouched for that reason. `#485` is out of scope entirely.

On this machine, this branch lives in a separate worktree
(`%TEMP%\icarus-integrity`). The session worktree
(`.freebuff\worktrees\...`) holds **uncommitted work from other sessions** -
`restart_defaults.py`, `workspace_tools.py`, `docs/recovery/PRIME_AS_IS_RESTART.md`,
`subsystem_realization.py`, `docs/ascendancy/` and their tests. Do not commit or
revert those from this branch. The coordination bus worktree
(`%TEMP%\icarus-owner-actions`) is on branch
`codebuff/source-integrity-plan-20261204`.

## Deliberately not done (next tranches)

Ranked by value, each with a clean boundary:

1. **Split `icarus_engine/source_integrity.py`** (~1,600 lines) into rule
   definitions, report model, rendering and CLI. Mechanical, no behaviour change,
   deserves its own PR so review can diff module boundaries rather than lines.
2. **Pay down the 83 remaining `silent-except` sites**, one reviewed site at a
   time, lowering the ceiling by each. The doc names why the mass edit was
   refused: intent is only visible one site at a time.
3. **Optional:** a `notifications_health()` owner on the gateway context so
   `/healthz` does not compose two owners inline; and making `Plant.status()`
   point-in-time rather than one cycle behind on a recovered status write.

Not worth doing: collapsing `record_failure`/`record_success` into one helper,
and injecting a clock into the plant test. Both were reviewed and judged churn.

## Coordination trail

Bus repository `reppiks490/icarus-owner-actions`, branch
`codebuff/source-integrity-plan-20261204`. Events under
`coordination/events/2026/12/04/codebuff-20261204-source-integrity/`:

- `20261204T073923Z-plan-source-integrity.json` (2026-12-04 07:39Z) - PLAN: Add a deterministic, offline, CI-enforced source-integrity contract over every Python and JavaScript file in the fabric: 731 files and 193,660 lines...
- `20261204T094130Z-update-source-integrity.json` (2026-12-04 09:41Z) - UPDATE: Scope grew from building the gate to paying down the debt it measures, in the same PR (#525), after three review passes rejected the instrument-only...
- `20261204T152711Z-update-blind-spots-and-fabric-lock.json` (2026-12-04 15:27Z) - UPDATE: The two silenced handlers the integrity doc named as real blind spots are fixed in place of merely documented, and the route constraint they exposed...
- `20261204T160500Z-update-pin-exemption-and-status-reader.json` (2026-12-04 16:05Z) - UPDATE: Review pass two found a self-inflicted regression and two gaps, all fixed on head d03f3ff5.
- `20261204T164500Z-update-exemption-hardening.json` (2026-12-04 16:45Z) - UPDATE: Review pass three found two ways the previous fixes could lie, both closed on head 210b4119.
- `20261204T171500Z-update-count-correction.json` (2026-12-04 17:15Z) - UPDATE: Correction and two closing guards on head 1bfc64ec.
- `20261204T182000Z-handoff-source-integrity.json` (2026-12-04 17:20Z) - HANDOFF: Stopping point for PR #525 on head a64102e5, before the coordinating process rebased the branch.
- `20261204T173500Z-update-rebase-and-handoff-correction.json` (2026-12-04 17:35Z) - UPDATE: Head 6ae69e7e at this update: rebased onto main 18ba53a4, re-verified, handoff corrected.

Ordered by `at_utc`; the file names are labels.

Session record: `coordination/sessions/codebuff-20261204-source-integrity.json`.

## One honest caveat

The gate proves a file is well formed. It proves nothing about whether the
strategy is sound, the data is fresh, or an order is safe. The two blind spots
now leave records, but a record is not a repair of the upstream ingest problem
that produced it.
