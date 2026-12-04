# ICARUS authority + journal hardening — Codex stopping point (2026-12-04)

Status: **complete for review.** This document is committed on
`freebuff/icarus-data-readiness-audit` and pushed to `origin`; confirm landing
with `git log origin/freebuff/icarus-data-readiness-audit`. Base `9ad65b94`.
This document is the single entry point for the next worker (Codex): it states
what changed, what was verified, what is deliberately left undone, and the
exact next steps.

Constraints honoured for the whole session: no live broker arming, no provider
call, no credential access, no deployment, no merge. `execution_authorized` and
`production_decision_authorized` are `false` in every new result and record.

## 1. What this slice does

The slice hardens two things that were independently weak: **authority ingress**
(anywhere a persisted or federated payload is accepted) and the **execution
journal** (crash-safe append/replay).

### 1.1 One recursive authority rule

`icarus_engine/authority.py` is a dependency-free module:

- `AUTHORITY_FLAGS = ("execution_authorized", "production_decision_authorized")`;
- `authority_violations(payload)` walks mappings, lists, tuples, sets and
  frozensets, returning every nested assertion of either flag, and reports a
  cycle instead of raising `RecursionError`;
- `validate_authority_invariants(payload, context=...)` raises `ValueError`
  listing every violation.

A value is valid only as the literal `False`; `0`, `"false"` and `None` are
rejected. The rule is applied at every ingress that persists or forwards a
caller-supplied payload and previously checked only top-level keys:

| Area | File(s) |
| --- | --- |
| APEX | `apex/adapters.py`, `apex/conscience.py`, `apex/contracts.py`, `apex/epistemics.py`, `apex/store.py`, `apex/worlds.py` |
| Brain / federation | `brain_sync.py`, `evolution_sync.py`, `brain.py` (nested guard only; see §4) |
| Market data | `market_universe.py`, `a200_runtime_feed.py` |
| ASCENDANCY | `ascendancy/autopilot.py`, `work_orders.py`, `archive.py`, `native_validation.py`, `unknowns.py` |
| Intelligence | `intelligence_fabric.py`, `intelligence_delivery.py`, `intelligence_coordination.py`, `learning_fabric.py`, `unified_intelligence.py`, `intelligence_collaboration.py` |
| Federation acceptance | `federation_acceptance.py` |
| Evidence / research | `evidence_lab_sync.py`, `research_brain_sync.py`, `candidate_qualification.py`, `discovery_registry/receipts.py` |
| Control / tooling | `mcp_control.py`, `subsystem_connections.py`, `trainers/qualify.py` |
| Execution trace | `decision_trace.py` |

`quote_book.py` and `feed_slo.py` are producers, not ingress: they only emit
`execution_authorized: False` records and do not accept foreign payloads, so
they are deliberately absent from the table.

Six modules still check only the top-level flag: `commissioning.py`,
`integrity.py`, `omnivision/hypotheses.py`, `restart_defaults.py`,
`shadow_evidence_events.py`, `workspace_tools.py`. Each was reviewed: none is
exploitable, because each allowlists exactly what it persists or gates an
in-process producer, so no caller-supplied nested object reaches storage
through them.

**Ordering rule (important, learned the hard way):** run the domain-specific
structural checks *before* the generic recursive sweep. The structural checks
carry canonical reason codes (`AUTHORITY_EXPANSION`, `KIND_CONFUSION`,
`INVALID_SOURCE_CLOCK`, `SCHEMA_MISMATCH`, `SOURCE_NOT_ELIGIBLE`, ...) that
producers and fixtures assert on. The recursive sweep is a **backstop** for the
flags hidden inside a nested object that the flat checks cannot see. If the
sweep runs first it shadows every specific reason with a generic message.
`brain_sync._validate_historical_source_semantics()` now implements the correct
order via `_reject_nested_authority()`.

### 1.2 Crash-safe execution journal

`icarus_futures/journal.py`:

- per-path `RLock` shared by all `Journal` instances in one process;
- constructor replay + tail-signature capture happen under that lock, so a
  concurrent instance cannot leave this one with a stale predecessor hash;
- `append()` re-synchronizes from disk when the file changed underneath it;
- repair of an uncommitted torn tail, including trailing blank lines, CRLF,
  a partial record that *does* end in a newline, and a file that has only ever
  contained one partial record;
- a valid but unterminated final record is newline-terminated before the next
  append, so two records can never be concatenated;
- strict rejection (`JournalCorrupt`) for malformed records and mid-file
  corruption; a torn **final** record is recovered, never silently accepted
  as committed.

**Limitation that must be stated in any claim:** the lock is in-process only.
Two *processes* appending to the same journal path are not file-locked. See §5.

### 1.3 Ingress points closed after the first audit

A static audit of the first pass found three surfaces that still accepted nested
authority. Each now has a regression:

- `unified_intelligence.UnifiedIntelligenceSpine.ingest()` copied `details`
  verbatim, so a claim could carry
  `{"annex": {"execution_authorized": true}}` and still return a receipt saying
  `execution_authorized: False`. `test_unified_intelligence.py::
  test_unified_spine_rejects_authority_nested_inside_details`.
- `federation_acceptance.validate_receipt()` (file/CLI ingress, reached through
  `build_acceptance`) checked only the two top-level flags.
  `test_federation_acceptance.py::
  test_receipt_rejects_authority_nested_below_its_top_level_flags`.
- `intelligence_collaboration._validate_envelope()` validated the envelope's
  top-level flags and then accepted an arbitrary `payload` mapping, which is
  persisted and replayed. `test_intelligence_collaboration_integrity.py::
  test_collaboration_envelope_rejects_authority_nested_inside_its_payload`.

All three run their domain checks first and the recursive sweep second, matching
the ordering rule above.

### 1.4 APEX store integrity

`ApexStore.integrity_status()` discovers persisted `*_json` columns dynamically
instead of using a hardcoded table map, accepts production-shaped evidence lists
(e.g. `[]`), and still quarantines a nested authority grant inside any of them.

## 2. Verification

### 2.1 Whole-repository suite (no `--maxfail`)

Command (Git Bash, this worktree):

```bash
PYTHONTZPATH="$(pwd)/.venv/Lib/site-packages/tzdata/zoneinfo" \
  .venv/Scripts/python.exe -m pytest tests_engine -o addopts='' -q
```

First complete run on the pre-repair tree:

```
5 failed, 4570 passed, 158 skipped, 113 subtests passed in 8042.18s (2:14:02)
```

The five failures were **all** caused by this slice, not by the environment:

| # | Test | Cause | Fix |
| --- | --- | --- | --- |
| 1 | `test_brain_historical_context_v2.py::test_document_fixtures_fail_closed_with_their_frozen_reason[document_authority_expansion]` | recursive sweep ran before the structural checks, so the frozen `AUTHORITY_EXPANSION` reason was replaced by the generic message | structural checks first; sweep moved to `_reject_nested_authority()` backstop |
| 2 | `test_brain_historical_context_v2.py::test_research_context_live_projection_rejects_bad_clock_authority_and_kind_confusion` | same ordering defect | same |
| 3 | `test_coordination_bus_records.py::test_event_records_are_valid_and_bound_to_a_session` | the two new local mirror events omitted the required `paths` array | `paths` added with the real touched paths |
| 4 | `test_coordination_bus_records.py::test_index_lists_every_mirrored_record` | a second session record was added to a mirror whose index models exactly one session | workstream folded into the existing `freebuff-20261201-data-worker-1` session; the duplicate session file was removed; `INDEX.json` already lists both events |
| 5 | `test_subsystem_connections_browser.py::test_subsystems_reject_foreign_authorized_or_stale_frames[changes0]` | Playwright actionability timeout (30 s) on the *setup* click under a loaded 2 h run; the test passes 5/5 in isolation | setup click timeout raised to 90 s; **no assertion changed** |

Targeted re-verification after the repairs:

- `test_brain_historical_context_v2.py` + `test_coordination_bus_records.py`:
  **36 passed**;
- `test_brain_sync.py` (full module, since the reordering touches ingestion):
  **68 passed**;
- `test_subsystem_connections_browser.py::test_subsystems_reject_foreign_authorized_or_stale_frames`:
  **5 passed** in isolation (177 s).

Final whole-repository run on the repaired tree:

```
4578 passed, 158 skipped, 113 subtests passed in 2538.41s (0:42:18), exit 0
```

That is **4,736 collected, 0 failed, 0 errors**. It is faster than the
pre-repair run because nothing else was executing on the machine: the first run
overlapped with manual diagnosis, which both inflated its wall clock and pushed
one browser setup click past its actionability timeout.

`python -m compileall icarus_engine icarus_futures tests_engine` and
`git diff --check` exit 0 on the same tree.

### 2.2 Earlier focused evidence (still valid)

- 705 collected, 696 passed, 9 skipped, 0 failed, 21 subtests passed across APEX,
  Brain, Brain/Evolution sync, market universe, IBKR paper, execution controls,
  futures execution, decision trace, ASCENDANCY and intelligence collaboration.
- Separate 153-test module run: 152 passed, 1 skipped.

### 2.3 What was **not** run

- No CI workflow run. `.github/workflows/test.yml` is untouched: the green
  result above is a local run, not CI.
- No provider/network integration, no live broker connection, no deployment.
- The 158 skips are platform/optional-dependency guards seen by the full run
  (`os.name != "posix"`, symlink/ACL preconditions, optional-Playwright guards).
  The Playwright browser modules did run in this pass; a machine without the
  Chromium install in `.venv` would skip them instead.

## 3. Coordination records

The canonical bus `reppiks490/icarus-owner-actions` was **read only**. Records in
this repository are an explicit `LOCAL_MIRROR_ONLY` mirror and are validated by
`tests_engine/test_coordination_bus_records.py`:

- `coordination/bus/events/2026/12/20261204T072813Z-claim-authority-journal-hardening.json`
- `coordination/bus/events/2026/12/20261204T082500Z-update-authority-journal-hardening.json`
- `coordination/bus/INDEX.json` lists both.

Both events are bound to the existing mirror session
`freebuff-20261201-data-worker-1`, matching the convention used by the
2026-12-03 omnivision update. Canonical publication is **not** performed; it
needs owner authorization.

Overlap disclosure: `codebuff-20261204-fabric-realization` holds the reservation
on `icarus_engine/brain.py`. A nested-authority guard was already added there
before the reservation was read; no further edits were made to that file.

## 4. Deliberate non-goals

- **Not** a line-by-line rewrite of ICARUS. Legacy top-level authority checks
  still exist next to the recursive rule; they were not removed, because doing
  so would widen the diff and risk unrelated behaviour.
- The journal remains a single-writer-per-process design (§5).
- No schema, contract-version or API changes were made for this slice.

## 5. Known limitations / residual blockers

1. **Cross-process journal appends are not locked.** `threading.RLock` only
   serializes one process. Two processes sharing a journal path can interleave
   writes. The module docstring and the handoff say so explicitly.
2. **No CI evidence** on this branch.
3. **Browser harness timing.** Acceptance tests use real Chromium with 5 s
   polling windows; on a loaded machine they are slow (the full run took 2 h 14
   min) and the setup click needed a longer actionability timeout. The
   assertions themselves were not relaxed.
4. **External blockers unchanged:** provider accounts/entitlements, licensing and
   the canonical bus publication authorization are outside this workspace.
5. **brain.py reservation overlap** described in §3.
6. **Latent strictness mismatch in ASCENDANCY.** Several ASCENDANCY modules
   accept an authority flag that is `None` or `False`, while `authority.py`
   demands the literal `False`. No such body reaches a strict guard today (the
   archive builds a fresh authority block), but a future caller could route one
   there and see a previously valid payload rejected. Normalise to `False` at
   the producer before tightening.
7. **Silent fail-closed on replay.**
   `intelligence_collaboration.children()` catches an integrity error and skips
   the record, so a pre-existing event carrying a nested grant disappears from
   the child list rather than surfacing as an error. It cannot be accepted, but
   it is not reported either.

## 6. Next steps for Codex (ordered)

1. **Add an OS-level journal lock.** Wrap `append()`, `replay()` and tail repair
   in a cross-process lock (`msvcrt.locking` on Windows, `fcntl.flock` on POSIX)
   acquired on the journal file or a sibling `.lock` file, and add a regression
   that spawns two processes appending to one path and asserts a single valid
   chain with no interleaved lines. Keep the in-process `RLock` as the cheap
   first layer. Update §5.1 here and the module docstring.
2. **Publish the coordination records** to `reppiks490/icarus-owner-actions`
   once the owner authorizes canonical publication; keep the local mirror as the
   evidence of what was sent.
3. **Run CI** (`.github/workflows/test.yml`) on the branch and attach the run
   URL to this handoff. Local green is not CI green.
4. **Review the `brain.py` overlap** with `codebuff-20261204-fabric-realization`
   before touching that file again.
5. Optional: shrink the browser suite's wall-clock cost (the 2 h 14 min run is
   dominated by Playwright modules) without weakening assertions.

## 7. Reproduce

```bash
git switch freebuff/icarus-data-readiness-audit
PYTHONTZPATH="$(pwd)/.venv/Lib/site-packages/tzdata/zoneinfo" \
  .venv/Scripts/python.exe -m pytest tests_engine -o addopts='' -q          # full
PYTHONTZPATH="$(pwd)/.venv/Lib/site-packages/tzdata/zoneinfo" \
  .venv/Scripts/python.exe -m pytest tests_engine/test_brain_sync.py \
    tests_engine/test_brain_historical_context_v2.py \
    tests_engine/test_coordination_bus_records.py -o addopts='' -q         # fast guard check
```

`-o addopts=''` neutralises the repo's `addopts = "-q"` so the command above is
exactly what was run. `PYTHONTZPATH` points at the vendored `tzdata` because the
host has no system zoneinfo database; without it, timezone-dependent tests fail
for environmental reasons.
