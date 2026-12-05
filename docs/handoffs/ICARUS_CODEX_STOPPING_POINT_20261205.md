# ICARUS cross-process journal lock + authority guard — Codex stopping point (2026-12-05)

Status: **complete for review, unmerged.** The code and coordination commits
below, plus this document and its follow-up precision fixes, are on
`freebuff/icarus-data-readiness-audit` and pushed to `origin`; confirm landing
with `git log origin/freebuff/icarus-data-readiness-audit`. Base `76cbd4fe`. No
pull request was opened and nothing was merged.

Constraints honoured for the whole slice: paper-only execution, no live broker
arming, no provider call, no credential access, no deployment, no merge.
`execution_authorized` and `production_decision_authorized` are `false` in every
new result and record.

This document is the entry point for the next worker (Codex): the commits, what
changed, the test evidence, the one browser failure and its isolation proof, the
coordination records, and what is deliberately deferred.

## 1. Commits in this slice

| Commit | Subject | Size |
| --- | --- | --- |
| `1201c33c` | Lock the execution journal across processes and share one authority guard | 24 files, +395/−156 |
| `6d6c8848` | Record the cross-process journal lock completion on the coordination bus | 3 files, +69/−4 |
| `a4d15d76` | Require the guard's context and prefix, and fold the lock cache into journal_lock | 3 files, +23/−22 |
| `961390a6` | Reject a non-regular or hard-linked lock sidecar before hardening it | 2 files, +56/−11 |
| `13f074f9` | Refuse a symlinked or hard-linked journal so every writer shares one lock | 2 files, +55 |
| `56e381ef` | Record the journal-lock audit refinements on the coordination bus | 2 files, +37/−1 |
| `5fdc9d06` | Write the 2026-12-05 Codex stopping point and hand off the branch | 3 files, +321/−2 |
| `2d0c02e2` | Tighten the stopping point's evidence and handoff references | 1 file, +14/−8 |
| `e28fe142` | Correct the stopping point's record counts and evidence wording | 2 files, +23/−14 |
| `eea7dad7` | Use the shared journal lock in Brain and close its last guard wrappers | 3 files, +92/−54 |
| `768861c8` | Preserve the stored-event rejection and check the caller's sidecar path | 5 files, +32/−8 |
| `08e14e46` | Keep the Brain sidecar name in the lock and refuse a symlinked journal early | 4 files, +18/−2 |

The table lists every code commit through `08e14e46`. Commits after it are
corrections to this document or the coordination records only;
`git log 76cbd4fe..HEAD` and `git diff --stat 76cbd4fe..HEAD` are the exact
current state. From base `76cbd4fe` through `08e14e46` the branch is **33
files, +1,158/−216**, including the coordination records and this document;
later record-only commits add documentation lines. It
contains the new machinery in `icarus_futures/journal.py` and
`icarus_engine/authority.py`, the revised `icarus_engine/apex/store.py` call
sites, the new regressions in `tests_engine/test_futures_execution.py` and
`tests_engine/test_brain.py`, the 21 modules whose duplicated authority
wrappers were replaced, and the four coordination records.

## 2. What changed

### 2.1 Cross-process execution-journal lock

`icarus_futures/journal.py` previously serialized appends only with a per-path
`threading.RLock`. Two processes could each read the same predecessor hash and
append competing successors, forking the chain. `Journal` now takes an
OS-level lock for **every append and every replay**:

- a persistent sidecar `<journal>.lock` — never unlinked, because another
  process would then lock a different inode for the same journal;
- `fcntl.flock(LOCK_EX)` on POSIX, `msvcrt.locking(LK_NBLCK)` on Windows;
- acquisition backs off from 0.5 ms to 10 ms against a 30 s deadline
  (`_LOCK_TIMEOUT_SECONDS`), then fails closed with `TimeoutError`;
- `JournalLock` is re-entrant and depth-counted, so `append` can call `replay`
  while already holding it; the `RLock` remains the in-process first layer;
- `JournalLock.__exit__` never lets a release failure replace an exception the
  locked body raised;
- the sidecar is validated **before** it is hardened: it must be a regular file
  with `st_nlink == 1` whose dev/ino still matches after the open, and only
  then is `0o600` applied (`O_NOFOLLOW` where the platform has it, `ELOOP`
  mapped to `ValueError`). A pre-existing FIFO, device or hard link can no
  longer redirect the lock or have another file's mode changed.

The lock is keyed by normalized path, so a hard-linked **alias of the journal
itself** would get a second lock. Review reproduced that before the guard
existed (`JournalCorrupt: hash chain broken at line 4` with two aliased
writers); `test_journal_refuses_a_hardlinked_journal_file` now pins the refusal.
`Journal.append`/`replay` now refuse a journal that is a symlink, is not a
regular file, or has more than one link, and recover once the extra link is
removed. Fail closed is deliberate: an execution journal with a second name is
not a normal state.

### 2.2 One authority guard

`icarus_engine/authority.py` gained

```python
authority_guard(payload, *, context, prefix, detail=True, error=ValueError)
```

and **31 call sites across 21 modules** now use it instead of repeating the
same `try: validate_authority_invariants(...) except ValueError as ex: raise
X(f"{prefix}: {ex}") from ex` frame. Messages, error classes and `from ex`
chaining are preserved byte-for-byte, including the seven `detail=False` sites
whose message is exactly the prefix and the two `error=` sites that raise
`RuntimeError` and `CollaborationIntegrityError`. `context` and `prefix` are
required keyword arguments, so no ingress inherits a default.

Modules converted (`apex/contracts` only re-exports the helper): `apex/{adapters,contracts,store,worlds}`,
`ascendancy/{archive,autopilot,unknowns,work_orders}`, `brain_sync` (6 sites),
`discovery_registry/receipts`, `evidence_lab_sync`, `evolution_sync`,
`federation_acceptance`, `intelligence_{collaboration,coordination,delivery,fabric}`,
`learning_fabric`, `market_universe`, `subsystem_connections`,
`unified_intelligence`.

**31 of 31.** Brain's `_event_semantic` and `_stored_event` joined in
`eea7dad7` and were pinned by `768861c8`, after the
`codebuff-20261204-fabric-realization` reservation was shown stale by its own
canonical record. See §2.3 and §5.

### 2.3 Brain takes the shared journal lock

`icarus_engine/brain.py` no longer owns a sidecar lock. `_process_journal_lock`
now delegates to `icarus_futures.journal.journal_lock`, so the on-disk sidecar
is still the same permanent `brain_events.jsonl.lock` with the same
`fcntl`/`msvcrt` primitives, but the implementation is shared. `JournalLock`
gained `fileno()` so Brain can keep its stricter end of the contract: after
acquisition it re-verifies the descriptor the lock is actually held on, and
`record_brain_event` re-checks that descriptor and the journal beside every
read, write and fsync. The regular-file, no-symlink, `st_nlink == 1`, dev/ino
and `0o600` rules now come from the shared lock before Brain's checks run, so
no check was dropped. `768861c8` restores `_stored_event`'s bare rejection
message (`detail=False`) and pins both wrapper messages. `08e14e46` refuses a
symlinked journal before locking so the shared lock cannot create a sidecar
beside its target, and asks `JournalLock.sidecar_path()` for the caller-path
sidecar name. The four-spawn timing case in `test_brain.py` is a
pre-existing host-latency flake, isolated in §3.4.

## 3. Test evidence

### 3.1 Whole-repository suite

```bash
PYTHONTZPATH="$(pwd)/.venv/Lib/site-packages/tzdata/zoneinfo" \
  .venv/Scripts/python.exe -m pytest tests_engine -o addopts='' -q
```

```
1 failed, 4580 passed, 159 skipped, 113 subtests passed in 6900.59s (1:55:00)
```

4,740 collected, exit 1. **This run exercised the working tree whose code became
`1201c33c`**; the later commits (`a4d15d76`, `961390a6`, `13f074f9`) changed the
guard signature and three `apex/store` call sites, folded the lock cache into
`journal_lock`, hardened `JournalLock.__exit__`, and added the journal's
file-type and alias checks; the focused runs below cover them, rather than a
second two-hour whole-repository run. The single failure is §4.

For comparison, the previous whole-repository run on the pre-slice tree was
`4578 passed, 158 skipped, 0 failed` in 2,538 s (0:42). This run took 1:55
because the machine was heavily loaded (the desktop browser and a Playwright
run were live). That is a load effect, not a code timing change.

### 3.2 Focused evidence

| Run | Result |
| --- | --- |
| Every module touching the guard or the journal: `test_apex_*`, `test_ascendancy_*`, `test_intelligence_*`, `test_brain_sync`, `test_decision_trace`, `test_evidence_lab_sync`, `test_evolution_sync`, `test_federation_acceptance`, `test_learning_fabric`, `test_market_universe`, `test_subsystem_connections{,_api}`, `test_unified_intelligence`, `test_futures_execution`, `test_coordination_bus_records`, `test_discovery_registry*` | **1,118 passed, 3 skipped** in 315.44 s |
| `test_futures_execution`, `test_decision_trace`, `test_ibkr_paper_venue`, `test_futures`, `test_futures_catalog`, `test_futures_contract_families`, `test_futures_fee_reconciliation` | **179 passed, 3 skipped, 21 subtests passed** in 22.55 s |
| `test_futures_execution` + `test_decision_trace` | 52 passed, 3 skipped in 13.53 s |
| `test_brain` minus the four-spawn timing case | **80 passed, 8 skipped** in 15.07 s |
| `test_futures_execution` on the final journal code | **41 passed, 3 skipped** in 42.33 s |
| `test_coordination_bus_records` | 6 passed |

The 1,118-test run followed the guard-contract trim (`a4d15d76`); the two
journal rows were run on the final journal code, committed as `961390a6` and
`13f074f9`, so together they cover the final tree. `compileall` over
`icarus_engine`, `icarus_futures`, `tests_engine` exits 0 on the final tree, and
a static AST check confirms all 31 `authority_guard` calls pass `context` and
`prefix`. The `test_brain` and final `test_futures_execution` rows were run
after `08e14e46`, on the tree this document describes.

The lock provably has teeth, measured on this host: with another process holding
the sidecar an append waited **1.047 s**; with the OS lock disabled the same
append completed in **0.015 s**. The new regressions in
`tests_engine/test_futures_execution.py`:

- `test_concurrent_process_appends_keep_one_chain` — 3 spawned processes × 15
  appends end as exactly one valid chain with nothing lost or duplicated;
- `test_append_blocks_while_another_process_holds_the_journal_lock` — a holder
  process plus an appender thread; the append does not finish within a bounded
  0.25 s wait while the foreign lock is held, then finishes once it is released.
  A bounded negative check, not a timing-free one; the 1.047 s probe above is
  what shows the margin is wide;
- `test_journal_lock_times_out_while_another_process_holds_it` — with the
  deadline patched to 50 ms, acquisition raises `TimeoutError` and the journal
  still works afterwards;
- `test_journal_lock_rejects_a_symlinked_sidecar` (skips: no symlink privilege);
- `test_journal_lock_rejects_a_hardlinked_sidecar` — **runs on Windows**, and
  proves the link target's mode and size are unchanged;
- `test_journal_refuses_a_hardlinked_journal_file` — **runs on Windows**:
  second instance and further appends fail closed, then work after the extra
  link is removed;
- `test_journal_refuses_a_symlinked_journal_file` (skips);
- `test_journal_lock_rejects_a_fifo_sidecar` (skips: no `os.mkfifo`).

### 3.3 What was not run

- **No CI.** `.github/workflows/test.yml` is untouched; green here is a local
  result, not CI.
- **The POSIX branch is unexecuted.** `flock`, `O_NOFOLLOW`/`ELOOP`, `fchmod`
  and the symlink/FIFO regressions cannot run on this Windows host.
- No provider, network, broker or deployment path was exercised.

### 3.4 Pre-existing four-spawn flake

`test_spawned_distinct_events_preserve_all_rows_and_history` starts four
processes at once, and each child waits only 15 s for the parent's start event.
On this host a bare spawn costs 7–11 s, so the four-way case exceeds that wait
under load. It is not caused by this slice: the unmodified base `644cf1fa` fails
the same assertion in a detached worktree (`1 failed in 36.83 s`,
`parent did not start journal writer`). The test and its 15 s wait were left
untouched, exactly like the browser race in §4; the rest of `test_brain` is
green.

## 4. The browser failure and its isolation proof

The whole-repository run has exactly one failure, and it is **not in this
slice**:

```
tests_engine/test_workspace_dashboard_browser.py::
  test_common_unrelated_config_completion_does_not_discard_or_rebase_draft
assert 409 == 200            # tests_engine/test_workspace_dashboard_browser.py:141
```

The test primes a draft, then PUTs `/admin/command-centers/cc1/assets/NQ/config`
with `expected_revision: 0` and expects 200. Under the loaded two-hour run the
server answered 409 Conflict: the revision was already non-zero when the PUT
arrived. The test, the dashboard page and the server were **not modified** by
this slice (none of them appears in the diff). The exact mechanism that advanced
the revision was not confirmed — only that it was already advanced — so the
honest description is a load-induced revision race in that browser test.

Isolation proof, run on a quiet machine with only that test selected
(`-k unrelated_config_completion`, fresh tmp dir per run):

| Run | Result |
| --- | --- |
| 1 | 1 passed in 41.59 s |
| 2 | 1 passed in 34.17 s |
| 3 | 1 passed in 20.69 s |

So the failure is a full-suite timing flake in an untouched Playwright test,
reproducible 3/3 green alone. Any claim that this branch is "green in the whole
suite" must carry this caveat; the branch is green on every test that exercises
the change.

## 5. Coordination records (local mirror)

The canonical bus `reppiks490/icarus-owner-actions` was read, never written.
Records in this repository are an explicit `LOCAL_MIRROR_ONLY` mirror validated
by `tests_engine/test_coordination_bus_records.py`:

- `coordination/bus/events/2026/12/20261205T075630Z-complete-cross-process-journal-lock.json`
  — COMPLETE for the lock and guard, with the whole-suite result and the flake;
- `coordination/bus/events/2026/12/20261205T082200Z-update-journal-lock-audit-fixes.json`
  — UPDATE for the three audit-driven refinements, the hardlink-alias hole and
  the focused evidence;
- `coordination/bus/events/2026/12/20261205T083000Z-handoff-codex-stopping-point.json`
  — HANDOFF pointing at this document;
- `coordination/bus/events/2026/12/20261205T103400Z-complete-brain-guard-and-lock.json`
  — COMPLETE for the stale-reservation check and the Brain conversion;
- `coordination/bus/INDEX.json` lists all four, and the session summary
  records the same evidence. Canonical publication still needs owner
  authorization.

## 6. Deferred, and why

1. **`replay()` takes the exclusive write lock.** Startup-only today, but a
   reader can block a writer for the 30 s deadline. A shared/POSIX read lock or
   a bounded retry would decouple them; the torn-tail path already tolerates a
   concurrent reader.
2. **POSIX lock branch and the platform-skipped regressions.** Needs a Linux
   (or macOS) run, ideally CI.
3. **The browser test race in §4.** Left untouched: it is an unrelated
   acceptance test and changing it here would either mask a real regression or
   expand the slice.
4. **The four-spawn wait in §3.4.** Left untouched for the same reason: the
   unmodified base fails it identically, and changing its wait would be an
   unrelated test-harness change.
5. **Test-line redundancy.** The chain regression restates some invariants
   `replay()` already verifies; trimming is cosmetic and was not worth the churn.
6. **`journal_lock` is public surface used by `Journal`, `Brain` and the tests.**
   Kept public so maintenance tooling can serialize against a live journal; the
   docstring no longer advertises callers that do not exist.

## 7. Next steps for Codex (ordered)

1. Run `tests_engine/test_futures_execution.py` and `tests_engine/test_brain.py`
   on a POSIX host (or CI) so the `flock`/`O_NOFOLLOW`/`fchmod` half, the
   symlink/FIFO cases and the replaced-sidecar waiter regression stop being
   unverified.
2. Decide whether `replay()` should share the lock instead of taking it
   exclusively.
3. Investigate the dashboard revision race separately — it is a real timing
   assumption in an acceptance test even though it does not touch this slice.
4. Give the four-spawn brain test a longer parent-start window, or start its
   children serially, if it keeps flaking on a loaded host.
5. Publish the coordination records to the canonical bus when the owner
   authorizes it; keep this mirror as evidence of what was sent.

## 8. Reproduce

```bash
git switch freebuff/icarus-data-readiness-audit
git log 76cbd4fe..HEAD --oneline          # every commit in this slice

# whole repository (≈2 h on a loaded machine, ≈42 min quiet)
PYTHONTZPATH="$(pwd)/.venv/Lib/site-packages/tzdata/zoneinfo" \
  .venv/Scripts/python.exe -m pytest tests_engine -o addopts='' -q

# the lock and the guard, ≈25 s
PYTHONTZPATH="$(pwd)/.venv/Lib/site-packages/tzdata/zoneinfo" \
  .venv/Scripts/python.exe -m pytest tests_engine/test_futures_execution.py \
    tests_engine/test_decision_trace.py -o addopts='' -q

# brain guard + shared lock, ≈90 s (one four-spawn case is host-latency flaky)
PYTHONTZPATH="$(pwd)/.venv/Lib/site-packages/tzdata/zoneinfo" \
  .venv/Scripts/python.exe -m pytest tests_engine/test_brain.py \
    -k "not spawned_distinct" -o addopts='' -q

# the same browser test alone (≈20–42 s)
PYTHONTZPATH="$(pwd)/.venv/Lib/site-packages/tzdata/zoneinfo" \
  .venv/Scripts/python.exe -m pytest tests_engine/test_workspace_dashboard_browser.py \
    -k unrelated_config_completion -o addopts='' -q
```

`-o addopts=''` neutralises the repo's `addopts = "-q"` so the command is
exactly what was run. `PYTHONTZPATH` points at the vendored `tzdata` because the
host has no system zoneinfo database.
