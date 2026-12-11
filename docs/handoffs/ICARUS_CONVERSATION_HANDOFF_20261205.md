# ICARUS conversation handoff - journal lock, authority guard, Brain conversion, CI and next steps

File: `docs/handoffs/ICARUS_CONVERSATION_HANDOFF_20261205.md`
Generated: 2026-12-05
Audience: the next ChatGPT/Codex session (or any AI unit) picking up this work.
Code branch: `freebuff/icarus-data-readiness-audit`
Code HEAD: `2b4b19b0abfb472999c162d33ea2a6cd0fd777cc`
Handoff branch: `handoff/icarus-conversation-20261205` (documentation only; this file)
Status: **code complete for review, pushed, unmerged, no pull request.**
Scope: **shareable export.** This document is committed on the doc-only branch `handoff/icarus-conversation-20261205`; the code-slice HEAD remains `2b4b19b0` and the code branch is unchanged. This is a documentation branch, not a code branch, and no PR is open.
Planning status: the latest user request was to propose follow-up work, not to implement it. Nothing in the "ranked follow-ups" section has been started.

## Contents

- [0. TL;DR](#0-tldr)
- [1. Original mission and ultimate objective](#1-original-mission-and-ultimate-objective)
- [2. Instructions, constraints and acceptance criteria](#2-instructions-constraints-and-acceptance-criteria)
- [3. Repositories, branch, environment and tools](#3-repositories-branch-environment-and-tools)
- [4. Executive timeline](#4-executive-timeline)
- [5. Completed implementations](#5-completed-implementations)
  - [5.4.1 Audit-driven refinements](#541-audit-driven-refinements-do-not-reintroduce-these-defects)
  - [5.6 Commit table](#56-commit-table)
  - [5.7 Changed file map](#57-changed-file-map)
- [6. Verification evidence](#6-verification-evidence)
- [7. CI status at HEAD (important correction)](#7-ci-status-at-head-important-correction)
- [8. Coordination state, reservation and PR](#8-coordination-state-reservation-and-pr)
- [9. Unresolved engineering issues and blockers](#9-unresolved-engineering-issues-and-blockers)
  - [9.1 Code/evidence issues](#91-codeevidence-issues)
  - [9.2 External or policy blockers](#92-external-or-policy-blockers)
- [10. Active workstreams at handoff](#10-active-workstreams-at-handoff)
- [11. Ranked follow-up work (latest work product; not implemented)](#11-ranked-follow-up-work-latest-work-product-not-implemented)
  - [11.1 Unblock the branch first](#111-unblock-the-branch-first-s-not-a-value-item)
  - [11.2 Ranked by value](#112-ranked-by-value)
  - [11.3 Later / watch](#113-later--watch)
- [12. Exact continuation instructions](#12-exact-continuation-instructions)
  - [12.1 Read first](#121-read-first)
  - [12.2 Verify state](#122-verify-state-before-touching-anything)
  - [12.3 Choose one workstream](#123-choose-one-workstream)
  - [12.4 Before modifying shared code](#124-before-modifying-shared-code)
  - [12.5 Run the checks](#125-run-the-checks)
  - [12.6 If fixing the mobile CI](#126-if-fixing-the-mobile-ci)
  - [12.7 After changes](#127-after-changes)
- [13. Files and modules a new session should know](#13-files-and-modules-a-new-session-should-know)
- [14. Claim ledger: verified vs attempted vs proposed](#14-claim-ledger-verified-vs-attempted-vs-proposed)
- [15. Glossary](#15-glossary)
- [Appendix A - exact branch/commit state](#appendix-a---exact-branchcommit-state)
- [Appendix B - test names added for the lock/guard slice](#appendix-b---test-names-added-for-the-lockguard-slice)
- [Appendix C - coordination records](#appendix-c---coordination-records)
- [Appendix D - reproduce commands](#appendix-d---reproduce-commands)
- [Appendix E - one-paragraph resume](#appendix-e---one-paragraph-resume)
- [Appendix F - verbatim and reconstructed user requests](#appendix-f---verbatim-and-reconstructed-user-requests)

This document is the entry point. It is intentionally redundant with
`docs/handoffs/ICARUS_CODEX_STOPPING_POINT_20261205.md` so that a session that can
read only one file still has the complete state. If both exist, the stopping
point is the formal handoff for the code slice; this document additionally
records the CI finding and the follow-up ranking produced at the end of the
conversation.

---

## 0. TL;DR

- The execution journal (`icarus_futures/journal.py`) now serializes every
  append and every replay across processes with a persistent OS-level lock on
  `<journal>.lock`: `fcntl.flock` on POSIX, `msvcrt.locking` on Windows. The
  in-process `RLock` remains the cheap first layer. The lock is re-entrant and
  depth-counted, backs off from 0.5 ms to 10 ms against a 30 s deadline, and
  fails closed with `TimeoutError`.
- The lock sidecar is validated before hardening: it must be a regular file,
  not a symlink, with `st_nlink == 1`, and the dev/ino identity is rechecked
  after the open. `O_NOFOLLOW` is used where available; `ELOOP` maps to
  `ValueError`; `0o600` is applied only on platforms with `fchmod`.
- The journal itself refuses a symlink, a non-regular file, or a hard-linked
  file on every append and replay. A hard-linked alias would otherwise get a
  second lock and fork the chain. That hole was reproduced before the guard
  existed (`JournalCorrupt: hash chain broken at line 4` with two aliased
  writers) and is now pinned by a regression.
- The duplicated authority re-framing `try/except` was consolidated into
  `authority_guard(payload, *, context, prefix, detail=True, error=ValueError)`
  in `icarus_engine/authority.py`. **31 call sites across 21 modules** use it;
  messages, error classes and `from ex` chaining are preserved byte-for-byte.
- `icarus_engine/brain.py` no longer owns a private sidecar lock. It delegates
  to `icarus_futures.journal.journal_lock`, gained `JournalLock.fileno()` and
  `JournalLock.sidecar_path()`, refuses a symlinked journal before locking,
  and keeps all of its stricter checks: regular-file, no-symlink,
  `st_nlink == 1`, dev/ino re-verification, `0o600`, and a journal/sidecar
  check before every read, write and fsync.
- The `codebuff-20261204-fabric-realization` reservation on `brain.py` was
  proven stale from the canonical records before the file was touched. PR #523
  is open at `0fee846b` but its `brain.py` hunks do not overlap the converted
  code.
- Verified local tests: focused suites green; `test_brain.py` 80 passed,
  8 skipped, 1 deselected (the pre-existing four-spawn timing case);
  `test_futures_execution.py` 41 passed, 3 skipped; `compileall` exit 0;
  an AST check confirms 31/31 guard calls pass `context` and `prefix`.
  The whole-repository run on the tree whose code became `1201c33c` was
  **4,580 passed, 159 skipped, 1 failed, 113 subtests, exit 1 in 6,900.59 s**.
  The single failure is an unrelated Playwright revision race, green 3/3 in
  isolation.
- **CI correction:** the stopping point says "No CI", which was true when it
  was written but is stale at HEAD. GitHub Actions run
  `47510472073` on `2b4b19b0` has the Ubuntu engine job (full `tests_engine`
  plus `tests/test_provider_corpus_intake.py`), `engine-windows`, and
  `engine-windows-python310-restart-setup` green. Only `mobile` failed, at
  `npx expo install --check`, because three Expo packages are behind the
  expected patch versions. The browser modules cannot run in that job without
  a Chromium install and should be treated as skipped, not passing.
- `execution_authorized` and `production_decision_authorized` remain **false**
  in every new result and record. No provider call, credential use, live
  broker arming, deployment, pull request, merge or canonical-bus write
  occurred (conversation-asserted; see 14.1).
- The latest work product is the ranked follow-up plan in section 11. The
  highest-value item is to put a statistical-validity gate at the
  paper-activation boundary, or explicitly cap the legacy study path as
  non-activatable. Nothing has been implemented.

---

## 1. Original mission and ultimate objective

### 1.1 The immediate task chain

The conversation covers three related user requests:

1. **Harden the ICARUS execution journal with an OS-level cross-process lock**
   and consolidate the duplicated authority `try/except` wrappers. The journal
   previously serialized appends only with a per-path `threading.RLock`, so two
   processes could read the same predecessor hash and append competing
   successors, forking the hash chain. The authority rule was duplicated at
   many ingress points with the same frame; the goal was one helper without
   changing any message, error class or exception chain.
2. **Check the `brain.py` fabric-realization reservation.** If clear or stale,
   convert Brain's last two authority wrappers and swap its private sidecar
   lock for the shared journal lock **without weakening its file checks**.
   Keep `execution_authorized` false and leave the branch unmerged.
3. **Propose the most valuable follow-up work now that the Brain guard/lock
   slice is at a stopping point**, including new ideas, ranked by value, without
   starting any of them.

### 1.2 The ultimate objective

ICARUS/AEGIS is a source-qualified research and evidence federation spanning
`reppiks490/Icarus` and `reppiks490/Icarus-engine`. It is being built toward:

- paper-only / shadow execution with live broker arming disabled;
- audit-grade, tamper-evident evidence and deterministic replay;
- empirical research validity (point-in-time data, holdouts, multiple-testing
  control, cost stress, robustness);
- explicit provider capability, entitlement, freshness and blocker states;
- cross-chat coordination through a canonical cooperation bus;
- no inference that credential presence, a green wrapper or a local test is
  proof of authentication, entitlement, freshness or production authority.

The journal lock and authority guard are foundational integrity work: they make
the execution evidence chain and the "never authorize live execution through a
nested payload" rule harder to break silently.

---

## 2. Instructions, constraints and acceptance criteria

### 2.1 Repository-wide instructions (AGENTS.md)

Every AI unit must treat `reppiks490/Icarus` and `reppiks490/Icarus-engine` as
one federation. There is no model-specific task ownership. Before substantial
work:

- read the canonical cooperation bus in `reppiks490/icarus-owner-actions`:
  `coordination/START_HERE.md`, `coordination/ACTIVE.md`,
  `coordination/collisions.json`, applicable `coordination/directives/`;
- create or resume a unique session;
- publish `PLAN` or `CLAIM` before modifying shared code, workflows, UI, data
  contracts or reserved paths;
- publish `WAITING` while CI/review/provider/dependency work is pending,
  `UPDATE` when scope changes, `HANDOFF` for takeover, and `COMPLETE` only with
  fresh verification evidence;
- do not silently overwrite a reserved path; choose another boundary or
  cooperate explicitly.

For data/evidence claims, read `docs/AI_DATA_ACCESS.md`,
`GITHUB_NATIVE_DATA_FEDERATION.md`, and the Engine-side manifest, federation,
handoff, gap-ledger and `data_health.json` files. GitHub Actions Secrets are
the credential authority; never copy plaintext keys between accounts, chats,
repos, logs or artifacts. Credential presence is not authentication,
entitlement, collection, freshness or consumption. Provider ownership stays
bounded: this repository is preferred owner for Intrinio; the Engine is
preferred owner for the other shared K1 providers. Preserve
`STANDBY_PREFERRED_OWNER` and bounded failover.

**Execution boundary:** live broker arming is disabled by current owner
direction. Research, replay, paper/shadow execution, adapters, validation and
UI may be built and tested, but do not arm live execution, bypass execution
gates, or reinterpret paper connectivity as live authorization. A slow CI job
is not a reason to go silent; record `WAITING` and continue non-conflicting
work.

### 2.2 Task-specific constraints from the user

- Preserve paper-only execution and live-disabled behavior.
- No live arming, broker/provider calls, secrets, deployment or merge.
- Keep `execution_authorized=False` and
  `production_decision_authorized=False` everywhere.
- Do not modify `pyproject.toml`, `.github/workflows/test.yml`, `LICENSE.md`
  or `README.md`.
- Code work only on `freebuff/icarus-data-readiness-audit`; the handoff
document is published on the separate doc-only branch
`handoff/icarus-conversation-20261205`.
- Read the coordination bus before claims; never silently overwrite reserved
  paths.
- Keep the branch unmerged.
- The final planning request explicitly said **without starting any of them**.

### 2.3 Process instruction from the harness (not user wording)

- The final planning turn ran under an ultra-effort system instruction: audit
  with `freebuff-auditor`, one at a time, at most three; fix what each names
  that is worth making; the final message is the result. It does not create a
  standing task requirement and is not one of the user's constraints.

### 2.4 Acceptance criteria for the code slice

- Two processes appending to one journal must produce exactly one valid hash
  chain, with nothing lost or duplicated.
- A contended lock must not write anyway; it must fail closed after a bounded
  wait.
- The sidecar and journal must resist symlink, hard-link, FIFO and
  non-regular-file attacks; mode hardening must not be applied to somebody
  else's inode.
- Brain's file checks must be at least as strict as before the shared-lock
  swap. No check may be dropped.
- All 31 authority guard call sites must pass `context` and `prefix`; messages,
  error classes and `from ex` chaining must be preserved byte-for-byte,
  including the `detail=False` and `error=` sites.
- Focused tests, `compileall` and the guard AST check must pass; the whole-suite
  failure must be isolated and explained.
- The branch must be pushed unmerged, clean, with no PR, and the stopping point
  plus bus mirror must be consistent.
- No provider/credential/live/deploy/merge action.

### 2.5 Acceptance criteria for the planning deliverable

- A ranked list of follow-up work, including new ideas not previously discussed.
- Distinguish verified facts from proposals.
- Do not implement anything.
- Be specific about evidence, effort, risk and a bounded first step.

---

## 3. Repositories, branch, environment and tools

### 3.1 Repository and branch (canonical current state)

| Item | Value |
| --- | --- |
| Repository | `reppiks490/Icarus` |
| Engine repository | `reppiks490/Icarus-engine` - not modified in this slice; no branch/HEAD state captured |
| Remote | `https://github.com/reppiks490/Icarus.git` |
| Code branch | `freebuff/icarus-data-readiness-audit` |
| Handoff branch | `handoff/icarus-conversation-20261205` - documentation only; contains this file; no PR |
| Base for this slice | `76cbd4fe` (`Harden authority ingress and the execution journal`) |
| Earlier base for the authority/journal slice | `9ad65b94` (`Publish the evidence-complete Codex export`) |
| HEAD | `2b4b19b0` |
| Remote branch | `origin/freebuff/icarus-data-readiness-audit` == HEAD |
| Working tree | clean on the handoff branch; before the doc commit, the code branch had only this untracked file |
| PR | none (`gh pr list --head ... --state all` returns `[]`) |
| Merge | not performed |
| Commits in slice | 17 from `76cbd4fe` to HEAD |
| Diff size | 33 files, +1,170 / -217 |

The worktree path on the host is:

```
C:\Users\tripl\.freebuff\worktrees\8253b774\1491c9d42fc1618e038950cf687d2b15dc96843cb2ac1f40
```

Terminal commands run in Git Bash on Windows, not cmd.exe or PowerShell. Use
POSIX syntax (`ls`, `mv`, `rm`, `cp`, `grep`), forward slashes, and
`PYTHONTZPATH="$(pwd)/.venv/Lib/site-packages/tzdata/zoneinfo"` for
timezone-dependent tests because the host has no system zoneinfo database.

### 3.2 Python/test environment

- `.venv` exists in the worktree.
- Python is invoked as `.venv/Scripts/python.exe` from Git Bash.
- The repository's `pyproject.toml` has `addopts = "-q"`; all evidence commands
  below use `-o addopts=''` so the command is exactly what was run.
- Optional Databento extra, Playwright Chromium, etc. are installed on this
  host when needed. Browser tests are optional and self-skip when Chromium or
  symlink privileges are absent.
- `gh` CLI 2.103.2 is installed and authenticated with `repo` scope. The
  canonical bus is readable but publication is not authorized.

### 3.3 CI

Workflow: `.github/workflows/test.yml` (untouched; reserved).

Jobs:

- `engine` - Ubuntu, Python 3.11, `pip install -e ".[dev,ml,bridge,databento]"`,
  `python -m pytest tests_engine tests/test_provider_corpus_intake.py -q`.
- `engine-windows-python310-restart-setup` - Windows, Python 3.10, venv and
  `bash scripts/start-as-is.sh --setup --help`.
- `engine-windows` - Windows, Python 3.11, selected test modules plus plant
  setup and mobile CLI checks.
- `mobile` - Ubuntu, Node 22.13, `npm ci`, `npx expo install --check`,
  `npm run typecheck`, iOS and Android exports.

The workflow triggers on every push and pull request. Run
`47510472073` on HEAD `2b4b19b0` is the authoritative CI evidence at the time
of this handoff. See section 7.

### 3.4 Tools and agents used

- `read_files`, `code_search`, `glob`, `list_directory`, `write_file`,
  `str_replace` for repository inspection/editing.
- `run_terminal_command` in Git Bash for git, pytest, `gh`, `grep`, etc.
- `gh` for read-only CI and PR status.
- `freebuff-auditor` (spawned through `spawn_agents`) for three audit passes on
  the code slice and, separately, three on the planning deliverable. Their
  precision corrections are reflected in section 11.
- No external integration (Gmail, Slack, Notion, Linear, Postgres, etc.) is
  connected. No provider API was called. No credential was read.
- The `@Superpowers` mention in the final request did not resolve to a cloud
  skill in this environment. The repository's `.superpowers/` directory
  contains only an unrelated progress ledger for a prior plan, so there was no
  Superpowers-specific export format; this Markdown handoff is self-contained.

---

## 4. Executive timeline

### 4.1 Before this slice: 2026-12-04 authority + journal hardening

Commit `76cbd4fe` is the base of the current slice. It contains the first
authority-ingress and journal-hardening pass documented in
`docs/handoffs/ICARUS_CODEX_STOPPING_POINT_20261204.md`:

- `icarus_engine/authority.py` with `AUTHORITY_FLAGS`,
  `authority_violations(payload)` and
  `validate_authority_invariants(payload, context=...)`;
- recursive detection of `execution_authorized` and
  `production_decision_authorized` at any nesting depth, with cycle detection;
- a value is valid only as literal `False`; `0`, `"false"` and `None` are
  rejected;
- ingress coverage across APEX, ASCENDANCY, intelligence, federation,
  evidence/research, market data, decision trace, etc.;
- an ordering rule: run domain-specific structural checks **before** the
  generic recursive sweep so canonical reason codes
  (`AUTHORITY_EXPANSION`, `KIND_CONFUSION`, `INVALID_SOURCE_CLOCK`,
  `SCHEMA_MISMATCH`, `SOURCE_NOT_ELIGIBLE`, ...) are not shadowed;
- crash-safe journal append/replay with in-process `RLock`, constructor replay,
  tail-signature capture, torn-tail repair and strict mid-file corruption;
- three ingress-point repairs and regressions for nested authority in
  `UnifiedIntelligenceSpine.ingest()`, `federation_acceptance.validate_receipt()`
  and `intelligence_collaboration._validate_envelope()`;
- `ApexStore.integrity_status()` dynamic discovery of persisted JSON columns;
- the 2026-12-04 stopping point records a final whole-repository run of
  **4,578 passed, 158 skipped, 113 subtests, 0 failed in 2,538.41 s**, plus the
  five failures found and fixed during that pass.

The five 2026-12-04 failures (two tests in the first bullet) were:

1. `test_brain_historical_context_v2.py::test_document_fixtures_fail_closed_with_their_frozen_reason[document_authority_expansion]`
   and
   `test_brain_historical_context_v2.py::test_research_context_live_projection_rejects_bad_clock_authority_and_kind_confusion`:
   the recursive sweep ran before the structural checks and replaced the frozen
   `AUTHORITY_EXPANSION` reason. Fix: structural checks first, sweep as a
   backstop via `_reject_nested_authority()`.
2. `test_coordination_bus_records.py::test_event_records_are_valid_and_bound_to_a_session`:
   the new mirror events lacked the required `paths` array. Fix: add the real
   touched paths.
3. `test_coordination_bus_records.py::test_index_lists_every_mirrored_record`:
   a duplicate session record broke the one-session mirror model. Fix: fold the
   workstream into `freebuff-20261201-data-worker-1` and remove the duplicate.
4. `test_subsystem_connections_browser.py::test_subsystems_reject_foreign_authorized_or_stale_frames[changes0]`:
   a Playwright setup click timed out under load. Fix: raise the actionability
   timeout to 90 s; no assertion changed.

That base still had the limitation "cross-process journal appends are not
locked" and one deferred Brain reservation.

### 4.2 2026-12-05 morning: cross-process journal lock + shared authority guard

Commit `1201c33c` (24 files, +395/-156):

- `JournalLock` and public `journal_lock(path)` in
  `icarus_futures/journal.py`;
- persistent `<journal>.lock` sidecar, OS lock, re-entrancy/depth counting,
  interrupt-safe enter, release-safe exit, 30 s deadline;
- `authority_guard(...)` in `icarus_engine/authority.py` and 29 initial call
  sites across 20 modules;
- new regressions in `tests_engine/test_futures_execution.py`.

Follow-up commits:

- `a4d15d76` - require `context` and `prefix` keyword arguments; fold the lock
  cache into `journal_lock`; 3 files, +23/-22.
- `961390a6` - reject a non-regular or hard-linked sidecar before hardening;
  `O_NOFOLLOW`, dev/ino recheck, `fchmod(0o600)` only after validation; 2
  files, +56/-11.
- `13f074f9` - refuse a symlinked or hard-linked journal so every writer shares
  one lock; hardlink alias regression; 2 files, +55.
- `6d6c8848`, `56e381ef` - coordination records for the lock and audit fixes.
- `5fdc9d06` and four doc-precision commits (`2d0c02e2`, `e28fe142`,
  `7f6be3eb`, `644cf1fa`) - the 2026-12-05 stopping point and corrections.

Whole-repository run on the tree whose code became `1201c33c`:

```
1 failed, 4580 passed, 159 skipped, 113 subtests passed in 6900.59s (1:55:00)
```

4,740 collected, exit 1. The one failure is
`tests_engine/test_workspace_dashboard_browser.py::test_common_unrelated_config_completion_does_not_discard_or_rebase_draft`
at line 141: a config PUT with `expected_revision: 0` returned HTTP 409
because the page's own autosave had already advanced the revision under load.
The test, dashboard and server are untouched by the slice; the test passes 3/3
in isolation (41.59 s, 34.17 s, 20.69 s).

### 4.3 2026-12-05 late morning: stale Brain reservation + shared Brain lock

- Read the canonical bus and the `codebuff-20261204-fabric-realization`
  session. It started `2026-12-04T06:00:00Z`, had
  `stale_after_minutes: 240`, and its last event was
  `2026-12-04T06:36:20Z-update-contract-shipped`. The canonical `ACTIVE.md`
  generated `2026-12-04T16:20:38Z` already marks it **STALE/RECLAIMABLE** with
  no reserved targets. `coordination/collisions.json` is empty.
- PR #523 remains open at `0fee846b`; its `brain.py` hunks touch only the
  subsystem-realization import, `_subsystem_rows` and `brain_snapshot`, not
  the guard or lock.
- `eea7dad7` - Brain's `_event_semantic` and `_stored_event` use
  `authority_guard`; `_process_journal_lock` delegates to `journal_lock`;
  `JournalLock.fileno()` added; all four mid-body journal/sidecar checks kept;
  `_PROCESS_LOCK_TIMEOUT_SECONDS` and `import time` removed. 3 files,
  +92/-54.
- `81dca940` - bus/summary record of the stale reservation and conversion;
  4 files, +127/-43.
- `768861c8` - restore `_stored_event`'s bare rejection message
  (`detail=False`), pin both wrapper framings, check the caller's sidecar path
  (not the lock's normalized one) so a symlinked parent cannot be resolved
  away. 5 files, +32/-8.
- `08e14e46` - keep the Brain sidecar name (`brain_events.jsonl.lock`) via
  `JournalLock.sidecar_path()`, refuse a symlinked journal **before** locking
  so no sidecar is created beside the target, and assert no sidecar appears
  beside an external target. 4 files, +18/-2.
- `3052d5ce`, `2b4b19b0` - reconcile the stopping point and bus with the final
  code commit and name the Brain slice.

### 4.4 2026-12-05 final turn: CI check + ranked follow-up plan

- Checked the real GitHub Actions runs rather than trusting the "No CI"
  sentence. Run `47510472073` on HEAD shows engine/Ubuntu, engine-windows and
  Python 3.10 green; mobile red on Expo patch drift.
- Read the queue/qualification/activation paths and discovered the legacy
  `research.py` path can reach paper activation without the newer
  statistical-validity gate.
- Read the other append-only ledgers and discovered that `DecisionTrace`,
  `QualificationLedger` and `CommissioningLedger` use thread-only locks; the
  execution journal/Brain fix did not cover them.
- Produced the ranked follow-up plan (section 11). No code was changed for
  this planning turn.

---

## 5. Completed implementations

### 5.1 `icarus_futures/journal.py` - cross-process lock and journal integrity

#### 5.1.1 Public surface

- `GENESIS = "0" * 64`
- `JournalCorrupt(RuntimeError)`
- `JournalLock`
  - `__init__(path)`: normalizes with
    `os.path.normcase(os.path.realpath(os.path.abspath(path)))`, stores
    `path`, `lock_path = path + ".lock"`, thread `RLock`, `_fd`, `_depth`.
  - `__enter__`: acquires the thread lock; if already at depth, increments and
    returns. Otherwise claims depth 1 **before** the blocking open so a signal
    during the wait unwinds the descriptor and count together.
  - `__exit__`: decrements; releases the descriptor and OS lock at depth 0;
    never lets a release failure replace an exception raised by the locked
    body.
  - `fileno()`: returns the descriptor the OS lock is held on while acquired;
    raises `RuntimeError("journal lock is not held")` otherwise.
  - `sidecar_path(journal_path=None)`: returns `abspath(journal_path) + ".lock"`
    when given, else this lock's sidecar. This exists so Brain can check the
    caller's exact path before normalization.
- `journal_lock(path)`: returns the cached `JournalLock` for the normalized
  path, guarded by `_LOCKS_GUARD`. Public so tests/maintenance tools can
  serialize against a live journal.
- `Journal`
  - constructor creates parent dirs, gets the shared lock, and runs replay +
    tail-signature capture under the lock.
  - `append(kind, payload)`: under the lock, checks the journal file,
    synchronizes from disk, repairs a torn tail if needed, ensures a final
    newline, computes `body = {kind, payload, prev}`, writes one JSON line with
    the SHA-256 of the canonical body, flushes and `os.fsync`s, updates
    `last_hash` and `_tail_signature`.
  - `replay()`: under the lock, checks the journal file, parses lines, verifies
    structure (`kind` str, `payload` dict, `prev` str, `hash` str), recomputes
    the canonical hash and chain, sets `torn_tail` for an unparseable final
    line, raises `JournalCorrupt` for an unparseable mid-file line or a hash
    break, returns records.
  - `_repair_torn_tail()`: truncates an uncommitted final fragment, including
    trailing blank lines, a partial record that ends in a newline, and a file
    that only ever contained one partial record. It fsyncs the truncation.
  - `_ensure_final_newline()`: newline-terminates a valid unterminated final
    record before the next append so two records cannot be concatenated.
  - `_signature()`: `(st_size, st_mtime_ns)` or `None`.

#### 5.1.2 Lock implementation

- `_try_os_lock(fd)` seeks to 0 and takes `msvcrt.locking(fd, LK_NBLCK, 1)` or
  `fcntl.flock(fd, LOCK_EX | LOCK_NB)`.
- `_release_os_lock(fd)` seeks to 0 and unlocks.
- `_is_contention(error)` is `EACCES` on Windows and `EAGAIN`/`EWOULDBLOCK` on
  POSIX.
- `_open_locked_file(path)`:
  - reject `os.path.islink(path)` before open;
  - open `O_RDWR | O_CREAT | O_NOFOLLOW` (where available) with mode `0o600`;
  - map `ELOOP` to `ValueError`;
  - `fstat`: must be a regular file, `st_nlink == 1`;
  - `lstat` again: must not be a symlink and must have the same
    `(st_dev, st_ino)`, else `ValueError("... changed while opening")`;
  - `fchmod(fd, 0o600)` only where `fchmod` exists (not Windows);
  - poll the OS lock from 0.5 ms doubling to 10 ms against `_LOCK_TIMEOUT_SECONDS
    = 30.0`; on deadline raise `TimeoutError("execution journal is busy: ...")`;
  - on any `BaseException`, close the descriptor before re-raising.
- The sidecar is never unlinked: another process would then lock a different
  inode for the same journal.

#### 5.1.3 Journal file validation

`_check_journal_file(path)`:

- missing file is fine (the next append creates it);
- symlink -> `ValueError("execution journal must not be a symlink: ...")`;
- non-regular -> `ValueError("execution journal must be a regular file: ...")`;
- `st_nlink != 1` -> `ValueError("execution journal must not have hard links:
  ...")`.

It runs on **every append and every replay**, not only construction, so a link
created later cannot slip past. The journal refuses a hard-linked alias because
the lock is keyed by normalized path: two aliases of one inode would get two
locks.

#### 5.1.4 Why the hardlink alias mattered

The hardlink alias hole was reproduced before the file-type guard existed:
two writers through two different names of the same inode produced
`JournalCorrupt: hash chain broken at line 4`. The fix (`13f074f9`) refuses
the second name entirely rather than trying to key the lock by inode. This is
deliberate fail-closed behavior: an execution journal with a second name is not
a normal state.

### 5.2 `icarus_engine/authority.py` and the 31 guard sites

`authority_guard` signature:

```python
def authority_guard(
    payload,
    *,
    context: str,
    prefix: str,
    detail: bool = True,
    error: type[Exception] = ValueError,
):
```

Behavior:

- calls `validate_authority_invariants(payload, context=context)`;
- if `detail` is true, raises `error(f"{prefix}: {ex}")` from `ex`;
- if `detail` is false, raises `error(prefix)` from `ex`;
- `context` and `prefix` are required keyword arguments, so no ingress can
  silently inherit a default;
- the helper is dependency-free and does not import domain modules.

Coverage: **31 call sites across 21 modules**:

`apex/{adapters,store,worlds}` (`apex/contracts.py` only re-exports the helper
and has no call site),
`ascendancy/{archive,autopilot,unknowns,work_orders}`, `brain_sync` (6 sites),
`discovery_registry/receipts`, `evidence_lab_sync`, `evolution_sync`,
`federation_acceptance`,
`intelligence_{collaboration,coordination,delivery,fabric}`,
`learning_fabric`, `market_universe`, `subsystem_connections`,
`unified_intelligence`, and `brain.py` (`_event_semantic`, `_stored_event`).

Preserved details:

- seven `detail=False` sites whose message is exactly the prefix;
- two `error=` sites that raise `RuntimeError` and
  `CollaborationIntegrityError`;
- all `from ex` chains;
- all canonical reason codes, because domain structural checks run before the
  generic recursive sweep.

The guard is a **backstop** for nested authority flags, not a replacement for
domain validation. Running it first would shadow specific reasons; the
ordering rule is load-bearing.

### 5.3 `icarus_engine/brain.py` - shared lock without weakening checks

Before:

- `brain_events.jsonl` was appended under a module `_EVENT_LOCK` plus a private
  process lock (`_process_journal_lock`) with its own 30 s timeout and sidecar
  `<journal>.lock`.
- After: `_process_journal_lock(path)` delegates to
  `icarus_futures.journal.journal_lock(str(path))`. The on-disk sidecar remains
  the same permanent `brain_events.jsonl.lock`; the primitives are shared.

Preserved checks:

- `_check_journal_directory`: parent must exist and be a real directory.
- `_check_journal_file(path, descriptor)`: regular file, no hard links,
  path/inode still the same, no symlink, dev/ino recheck.
- `_open_journal_file(path, mode)`: no symlink before open; `O_NOFOLLOW` where
  available; `0o600`; validate the descriptor.
- `record_brain_event`: under `_EVENT_LOCK` and the shared process lock:
  - re-validates the held sidecar descriptor after acquisition;
  - checks the journal and sidecar before and after reading existing lines;
  - blocks append on an unterminated tail;
  - checks again before write and before fsync;
  - keeps the same event framing (`_event_semantic`, `_event_id`,
    `_stored_event`).
- `_stored_event` uses `detail=False` so its historical bare rejection message
  is preserved.
- `_event_semantic` keeps the detailed prefix.
- `08e14e46` refuses a symlinked journal **before** the shared lock normalizes
  the path, so the lock cannot create a sidecar beside the symlink target.
- `JournalLock.sidecar_path()` owns the `<journal>.lock` naming; Brain asks for
  the caller-path sidecar rather than restating the convention.

`JournalLock.fileno()` exists specifically so Brain can re-verify the exact
inode the lock is held on, not a fresh descriptor that could point at a
replacement. Closing that descriptor would release the lock; it stays owned by
the lock.

### 5.4 Tests added or changed

`tests_engine/test_futures_execution.py`:

- `test_concurrent_process_appends_keep_one_chain` - 3 spawned processes x 15
  appends end as exactly one valid chain, nothing lost or duplicated.
- `test_append_blocks_while_another_process_holds_the_journal_lock` - holder
  process plus appender thread; append does not finish within a bounded 0.25 s
  wait while the foreign lock is held, then finishes after release. The
  1.047 s vs 0.015 s probe shows the margin.
- `test_journal_lock_times_out_while_another_process_holds_it` - deadline
  patched to 50 ms; `TimeoutError`; journal still works afterwards.
- `test_journal_lock_rejects_a_symlinked_sidecar` - skips without symlink
  privilege.
- `test_journal_lock_rejects_a_hardlinked_sidecar` - runs on Windows; proves
  the link target's mode and size are unchanged.
- `test_journal_refuses_a_hardlinked_journal_file` - runs on Windows; second
  instance and further appends fail closed, then work after the extra link is
  removed.
- `test_journal_refuses_a_symlinked_journal_file` - skips without privilege.
- `test_journal_lock_rejects_a_fifo_sidecar` - skips without `os.mkfifo`.
- Existing torn-tail cases: `test_journal_terminates_valid_unterminated_tail_before_append`,
  `test_journal_rejects_valid_json_malformed_final_record`,
  `test_journal_repairs_uncommitted_tail_before_next_append`,
  `test_journal_repairs_trailing_blank_line_before_next_append`,
  `test_journal_repairs_newline_terminated_partial_record`,
  `test_journal_recovers_when_only_a_partial_record_was_ever_written`,
  `test_journal_torn_tail_tolerated_but_mid_file_corruption_fails_closed`,
  `test_two_journal_instances_extend_one_chain`.

`tests_engine/test_brain.py`:

- new external-holder contention test: a foreign process holds the shared
  sidecar; `record_brain_event` times out with a busy error and leaves the
  journal unchanged;
- shared-lock seam test: a tracking lock proves Brain takes `journal_lock` for
  the exact journal path;
- exact message-framing test for `_stored_event` (bare) and
  `_event_semantic` (detailed);
- no-sidecar-beside-target assertion for a symlinked journal;
- timeout test now patches `futures_journal._LOCK_TIMEOUT_SECONDS`;
- regexes accept the shared lock's wording.
- The four-concurrent-spawn test was left untouched and is deselected when
  needed; it is a host-latency flake, see section 9.

`tests_engine/test_coordination_bus_records.py`: six tests pass against the
updated mirror.

### 5.4.1 Audit-driven refinements (do not reintroduce these defects)

The three code-slice audits found and fixed:

1. **Sidecar symlink / `fchmod` hazard.** A symlink or hard link could hand the
   lock somebody else's inode and then change its mode. Fix: validate the
   sidecar as a regular single-link file, recheck dev/ino after open, use
   `O_NOFOLLOW` where available, and only then `fchmod(0o600)`.
2. **Interrupt cleanup in `__enter__`.** Claim the depth before the blocking
   open, and on failure release the thread lock and descriptor together.
3. **Public lock type name.** The lock is `JournalLock`; it is intentionally
   public surface, not a private helper.
4. **Deterministic blocking regression.** A holder process plus a bounded
   appender wait proves the lock has teeth without relying on a race.
5. **Timeout regression.** Patch `_LOCK_TIMEOUT_SECONDS` to a small value;
   acquisition raises `TimeoutError` and the journal remains usable.
6. **Stored-message drift.** `_stored_event` must keep its historical bare
   rejection message (`detail=False`); `_event_semantic` keeps the detailed
   prefix.
7. **Normalized sidecar path.** Brain checks the caller's sidecar path, not the
   lock's normalized one, so a symlinked parent cannot be resolved away.
8. **Symlink-sidecar side effect.** Refuse a symlinked journal before locking,
   so the shared lock cannot create a sidecar beside the target.

### 5.5 Documentation and coordination records

`docs/handoffs/ICARUS_CODEX_STOPPING_POINT_20261205.md`:

- entry point for the next worker;
- commit table through `08e14e46`;
- exact commit range and diff size;
- lock and guard implementation;
- Brain shared-lock section;
- test evidence (whole suite, focused suites, lock-teeth probe);
- browser failure and 3/3 isolation proof;
- four-spawn flake isolation;
- local-mirror records;
- deferred items and next steps;
- reproduce commands.

`coordination/bus/` local mirror:

- `events/2026/12/20261205T075630Z-complete-cross-process-journal-lock.json`
- `events/2026/12/20261205T082200Z-update-journal-lock-audit-fixes.json`
- `events/2026/12/20261205T083000Z-handoff-codex-stopping-point.json`
- `events/2026/12/20261205T103400Z-complete-brain-guard-and-lock.json`
- `INDEX.json` lists all four
- `summaries/freebuff-20261201-data-worker-1.json` carries the final evidence
- `publication_channel: LOCAL_MIRROR_ONLY`; canonical publication was not
  authorized.

### 5.6 Commit table

All commits from `76cbd4fe` to HEAD, in order:

| Commit | Subject | Size |
| --- | --- | --- |
| `1201c33c` | Lock the execution journal across processes and share one authority guard | 24 files, +395/-156 |
| `6d6c8848` | Record the cross-process journal lock completion on the coordination bus | 3 files, +69/-4 |
| `a4d15d76` | Require the guard's context and prefix, and fold the lock cache into journal_lock | 3 files, +23/-22 |
| `961390a6` | Reject a non-regular or hard-linked lock sidecar before hardening it | 2 files, +56/-11 |
| `13f074f9` | Refuse a symlinked or hard-linked journal so every writer shares one lock | 2 files, +55 |
| `56e381ef` | Record the journal-lock audit refinements on the coordination bus | 2 files, +37/-1 |
| `5fdc9d06` | Write the 2026-12-05 Codex stopping point and hand off the branch | 3 files, +321/-2 |
| `2d0c02e2` | Tighten the stopping point's evidence and handoff references | 1 file, +14/-8 |
| `e28fe142` | Correct the stopping point's record counts and evidence wording | 2 files, +23/-14 |
| `7f6be3eb` | Make the stopping point's commit table cover its own last commit | 1 file, +11/-6 |
| `644cf1fa` | Fix the stopping point's log range and remove a ragged sentence | 1 file, +7/-7 |
| `eea7dad7` | Use the shared journal lock in Brain and close its last guard wrappers | 3 files, +92/-54 |
| `81dca940` | Record the stale Brain reservation and the shared-lock conversion | 4 files, +127/-43 |
| `768861c8` | Preserve the stored-event rejection and check the caller's sidecar path | 5 files, +32/-8 |
| `08e14e46` | Keep the Brain sidecar name in the lock and refuse a symlinked journal early | 4 files, +18/-2 |
| `3052d5ce` | Reconcile the handoff and bus records with the final code commit | 4 files, +28/-18 |
| `2b4b19b0` | Clarify the handoff size scope and name the Brain slice in the summary | 2 files, +3/-2 |

The pre-slice base `76cbd4fe` is itself a large authority/journal hardening
commit; it is not part of the 17-commit count above.

### 5.7 Changed file map

Code and tests (26 files):

- `icarus_futures/journal.py` - lock, sidecar validation, journal validation,
  `fileno`, `sidecar_path`.
- `icarus_engine/authority.py` - `authority_guard`.
- `icarus_engine/brain.py` - shared lock and guard conversion.
- `icarus_engine/apex/adapters.py`, `store.py`, `worlds.py`.
- `icarus_engine/apex/contracts.py` - changed only to re-export the helper.
- `icarus_engine/ascendancy/archive.py`, `autopilot.py`, `unknowns.py`,
  `work_orders.py`.
- `icarus_engine/brain_sync.py`.
- `icarus_engine/discovery_registry/receipts.py`.
- `icarus_engine/evidence_lab_sync.py`.
- `icarus_engine/evolution_sync.py`.
- `icarus_engine/federation_acceptance.py`.
- `icarus_engine/intelligence_collaboration.py`,
  `intelligence_coordination.py`, `intelligence_delivery.py`,
  `intelligence_fabric.py`.
- `icarus_engine/learning_fabric.py`.
- `icarus_engine/market_universe.py`.
- `icarus_engine/subsystem_connections.py`.
- `icarus_engine/unified_intelligence.py`.
- `tests_engine/test_brain.py`.
- `tests_engine/test_futures_execution.py`.

Docs, coordination and records (7 files):

- `docs/handoffs/ICARUS_CODEX_STOPPING_POINT_20261205.md`
- `coordination/bus/INDEX.json`
- four event JSON files listed in 5.5
- `coordination/bus/summaries/freebuff-20261201-data-worker-1.json`

The current diff (`git diff --name-only 76cbd4fe..HEAD`) has 33 files total.

---

## 6. Verification evidence

### 6.1 Whole-repository suite

Command:

```bash
PYTHONTZPATH="$(pwd)/.venv/Lib/site-packages/tzdata/zoneinfo" \
  .venv/Scripts/python.exe -m pytest tests_engine -o addopts='' -q
```

Result on the tree whose code became `1201c33c`:

```
1 failed, 4580 passed, 159 skipped, 113 subtests passed in 6900.59s (1:55:00)
```

4,740 collected, exit 1. The run exercised the working tree whose code became
`1201c33c`. Later commits (`a4d15d76`, `961390a6`, `13f074f9`, `eea7dad7`,
`768861c8`, `08e14e46`) changed the guard signature, three `apex/store` call
sites, the lock-cache fold, the lock exit semantics, journal file-type checks,
Brain's lock and messages; the focused runs below cover those. There was no
second two-hour whole-repository run after the final Brain commit. Do not claim
a fresh whole-suite green for HEAD; claim the focused evidence plus the CI
engine job.

The one failure:

```
tests_engine/test_workspace_dashboard_browser.py::
  test_common_unrelated_config_completion_does_not_discard_or_rebase_draft
assert 409 == 200            # line 141
```

The test primes a draft, then PUTs
`/admin/command-centers/cc1/assets/NQ/config` with `expected_revision: 0` and
expects 200. Under the loaded two-hour run the server returned 409 because the
revision was already non-zero. The exact mechanism that advanced it was not
confirmed; the honest description is a load-induced revision race in an
untouched Playwright test. Isolation: 1 passed in 41.59 s, 34.17 s, 20.69 s on
three quiet runs.

For comparison, the previous whole-repository run on the pre-slice tree was
4,578 passed, 158 skipped, 0 failed in 2,538 s. The two-hour run was load-
inflated by the live desktop browser and a Playwright run.

### 6.2 Focused evidence

| Run | Result |
| --- | --- |
| Every module touching the guard or journal: `test_apex_*`, `test_ascendancy_*`, `test_intelligence_*`, `test_brain_sync`, `test_decision_trace`, `test_evidence_lab_sync`, `test_evolution_sync`, `test_federation_acceptance`, `test_learning_fabric`, `test_market_universe`, `test_subsystem_connections{,_api}`, `test_unified_intelligence`, `test_futures_execution`, `test_coordination_bus_records`, `test_discovery_registry*` | **1,118 passed, 3 skipped** in 315.44 s |
| `test_futures_execution`, `test_decision_trace`, `test_ibkr_paper_venue`, `test_futures`, `test_futures_catalog`, `test_futures_contract_families`, `test_futures_fee_reconciliation` | **179 passed, 3 skipped, 21 subtests** in 22.55 s |
| `test_futures_execution` + `test_decision_trace` | 52 passed, 3 skipped in 13.53 s |
| `test_brain` minus the four-spawn timing case | **80 passed, 8 skipped** in 15.07 s |
| `test_futures_execution` on final journal code | **41 passed, 3 skipped** in 42.33 s |
| `test_coordination_bus_records` | 6 passed |
| `test_futures_execution` + bus records on final tree | 47 passed, 3 skipped |

The 1,118-test run followed the guard-contract trim (`a4d15d76`). The two
journal rows were run on the final journal code committed as `961390a6` and
`13f074f9`. The `test_brain` and final `test_futures_execution` rows were run
after `08e14e46`, on the tree the stopping point describes.

### 6.3 Static checks

- `compileall` over `icarus_engine`, `icarus_futures`, `tests_engine` -> exit 0
  on the final tree.
- AST check -> all **31/31** `authority_guard` calls pass `context` and
  `prefix`; missing list empty.
- `git diff --check` -> clean.
- No syntax or import failures in the focused suites.

### 6.4 The lock has teeth

Measured on this host:

- with another process holding the sidecar, an append waited **1.047 s**;
- with the OS lock disabled, the same append completed in **0.015 s**.

The new regressions are bounded negative checks, not timing-free proofs; the
1.047 s probe is what shows the margin is wide.

### 6.5 What was not run locally

- The POSIX branch (`flock`, `O_NOFOLLOW`/`ELOOP`, `fchmod`) could not execute
  on the Windows host. The CI Ubuntu engine job does run the full suite, so
  those tests are collected there; confirm the specific symlink/FIFO cases ran
  rather than skipped before claiming them.
- No provider, network, broker or deployment path was exercised.
- No full-repository run after the final Brain commit; use the focused evidence
  plus CI.
- Browser tests cannot run in CI without Chromium; they self-skip.

---

## 7. CI status at HEAD (important correction)

Run: `https://github.com/reppiks490/Icarus/actions/runs/47510472073`
Trigger: push of `2b4b19b0` at 2026-12-05T10:39:15Z.
Workflow: `tests`.

Jobs:

| Job | Conclusion | Notes |
| --- | --- | --- |
| `engine` (Ubuntu, Py3.11) | **success** | Ran `python -m pytest tests_engine tests/test_provider_corpus_intake.py -q`; job 145644400387, 10:42-10:52 |
| `engine-windows` (Windows, Py3.11) | **success** | Selected modules, plant setup, mobile CLI; job 145644400447 |
| `engine-windows-python310-restart-setup` | **success** | Python 3.10 venv + `scripts/start-as-is.sh --setup --help`; job 145644400342 |
| `mobile` | **failure** | `npx expo install --check` exit 1; job 145644400179 |

Mobile failure detail:

```
The following packages should be updated for best compatibility with the installed expo version:
  expo@57.0.31 - expected version: ~57.0.34
  expo-constants@57.0.22 - expected version: ~57.0.25
  expo-notifications@57.0.24 - expected version: ~57.0.26
Found outdated dependencies
##[error]Process completed with exit code 1
```

`mobile/package.json` declares `expo ~57.0.17`, `expo-constants ~57.0.8`,
`expo-notifications ~57.0.8`; `npm ci` installs the lock's older patch
versions. The fix is a mobile dependency/lock update, not a source change.

The `handoff/icarus-conversation-20261205` branch is documentation-only. Any
workflow run on it is publication noise and inherits the mobile failure; it is
not code evidence.

Coverage caveats:

- The Ubuntu engine job runs the full `tests_engine` plus provider corpus; its
  exact pytest count was not visible in the log excerpt, but the job completed
  100% and exited 0. It exercises the POSIX lock branch (flock, symlinks, FIFO)
  in principle. **Confirm the named tests actually ran**:
  `test_journal_lock_rejects_a_symlinked_sidecar`,
  `test_journal_refuses_a_symlinked_journal_file`,
  `test_journal_lock_rejects_a_fifo_sidecar`, and the POSIX side of the
  timeout/holder tests.
- The Windows job's explicit list includes `tests_engine/test_brain.py` (which
  now has cross-process shared-lock regressions) but **not**
  `tests_engine/test_futures_execution.py`. The journal-specific `msvcrt`
  tests remain local-only evidence.
- Browser modules (Playwright) need a Chromium install; that job does not
  install one. Treat them as skipped, not passing.

The stopping point's "No CI" sentence was accurate when written but is stale
at HEAD. Update it with the run URL and this coverage split. Do not edit
`.github/workflows/test.yml` without owner authorization.

---

## 8. Coordination state, reservation and PR

### 8.1 Stale Brain reservation

Session: `codebuff-20261204-fabric-realization`.

Evidence read from the canonical bus:

- started `2026-12-04T06:00:00Z`;
- `stale_after_minutes: 240`;
- last event `2026-12-04T06:36:20Z-update-contract-shipped`;
- canonical `coordination/ACTIVE.md` generated `2026-12-04T16:20:38Z` marks it
  **STALE/RECLAIMABLE** with no reserved targets;
- canonical `coordination/collisions.json` is empty.

PR #523 is open at `0fee846b`. Its `brain.py` hunks touch only:

- the subsystem-realization import,
- `_subsystem_rows`,
- `brain_snapshot`.

They do not overlap `_event_semantic`, `_stored_event`,
`_process_journal_lock`, or `record_brain_event`.

PR #523's full file list also includes `.github/workflows/test.yml`,
`tests_engine/test_brain.py`, `icarus_engine/brain-ui.js`,
`icarus_engine/subsystem_realization.py`,
`docs/ascendancy/FABRIC_REALIZATION.md` and
`tests_engine/test_subsystem_realization.py`. The `test_brain.py` hunk is at
`@@ -974,3 +974,17 @@`, immediately after
`test_process_lock_sidecar_is_private_at_creation_under_permissive_umask`, in
the same region where this branch added its shared-lock tests. A merge can
conflict there, and the workflow file is reserved. Do not merge either branch
without owner review.

The takeover was recorded in the local mirror with
`cooperates_with: session:codebuff-20261204-fabric-realization`, not a silent
overwrite. No canonical bus write occurred.

### 8.2 Local mirror

The canonical bus `reppiks490/icarus-owner-actions` was read, never written.
`coordination/bus/` in this repository is an explicit `LOCAL_MIRROR_ONLY`
mirror validated by `tests_engine/test_coordination_bus_records.py`:

- `INDEX.json` lists every mirrored session, event, summary and document;
- `publication_channel: LOCAL_MIRROR_ONLY`;
- `canonical_bus: reppiks490/icarus-owner-actions`;
- four 2026-12-05 events, plus earlier 2026-12-01/02/03/04 events.

Canonical publication requires owner authorization. The lead must relay the
mirror if another session cannot read this workspace.

### 8.3 Branch discipline

Canonical state is section 3.1; this section records only the discipline.

- Code branch pushed to `origin`; remote == local HEAD.
- No pull request for either branch; `gh pr list --head ... --state all` returns
  `[]`.
- No merge.
- The code-branch working tree was clean before this document was written. The
  handoff branch is clean with the document committed (see 3.1).
- `execution_authorized` and `production_decision_authorized` remain false in
  every result and record.

---

## 9. Unresolved engineering issues and blockers

### 9.1 Code/evidence issues

1. **`Journal.replay()` takes the exclusive write lock.** Startup-only today,
   but a reader can block a writer for up to the 30 s deadline. A shared/POSIX
   read lock or a bounded snapshot read would decouple them. Deferred; no
   behavior change made.
2. **POSIX-specific tests are not locally verified.** `flock`, `O_NOFOLLOW`/
   `ELOOP`, `fchmod`, symlink/FIFO, private-mode and replaced-inode cases
   cannot run on this Windows host. The CI Ubuntu job collects the full suite;
   confirm the specific tests ran rather than skipped.
3. **Four-spawn brain test is host-latency flaky.**
   `test_spawned_distinct_events_preserve_all_rows_and_history` starts four
   processes at once; each child waits only 15 s for the parent's start event.
   This host takes 7-11 s per spawn, so the four-way case exceeds the wait
   under load. The unmodified base `644cf1fa` fails it identically
   (`1 failed in 36.83 s`, "parent did not start journal writer"). The test and
   its wait were left untouched.
4. **Browser dashboard revision race.** The one whole-suite failure is an
   unrelated Playwright test; it is green 3/3 alone. The test, dashboard and
   server are untouched. It remains a real timing assumption.
5. **Mobile CI is red.** Expo patch drift, described in section 7. Not a
   code-slice failure; it must be fixed before calling the branch fully green.
6. **Other append-only evidence ledgers remain thread-locked only.** Discovered
   during the final planning turn:
   - `icarus_engine/decision_trace.py` uses `_LOCKS` / `threading.RLock`; it is
     hash-chained and injected into `ExecutionEngine`, but no production
     construction exists today.
   - `icarus_engine/candidate_qualification.py` uses `_LOCK =
     threading.Lock()` and appends the hash-chained
     `audit/candidate_qualification.jsonl`.
   - `icarus_engine/commissioning.py` uses `threading.RLock` and appends
     hash-chained `predictions.jsonl` / `outcomes.jsonl`.
   - `icarus_engine/apex/kernel.py` `_record_research_event` appends
     `research/apex-research-events.jsonl` with no lock; it is an idempotent
     event log, not a chain.
   - `icarus_engine/integrity.py` uses `_EVENT_LOCK = threading.Lock()` and
     appends `audit/interface_events.jsonl`; it is an idempotent event log, not
     a chain.
   These were **not** changed. A new session should first build a
   writer-topology matrix and lock only ledgers proven to have more than one
   process.
7. **Legacy research qualification bypasses the statistical gate.**
   `icarus_engine/research.py` sets `research_qualified` from paired holdout,
   stress-cost and historical-scale economic hurdles; its own limitation text
   says those are not statistical significance. It does not import
   `statistical_validity` (DSR/PBO/CSCV/multiple-testing).
   `research_service.propose_study` accepts that result, and `activation`
   re-verifies the same export. A study can therefore reach paper activation
   without the newer statistical gate. This is the highest-value unresolved
   research-integrity issue. The parallel gap matrix already flags that the
   binding covers the receipt-ledger candidate path, not every legacy
   promotion path.
8. **`ActivationStore.register()` is a registration bypass of the proposed
   service gate.** It is public and accepts any artifact that satisfies its
   field checks (`artifact_type`, `research_qualified is True`, candidate hash,
   two reviews). The applied path re-verifies the `research_service` export,
   but registration alone is not gated by the statistical object. Any fix must
   decide whether registration or only application is the boundary.
9. **`intelligence_collaboration.children()` silently skips invalid records.**
   It catches validation errors and `continue`s, so a corrupt or
   authority-bearing child disappears from the list. Fail-closed, but not
   reported. Previous handoff §5.7.
10. **`activation.py` duplicates the 30 s OS lock loop.** It uses its own
    `activation.lock` with `msvcrt`/`flock` and a 30 s deadline. The shared
    `journal_lock` now exists; consolidation is a cleanup with semantics to
    preserve (lock filename, content, recovery).
11. **`journal_lock` is public surface.** Used by `Journal`, `Brain` and tests.
    Kept public so maintenance tooling can serialize against a live journal.
12. **Test-line redundancy.** The chain regression restates some invariants
    `replay()` already verifies; trimming is cosmetic and was not worth the
    churn.
13. **No independent witness/checkpoint for local hash chains.** FINDINGS_LEDGER
    A-001: a local chain detects edits/deletes but not privileged truncation to
    an older valid prefix or private forks. No external anchor exists.

### 9.2 External or policy blockers

- Nine provider lanes are `BLOCKED_MISSING_CREDENTIAL`; Intrinio is
  `BLOCKED_AUTHENTICATION` with a credential present; vendor ToS and Databento
  entitlement review are outstanding. No provider is production-data eligible.
- Canonical coordination-bus publication is not authorized. The bus is
  reachable and `gh` has `repo` scope, but the local mirror is the only record.
  Do not write until the owner authorizes it.
- Live broker arming is disabled by owner direction. No live venue evidence
  exists; paper connectivity is not live authorization.
- Browser CI requires a Chromium install and a workflow change; `test.yml` is
  reserved and needs owner authority.
- PR #523 also modifies `.github/workflows/test.yml` and
  `tests_engine/test_brain.py`; its test hunk sits next to this branch's new
  shared-lock tests. Treat a merge as a conflict review, not a clean fast-forward.

### 9.3 Non-issues reviewed

- Six modules still check only the top-level authority flag:
  `commissioning.py`, `integrity.py`, `omnivision/hypotheses.py`,
  `restart_defaults.py`, `shadow_evidence_events.py`, `workspace_tools.py`.
  Each was reviewed: none is exploitable, because each allowlists what it
  persists or gates an in-process producer, so no caller-supplied nested object
  reaches storage through them.
- Several ASCENDANCY modules accept `None` or `False` while `authority.py`
  demands literal `False`. No such body reaches a strict guard today; the
  mismatch is latent. Normalize producers before tightening.
- `intelligence_collaboration.children()` is fail-closed (it drops, never
  accepts), but silent; see 9.1.9.

---

## 10. Active workstreams at handoff

- **Code slice:** at a stopping point; no code changes are in progress (state:
  section 3.1).
- **CI:** mobile red on Expo drift, engine jobs green (section 7).
- **Documentation:** the stopping point and bus mirror are consistent through
  `2b4b19b0`; this handoff file is committed on the doc-only handoff branch
  (section 3.1).
- **Planning:** ranked follow-ups in section 11; none started.
- **Coordination:** no live reservation held by this session; the stale
  `codebuff-20261204-fabric-realization` reservation was reclaimed for
  `brain.py` and recorded (section 8.1).
- **Authority:** live disabled; both authorization flags false (section 2.2).

---

## 11. Ranked follow-up work (latest work product; not implemented)

This section preserves the final planning deliverable. It is ranked by value,
not by ease. The "unblock" section is release hygiene and is deliberately
separate from the value ranking.

### 11.1 Unblock the branch first (S; not a value item)

Two separate checks/commits:

1. **Mobile dependency repair.** Update `expo`, `expo-constants` and
   `expo-notifications` to the versions `expo install --check` expects
   (`~57.0.34`, `~57.0.25`, `~57.0.26`), refresh the lock, then run `npm ci`,
   `npx expo install --check`, `npm run typecheck`, and both Expo exports. Done
   when the mobile job is green.
2. **Record correction.** Replace the stale "No CI" and "run on POSIX/CI"
   sentences in the stopping point and bus mirror with the run URL and exact
   coverage: Ubuntu full suite; Windows selected list; mobile fixed; browser
   modules skipped without Chromium. Confirm the named POSIX lock tests ran
   rather than skipped. Note the Windows job includes `test_brain.py` but not
   `test_futures_execution.py`.

A Chromium CI job is a separate owner decision because `test.yml` is reserved.

### 11.2 Ranked by value

1. **Put statistical qualification at the paper-activation boundary (M).**
   `research.py` sets `research_qualified` from economic hurdles only;
   `research_service.propose_study` accepts it; `activation_runtime` merely
   re-verifies the same export; `ActivationStore.register()` can register a
   hand-built artifact that satisfies its field checks. First step is a data
   audit: inspect `result["trials"]`; the result currently keeps aggregate
   metrics and evidence hashes, not per-trial return/Sharpe series needed for
   DSR/PBO. If the data is absent, cap the legacy path (`legacy_unqualified`,
   block `propose_study`/activation) before adding retention. If it exists,
   require a `STATISTICAL_GATE_SCHEMA` object bound to the exact `study_hash`
   and trial set at `_qualified_job`/`propose_study`, and verify at
   `register()` that the artifact carries it. Done when an economically
   passing but statistically unqualified study can be registered at most as
   non-activatable and cannot be applied as a paper overlay, with a regression.
2. **Writer-topology matrix, then cross-process locks only where proven (M).**
   The execution journal and Brain use `journal_lock`, but other ledgers still
   read-tail -> append -> fsync under thread-only locks (see 9.1.6). Produce a
   matrix: path, hash-chained?, current lock, possible writer processes
   (engine/server/CLI/background), evidence of more than one, verdict. Rule:
   lock only proven multi-writer chains; document single-writer paths; event
   logs get idempotency/interleave protection or an explicit single-writer
   contract. Done when each proven multi-writer chained ledger has a
   cross-process lock and a two-process regression.
3. **Exhaustive crash/torn-tail proof for the journal (S/M).** Current tests
   cover several handcrafted tails, but not every byte offset or a process
   dying before fsync. Truncate a 2-3 record journal at every byte offset;
   assert replay returns a valid prefix with `torn_tail` or raises
   `JournalCorrupt`, never silently accepts. Repair and append; assert one
   valid chain with no committed record lost or duplicated. Add a child that
   writes and `os._exit()`s before fsync. Test-only until it finds a defect.
4. **One combined paper incident replay (S/M with a short spike).**
   `test_decision_trace.py` covers the cross-layer trace, boundary emission,
   pre/post-send failures, concurrent appends, tampering and torn tails;
   `test_futures_execution.py` covers lost acks, partial fills, replace
   recovery, restart and reconciliation. Combine them in one fixture: a SIM
   order with a lost ack or partial fill, restart, reconcile; assert journal
   chain, trace chain, order state, `journal_hash` correlation and both
   authority flags agree.
5. **Decide replay/read concurrency and make lock waits visible (M).**
   `Journal.replay()` takes the exclusive lock; a reader can block a writer for
   up to 30 s. Measure replay hold time; choose a POSIX shared read lock or a
   bounded snapshot read (exclusive Windows fallback); add a warning/telemetry
   when acquisition waits exceed a small threshold. Done when the chosen policy
   has tests and no silent 30 s stall.

### 11.3 Later / watch

- **Independent checkpoints for audit chains (L).** A-001: a local hash chain
  cannot detect truncation to an older valid prefix. Design a checkpoint
  record (chain id, sequence, head hash, created_at) and anchor periodically to
  GitHub; do not claim tamper-proof until an external anchor is verified.
- **`doctor --integrity` (S/M).** After the matrix: one offline command that
  runs each verifier, reports ok/errors/count/head and exits nonzero on
  failure, never repairs.
- **Surface silent `children()` skips (S).** Keep fail-closed, report a
  skipped count/reason.
- **Known suite flakes (S/M).** Dashboard 409-vs-200 revision race; four-spawn
  15 s parent-start wait. Fix without weakening assertions.
- **Activation store duplicate OS lock cleanup (S/M).** Preserve lock filename
  and recovery semantics.
- **Blocked or premature:** provider gateway wiring, live execution, scale,
  vol targeting. Do not start.
- **Reviewed, no action:** six top-level-only authority modules and
  ASCENDANCY `None`/`False`; no reachable exploit today.

---

## 12. Exact continuation instructions

### 12.1 Read first

1. `AGENTS.md` (federation rules and execution boundary).
2. `docs/AI_DATA_ACCESS.md` and `GITHUB_NATIVE_DATA_FEDERATION.md`.
3. `docs/handoffs/ICARUS_CODEX_STOPPING_POINT_20261205.md` (formal code slice).
4. This document.
5. Coordination bus: `coordination/bus/INDEX.json`,
   `coordination/bus/HANDOFF.md`, the four 2026-12-05 event records and the
   session summary. The canonical remote bus is
   `reppiks490/icarus-owner-actions`; the local copy is `LOCAL_MIRROR_ONLY`.
6. For data/research context: `docs/empirical_qualification/`,
   `docs/audits/ICARUS_PARALLEL_GAP_MATRIX_20261203.md`,
   `docs/icarus_masterbuild/ROADMAP.md`,
   `docs/icarus-control-plane/EVIDENCE_FINDINGS_LEDGER.md`.

### 12.2 Verify state before touching anything

Switch to the code branch first; the commands below describe that branch.

```bash
git switch freebuff/icarus-data-readiness-audit
git status --short --branch
git log --oneline -20
git rev-parse HEAD origin/freebuff/icarus-data-readiness-audit
gh run list --branch freebuff/icarus-data-readiness-audit --limit 5
gh pr list --head freebuff/icarus-data-readiness-audit --state all
```

Expected:

- on the code branch, branch `freebuff/icarus-data-readiness-audit` and HEAD
  `2b4b19b0`;
- on the handoff branch, HEAD is the doc commit and the tree is clean;
- remote equal for the code branch;
- the code-branch tree was clean before this file; the handoff branch has the
  file committed;
- no PR for either branch;
- latest CI run has engine/Windows green and mobile red.

### 12.3 Choose one workstream

Choose from the ranking in 11.2. The recommended first item is **the
statistical-validity data audit** (11.2.1); it is bounded and determines whether
the legacy path can be gated or must be capped. Do not start with speculative
locking of every ledger. If the owner wants a green branch first, use 11.1. If
continuing the lock work, build the writer-topology matrix first (11.2.2), not
code.

### 12.4 Before modifying shared code

- Read the canonical bus (or local mirror) and `collisions.json`.
- Publish a `PLAN` or `CLAIM` for the exact paths.
- Do not overwrite the stale `codebuff-20261204-fabric-realization` path;
  it has been reclaimed for `brain.py`, and PR #523 is still open. Check for
  new reservations before touching `brain.py` again.
- Keep `execution_authorized=False` and
  `production_decision_authorized=False`.
- No provider call, credential read, live arming, deployment, PR or merge
  without explicit owner authorization.

### 12.5 Run the checks

Focused journal and Brain:

```bash
PYTHONTZPATH="$(pwd)/.venv/Lib/site-packages/tzdata/zoneinfo" \
  .venv/Scripts/python.exe -m pytest tests_engine/test_futures_execution.py \
    tests_engine/test_brain.py -k "not spawned_distinct" -o addopts='' -q
```

Expected: 121 passed, 11 skipped (41 + 80, 3 + 8), 1 deselected, barring
platform skips.

Bus records:

```bash
.venv/Scripts/python.exe -m pytest tests_engine/test_coordination_bus_records.py \
  -o addopts='' -q
```

Expected: 6 passed.

Whole repository (about 42 min quiet, up to 2 h loaded):

```bash
PYTHONTZPATH="$(pwd)/.venv/Lib/site-packages/tzdata/zoneinfo" \
  .venv/Scripts/python.exe -m pytest tests_engine -o addopts='' -q
```

The browser file may fail under load with 409 vs 200; isolate it before
treating it as a regression.

Compile:

```bash
.venv/Scripts/python.exe -m compileall -q icarus_engine icarus_futures tests_engine
```

Guard count:

```bash
# 31 call sites; the raw grep includes the definition and should not be used as a count
grep -RIn "authority_guard(" icarus_engine | grep -v "def authority_guard" | wc -l
grep -RIn "authority_guard(" icarus_engine | grep -v "context=" | grep -v "def authority_guard"
```

The second command should be empty for real call sites; inspect any hits. The
original check was a local AST script, not committed. `apex/contracts.py`
re-exports the helper and has no call site.

POSIX verification: run `tests_engine/test_futures_execution.py` and
`tests_engine/test_brain.py` on Linux/CI, and confirm the symlink/FIFO tests
ran, not skipped. Do not claim the POSIX branch from a Windows run.

### 12.6 If fixing the mobile CI

```bash
cd mobile
npx expo install expo@~57.0.34 expo-constants@~57.0.25 expo-notifications@~57.0.26
npm install
npx expo install --check
npm run typecheck
npx expo export --platform ios --output-dir dist-ci-ios
npx expo export --platform android --output-dir dist-ci-android
rm -rf dist-ci-ios dist-ci-android
```

Do not commit generated export directories. Update the lockfile. The workflow
itself is untouched.

### 12.7 After changes

- Re-run the focused checks for every changed surface.
- Update the stopping point and bus mirror with fresh evidence; do not claim
  whole-suite green unless it ran on the exact tree.
- Push only the branch. Do not open a PR or merge without owner authorization.
- Record `WAITING` if CI/review is pending; do not go silent.

---

## 13. Files and modules a new session should know

| Path | Role |
| --- | --- |
| `icarus_futures/journal.py` | Execution journal, `JournalLock`, `journal_lock`, sidecar/journal validation, torn-tail repair |
| `icarus_engine/authority.py` | `AUTHORITY_FLAGS`, `authority_violations`, `validate_authority_invariants`, `authority_guard` |
| `icarus_engine/brain.py` | Brain event journal, shared lock, semantic/stored event framing |
| `tests_engine/test_futures_execution.py` | Journal lock, concurrent appends, torn tails, execution/recovery |
| `tests_engine/test_brain.py` | Brain guard/lock, external holder, message framing, four-spawn flake |
| `tests_engine/test_decision_trace.py` | Cross-layer trace, pre/post-send failures, concurrency, tamper |
| `tests_engine/test_coordination_bus_records.py` | Local mirror validation |
| `icarus_engine/decision_trace.py` | Hash-chained cross-layer trace (thread lock only; latent) |
| `icarus_engine/candidate_qualification.py` | Hash-chained qualification ledger (thread lock only) |
| `icarus_engine/commissioning.py` | Hash-chained prediction/outcome ledgers (thread lock only) |
| `icarus_engine/apex/kernel.py` | Research event log (no lock; not a chain) |
| `icarus_engine/integrity.py` | Interface event log (thread lock; not a chain) |
| `icarus_engine/research.py` | Legacy economic study path; sets `research_qualified` without statistical gate |
| `icarus_engine/research_service.py` | Study queue, `propose_study`, activation export |
| `icarus_engine/activation.py` | Durable paper activation store |
| `icarus_engine/activation_runtime.py` | Runtime activation boundary and export re-verification |
| `icarus_engine/statistical_validity.py` | DSR, CSCV/PBO, bootstrap, gate schema |
| `docs/handoffs/ICARUS_CODEX_STOPPING_POINT_20261205.md` | Formal code-slice handoff |
| `docs/handoffs/ICARUS_CODEX_STOPPING_POINT_20261204.md` | Previous authority/journal slice |
| `docs/audits/ICARUS_PARALLEL_GAP_MATRIX_20261203.md` | P0-P7 roadmap mapping and "do not do" list |
| `docs/icarus_masterbuild/ROADMAP.md` | P0-P7 objectives |
| `docs/empirical_qualification/` | SOURCE/DATA/TIME/baseline/XGB/robustness contracts |
| `coordination/bus/` | Local mirror of the cooperation bus |
| `coordination/bus/HANDOFF.md` | Relay digest for the lead |
| `.github/workflows/test.yml` | CI (reserved; do not edit without owner authority) |
| `mobile/package.json` | Expo dependency drift that makes the mobile CI job red |

---

## 14. Claim ledger: verified vs attempted vs proposed

### 14.1 Verified and implemented

- Cross-process execution-journal lock with OS primitives, persistent sidecar,
  re-entrancy, timeout, fail-closed behavior.
- Sidecar hardening/validation and journal file-type/link checks.
- Hardlink alias hole reproduced and closed.
- `authority_guard` at 31 sites across 21 modules, with preserved messages,
  classes and chaining.
- Brain shared-lock conversion with `fileno()`/`sidecar_path()`, pre-lock
  symlink refusal, and preserved checks/messages.
- Focused tests, compileall, AST 31/31, lock-teeth measurement.
- Whole-suite run with one isolated browser failure.
- Stopping point and local bus records.
- Code branch as in 3.1: pushed, remote == HEAD, no PR, unmerged; clean before
  this file. The handoff branch is a separate doc-only branch, clean, no PR.
- CI run `47510472073` as in section 7: engine Ubuntu, engine Windows and
  Python 3.10 green; mobile red on Expo drift.
- Stale reservation evidence and PR #523 overlap analysis.

The no-provider/no-credential/no-live/no-merge/no-canonical-write statements are
**conversation-asserted process facts**, not repository-verifiable. They are
recorded as process claims; the repository only proves that no such code path
is present or changed.

### 14.2 Verified but limited

- Whole-suite green is not claimed for HEAD; the run was on the `1201c33c`
  tree and later focused tests cover later commits.
- Ubuntu CI collected the full suite, but specific POSIX symlink/FIFO tests
  were not confirmed by name in the captured log.
- Browser tests are skipped in CI without Chromium; the local 409 failure is a
  load-induced race, not a slice regression.
- Four-spawn brain test is a host-latency flake; base `644cf1fa` fails it
  identically.
- The 1.047 s vs 0.015 s lock-teeth measurement is a prior run, not rerun
  during the final planning turn.
- `journal_lock` is public and tested, but its POSIX branch is only exercised
  on non-Windows hosts.

### 14.3 Attempted and deliberately deferred

- `replay()` shared/shared-read lock - not done.
- POSIX private-mode/symlink/FIFO/replaced-inode regressions on Windows - not
  run.
- Browser race fix - not done.
- Four-spawn wait fix - not done.
- Other ledger cross-process locks - not done.
- Statistical gate for the legacy research path - not done.
- `ActivationStore.register()` gate - not done.
- Silent `children()` skips - not done.
- `activation.py` lock consolidation - not done.
- Independent checkpoints/witness - not done.
- `doctor --integrity` - not done.
- Chromium CI job - not done; workflow reserved.
- Provider/live/scale/vol-targeting work - not started.

### 14.4 Proposed only (latest planning turn)

- The ranked follow-up list in section 11. No code, docs, tests or CI changes
  were made for it.
- The preferred enforcement point for the statistical gate is
  `research_service._qualified_job`/`propose_study`; if trial data is
  insufficient, cap the legacy path instead. This is a recommendation, not an
  implemented gate.
- The writer-topology matrix and its acceptance rule are recommendations.
- The crash sweep, combined incident fixture, replay concurrency policy,
  checkpoints, doctor command and other watch-list items are recommendations.

---

## 15. Glossary

- **Journal** - append-only, hash-chained execution record; each line carries
  `kind`, `payload`, `prev` and `hash`.
- **Sidecar** - persistent `<journal>.lock` file used for the OS lock; never
  unlinked.
- **Hash chain** - each record's hash covers the previous record's hash; a
  broken link is `JournalCorrupt`.
- **Torn tail** - an uncommitted partial final line after a crash; tolerated
  and repaired before the next append.
- **Authority flags** - `execution_authorized` and
  `production_decision_authorized`; valid only as literal `False`.
- **`authority_guard`** - shared helper that validates the recursive authority
  rule and re-raises with the caller's context/prefix.
- **Reservation** - a coordination-bus claim on a path/session; stale records
  are reclaimable under the central directive.
- **`LOCAL_MIRROR_ONLY`** - the coordination records in this repository are a
  mirror; the canonical bus is `reppiks490/icarus-owner-actions`.
- **Paper activation** - applying a qualified research candidate to the local
  paper emulator through `ActivationStore`/`ActivationRuntime`; not live
  authorization.
- **Statistical gate** - `statistical_validity.STATISTICAL_GATE_SCHEMA` object
  carrying DSR/PBO/CSCV/bootstrap/negative-control evidence; not execution
  authority.

---

## Appendix A - exact branch/commit state

```
branch: freebuff/icarus-data-readiness-audit
base:   76cbd4fe
HEAD:   2b4b19b0abfb472999c162d33ea2a6cd0fd777cc
remote: 2b4b19b0abfb472999c162d33ea2a6cd0fd777cc
diff:   33 files changed, 1170 insertions(+), 217 deletions(-)
PR:     none
merge:  none
```

17 commits since `76cbd4fe`, listed in section 5.6. The earlier
authority/journal slice base is `9ad65b94`; its stopping point is
`docs/handoffs/ICARUS_CODEX_STOPPING_POINT_20261204.md`. The handoff document
is committed on the separate doc-only branch `handoff/icarus-conversation-20261205`;
it does not change the code HEAD above.

## Appendix B - test names added for the lock/guard slice

From `tests_engine/test_futures_execution.py`:

```
test_concurrent_process_appends_keep_one_chain
test_append_blocks_while_another_process_holds_the_journal_lock
test_journal_lock_times_out_while_another_process_holds_it
test_journal_lock_rejects_a_symlinked_sidecar
test_journal_lock_rejects_a_hardlinked_sidecar
test_journal_refuses_a_hardlinked_journal_file
test_journal_refuses_a_symlinked_journal_file
test_journal_lock_rejects_a_fifo_sidecar
```

From `tests_engine/test_brain.py`:

- external-holder contention regression;
- shared-lock seam regression;
- message-framing regression for `_stored_event` and `_event_semantic`;
- no-sidecar-beside-target regression;
- timeout patch against `futures_journal._LOCK_TIMEOUT_SECONDS`.

Existing torn-tail/chain tests retained. See section 5.4.

## Appendix C - coordination records

Paths:

```
coordination/bus/events/2026/12/20261205T075630Z-complete-cross-process-journal-lock.json
coordination/bus/events/2026/12/20261205T082200Z-update-journal-lock-audit-fixes.json
coordination/bus/events/2026/12/20261205T083000Z-handoff-codex-stopping-point.json
coordination/bus/events/2026/12/20261205T103400Z-complete-brain-guard-and-lock.json
```

`coordination/bus/INDEX.json` lists all four. The session summary is
`coordination/bus/summaries/freebuff-20261201-data-worker-1.json`. Publication
channel is `LOCAL_MIRROR_ONLY`; canonical publication is not authorized.

## Appendix D - reproduce commands

```bash
# State
git status --short --branch
git log --oneline 76cbd4fe..HEAD
git diff --stat 76cbd4fe..HEAD
gh run list --branch freebuff/icarus-data-readiness-audit --limit 5

# Focused (about 90 s, one four-spawn case deselected)
PYTHONTZPATH="$(pwd)/.venv/Lib/site-packages/tzdata/zoneinfo" \
  .venv/Scripts/python.exe -m pytest tests_engine/test_futures_execution.py \
    tests_engine/test_brain.py -k "not spawned_distinct" -o addopts='' -q

# Journal + decision trace (about 25 s)
PYTHONTZPATH="$(pwd)/.venv/Lib/site-packages/tzdata/zoneinfo" \
  .venv/Scripts/python.exe -m pytest tests_engine/test_futures_execution.py \
    tests_engine/test_decision_trace.py -o addopts='' -q

# Bus records
.venv/Scripts/python.exe -m pytest tests_engine/test_coordination_bus_records.py \
  -o addopts='' -q

# Whole repository (about 42 min quiet, up to 2 h loaded)
PYTHONTZPATH="$(pwd)/.venv/Lib/site-packages/tzdata/zoneinfo" \
  .venv/Scripts/python.exe -m pytest tests_engine -o addopts='' -q

# Compile
.venv/Scripts/python.exe -m compileall -q icarus_engine icarus_futures tests_engine

# Isolate the browser failure
PYTHONTZPATH="$(pwd)/.venv/Lib/site-packages/tzdata/zoneinfo" \
  .venv/Scripts/python.exe -m pytest tests_engine/test_workspace_dashboard_browser.py \
    -k unrelated_config_completion -o addopts='' -q
```

`-o addopts=''` neutralizes the repository's `addopts = "-q"`.
`PYTHONTZPATH` points at the vendored tzdata because the host has no system
zoneinfo database.

---

## Appendix E - one-paragraph resume

Start by reading this file and the 2026-12-05 stopping point. Verify
`git status`, HEAD `2b4b19b0`, remote equality, no PR, and CI run
`47510472073` (engine/Ubuntu, engine-Windows, Python 3.10 green; mobile red on
Expo patch drift). Do not re-add the journal lock or `authority_guard`; they
are implemented and tested. Do not re-litigate the Brain reservation; it is
stale and the conversion is committed. Treat the "No CI" sentence as stale.
The highest-value next work is the statistical-validity data audit at the
`research_service` activation boundary; if the trial records lack per-trial
return/Sharpe data, cap the legacy path first. The next engineering-assurance
work is the writer-topology matrix for the other append-only ledgers, then the
exhaustive torn-tail sweep. Keep `execution_authorized=False`, do not arm live
execution, do not call providers, do not read credentials, do not merge or open
a PR without owner authorization, and do not edit `.github/workflows/test.yml`,
`pyproject.toml`, `LICENSE.md` or `README.md` without owner authority.

---

## Appendix F - verbatim and reconstructed user requests

The acceptance wording matters. These are the requests as preserved in the
visible transcript. Only the current handoff request (item 4) is directly
visible and exact, and even there the bullet list has been flattened into
sentences. The Brain and planning quotes (items 2-3) are reproduced from the
condensed conversation summary, not a verbatim transcript. The opening
journal/guard request (item 1) is a reconstruction; its exact wording is not
preserved. Do not treat items 1-3 as courtroom-exact.

1. **Journal lock and authority-guard consolidation (reconstructed).**
   "Harden ICARUS's execution journal with an OS-level cross-process lock and
   consolidate duplicated authority `try/except` wrappers, then check the
   `brain.py` fabric-realization reservation and, if stale, convert its last
   two wrappers and swap its sidecar lock for the journal lock without
   weakening file checks." The reconstruction preserves the scope and the
   "without weakening file checks" constraint; do not treat it as a word-for-word
   quote.
2. **Brain conversion (as recorded in the condensed summary).**
   "Check whether the fabric-realization reservation on brain.py is still live;
   if it is clear or stale, convert its last two authority wrappers and swap
   its sidecar lock for the journal lock without weakening its file checks.
   Keep execution_authorized false and leave the branch unmerged."
3. **Follow-up planning (as recorded in the condensed summary).**
   "Using this whole conversation as context, think up the most valuable
   follow-up work for Icarus now that the Brain guard/lock slice is at a
   stopping point, including new ideas not yet discussed, ranked by value,
   without starting any of them."
4. **This handoff (wording preserved; bullet list flattened).**
   "Generate an exhaustive, self-contained handoff of this entire conversation
   for another ChatGPT session. Include: The original mission and ultimate
   objective. All instructions, constraints, and acceptance criteria. Every
   substantial discovery and breakthrough. All completed implementations and
   modifications. Relevant repositories, branches, files, tools, agents, and
   integrations. Verified test results and supporting evidence. Unresolved
   engineering issues and blockers. Current active workstreams. Exact
   continuation instructions. Any important information necessary to resume
   without duplicating previous work. Be exhaustive. Preserve technical
   specificity. Distinguish verified accomplishments from attempted or proposed
   work. Export the complete handoff as a downloadable Markdown or TXT file."
   The `@Superpowers` mention is recorded in section 3.4.
