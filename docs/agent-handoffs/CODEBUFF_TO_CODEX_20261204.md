# Codebuff → Codex handoff — 2026-12-04 whole-system certification

**Owner of this record:** Codebuff (Freebuff), session `freebuff-20261204-whole-system-certification`.

**Branch:** `freebuff/icarus-integration-cross-agent-handoff`

**Evidence HEAD at generation:** `5782ec4c46d97691fee7b306952322b39e7e78bc` (documentation and final-head metadata only)
**Certified code HEAD:** `7e1dae47fc425fac336a828dc365fec829b14960`
**Session code commits:** 5, from `6f2607ea` through `5782ec4c`
**Documentation commits:** `6cf086d9` (initial handoff), `3aa49548` (evidence corrections), and
`ecfa3377` (range/tip reconciliation); the correction commit publishing this file is later and is
not self-listed
**Branch tip:** resolve with `git rev-parse HEAD`; documentation-only commits made after this snapshot
are intentionally not self-listed
**Parent of the session:** `bc667676fdd61b38185125a7873456b0df04df05`
**Code-push range:** `e5ef4b9f..5782ec4c` — 28 commits; it includes the earlier local campaign
history that had not yet reached `origin`, not only this session's five code commits. The three
documentation commits bring the pushed range to 31 through `ecfa3377`; the correction commit that
publishes this file follows.
**Remote:** `origin/freebuff/icarus-integration-cross-agent-handoff`; the remote ref matched
`5782ec4c` before this handoff was published. Resolve the current tip rather than assuming it equals
the evidence hash above.

**Boundary:** research and paper/shadow only. `execution_authorized=false`. No live broker arming,
execution-gate change, merge, provider call, credential read, restart, or live authority change was
performed. No merge authority is implied by this record.

**Publication:** the branch itself is pushed to GitHub. The canonical
`reppiks490/icarus-owner-actions` coordination bus is not writable from this workspace, so the
coordination records under `coordination/bus/` are `LOCAL_MIRROR_ONLY` and must be relayed by a
writer that can reach the canonical bus.

**Read the correction first:** commit `a7bff05e` claimed to make the native recovery tests
load-tolerant, but its retry was **dead** — the deterministic `run_id` made `_claim` refuse every
second attempt. Audit pass 2 caught it. Commit `7e1dae47` is the real fix and the only retry
implementation to rely on. Do not cite `a7bff05e` alone as evidence of recovery.

---

## 1. Read this first

1. This file — result, commit ledger, verification, limits, and stopping point.
2. [Machine-readable manifest](../../coordination/CODEX_HANDOFF_20261204.json) — the same facts for
   tooling.
3. [Local coordination summary](../../coordination/bus/summaries/freebuff-20261204-whole-system-certification.json)
   and [COMPLETE event](../../coordination/bus/events/2026/12/04/freebuff-20261204-whole-system-certification/20261204T163601Z-complete-whole-system-certification.json).
   The [session definition](../../coordination/bus/sessions/freebuff-20261204-whole-system-certification.json)
   is the local session record.
4. [Codex handoff event](../../coordination/bus/events/2026/12/04/freebuff-20261204-whole-system-certification/20261204T172959Z-handoff-codex.json)
   in the local mirror (published before the full-suite run; §6 carries the later receipt).
5. [HANDOFF_LOG.md](../../HANDOFF_LOG.md) — the chronological work log; the 2026-12-04 entry is the
   short form of this handoff.
6. [AGENTS.md](../../AGENTS.md) — federation, data-evidence, execution-boundary, and coordination
   rules.
7. [Prior Codebuff → Codex handoff](CODEBUFF_TO_CODEX_20261203.md) — the earlier campaign and its
   still-open history. This document does not restate that 744-line record.

Do not claim a canonical-bus publication, a current provider entitlement, or a green full suite
without re-reading the canonical repository and the Engine evidence. Absence is not completion.

---

## 2. Executive result

| Workstream | Result | Principal files |
|---|---|---|
| Native contract validation reliability | Git source identity is bounded separately from the worker; the server uses the 5s contract maximum; the synchronous admin cycle is capped to one candidate; `close()` joins the combined window | `icarus_engine/ascendancy/native_validation.py`, `icarus_engine/server.py` |
| Native retry identity | A timeout can create a genuinely new attempt; deterministic source/observation inconclusives cannot; stale windows cannot re-run an advanced candidate | `icarus_engine/ascendancy/native_validation.py`, `tests_engine/test_native_validation.py` |
| Workspace and restart test reliability | Independence proofs use 10s settle / 30s hold windows; the selected-sampler proof uses 60s; the bare Python 3.10 rehearsal receives installed `tzdata` | `tests_engine/test_workspace_jobs.py`, `tests_engine/test_workspace_panels.py`, `tests_engine/test_restart_defaults.py` |
| Whole-system census | `icarus-engine doctor` certifies 52 subsystems / 5 agents, unique ids, known owners, required fields, a stable SHA-256, and 7 shipped package surfaces | `icarus_engine/doctor.py`, `tests_engine/test_doctor.py` |
| Coordination and handoff | Local bus session/COMPLETE/summary and this Codex handoff; canonical bus unavailable | `coordination/bus/`, `coordination/CODEX_HANDOFF_20261204.json` |

The branch is **not fully green**. The full suite was run end-to-end at `f15b8d7f` without
`--maxfail`: **4,559 passed / 170 skipped / 113 subtests passed / 3 failed** in 7,420.20s (exit 1).
None of the three failures traces to this session's changes. §6 is the canonical receipt and failure
record; §7 states the limits.

---

## 3. Native contract validation — the important change

### 3.1 Budget separation

Before this pass, the git source check and the worker shared one `worker_timeout` (2s on the
operator path). The worker alone measured 1.81–1.98s, so a loaded host could turn a valid contract
into an INCONCLUSIVE without giving the worker a fair window.

`6f2607ea` changed the ordering:

- `_SOURCE_CHECK_SECONDS = 3.0` bounds only the two git calls (`remote get-url` and `rev-parse`).
- The worker starts after the source check and receives the full `worker_timeout`.
- The worker budget is still clamped to the candidate's remaining wall budget.
- `close()` joins `_SOURCE_CHECK_SECONDS + worker_timeout + 1`.
- `icarus_engine/server.py` constructs the operator validator with `worker_timeout=5`.
- The synchronous admin endpoint calls `run_once(max_candidates=1)`, so a bounded control client
  cannot outlive a four-candidate batch of 3s + 5s attempts.

### 3.2 The dead retry and the real fix

`run_id` was a deterministic SHA-256 over candidate id, stage, implementation hash, and source
check. `_claim` refused any `run_id` already in `runs`. An INCONCLUSIVE timeout leaves the candidate
at `CONTRACT_VALIDATION` and its run row at `SUBMITTED`. The next cycle therefore computed the same
`run_id`, `_claim` returned `False`, and the candidate was wedged indefinitely. `a7bff05e` added a
test-level `runner.run_once()` retry but did not change the identity; audit 2 proved the retry never
created a run.

`7e1dae47` fixes the cause:

- `_next_attempt(candidate_id)` reads the latest run by `rowid` and the total run count.
- It returns the total (a new attempt identity) **only** when the latest run is `SUBMITTED`, its
  receipt has `worker_error` in `{TimeoutExpired, OSError}`, and both local source flags are true.
- A deterministic source or observation INCONCLUSIVE returns `0`, so the original identity is
  reused and `_claim` still refuses it.
- The timeout report now records `source_check`, so the policy can distinguish "worker was killed by
  load while the source was valid" from "the source was already known bad."
- `run_id` includes `"attempt": total` only when a retry is allowed. The first attempt and
  deterministic failures keep the old identity byte-for-byte, so pre-existing runs are not silently
  reinterpreted.
- `_claim` additionally refuses a candidate whose evaluator `next_stage` is no longer
  `CONTRACT_VALIDATION`, so a stale window cannot re-run a candidate another cycle already advanced.
- The candidate's own resource budget still bounds the number of retries.

A forced-timeout regression, `test_inconclusive_attempt_can_be_retried_with_a_fresh_run_id`, sets
`worker_timeout=.00001`, runs once, asserts INCONCLUSIVE, restores a 30s test-only window, runs
again, and asserts a second run, `submitted_count=1`, `run_count=2`, and `SMOKE_NULLS`. The background
lifecycle and blocked-receipt recovery tests retry one transient INCONCLUSIVE with a 30s window. The
dedicated timeout-contract test is unchanged and still asserts that a forced timeout is
INCONCLUSIVE and leaves the candidate at `CONTRACT_VALIDATION`.

**Scope of the 30s test window:** the regression proves attempt identity and admission, not that a
production worker always completes within the public 5s ceiling. The server path's
`worker_timeout=5` exercises the 5s boundary; `test_timeout_is_inconclusive_with_measured_usage`
forces `.00001` and covers the timeout contract, not the 5s ceiling. Do not describe the regression
as proof that the public ceiling is immune to host load.

---

## 4. Other workstreams

### 4.1 Workspace independence proofs

`tests_engine/test_workspace_jobs.py` now uses shared `_SETTLE = 10` and `_HOLD = 30` seconds instead
of 0.5s/2s/3s. The assertion is "CC2 is not blocked by CC1's held transaction," not "a correct commit
finishes in half a second." `tests_engine/test_workspace_panels.py` uses `_STARTUP_SECONDS = 60` for
the selected-sampler startup proof. These are scheduling tolerances; the held-transaction invariant
is unchanged.

### 4.2 Python 3.10 restart rehearsal

The deliberate `-S` Python 3.10 rehearsal hid the installed `tzdata` package from `site-packages`
and failed with `ZoneInfoNotFoundError: America/New_York`. `tests_engine/test_restart_defaults.py`
now passes the installed `tzdata` directory through `PYTHONTZPATH`; both `--capture-current` and
`--prepare` pass on the actual 3.10 interpreter. The production dependency declaration is unchanged.

### 4.3 Whole-system doctor census

`icarus_engine/doctor.py` adds `_whole_system_census`:

- Loads the canonical `brain.AGENTS` and `brain.SUBSYSTEMS` (52 subsystems / 5 agents).
- Rejects duplicate ids, missing required fields (`id`, `title`, `owner`, `job`), and owners that
  are neither a subsystem nor an agent id.
- Emits a stable SHA-256 over `{"agents": ..., "subsystems": ...}` as
  `subsystem_registry_sha256`.
- Checks that all 7 packages declared in `pyproject.toml` are discoverable on the import path:
  `icarus_engine`, `icarus_bridge`, `icarus_plant`, `icarus_control`, `icarus_futures`,
  `icarus_mobile_gateway`, `icarus_agent`.
- `tests_engine/test_doctor.py` covers the happy path, duplicate/orphan rejection, digest stability,
  and `pyproject.toml` include-list drift.

This certifies registry structure and package discoverability, not the runtime health of each
subsystem.

---

## 5. Commit ledger

| # | Commit | UTC | Subject | Note |
|---:|---|---|---|---|
| 1 | `6f2607ea4f31caa95b4cf8fead2727ccf2b5bd61` | 2026-12-04T16:36:01Z | Make whole-system certification load-tolerant and add a fabric census | Native budget split, server 5s + one-candidate sync cycle, workspace/tzdata reliability, doctor census |
| 2 | `a7bff05e8281cf79710a11353fe38f711a78dfaa` | 2026-12-04T16:52:30Z | Make native recovery tests load-tolerant and publish the bus record | **Retry was dead**; local bus session/COMPLETE/summary added |
| 3 | `97f8e9ab1b1726b9611f5285c3fbbb5995d560d1` | 2026-12-04T16:53:27Z | Align the bus COMPLETE record with both pushed commits | Timestamp/evidence correction only |
| 4 | `7e1dae47fc425fac336a828dc365fec829b14960` | 2026-12-04T17:11:01Z | Make native retries attempt-unique and transient-only | The real retry fix; forced-timeout regression; 19/19 native |
| 5 | `5782ec4c46d97691fee7b306952322b39e7e78bc` | 2026-12-04T17:15:05Z | Record the final pushed head and stopping point | Names `7e1dae47` as the certified code head |
| 6 | `6cf086d9092db7b4d3e42e52fdac2c38dd8d36ce` | 2026-12-04T17:29:59Z | Document the certification pass for Codex | Markdown, manifest, HANDOFF event, work-log pointer |
| 7 | `3aa49548cd65d877e422bf100cf24acc1fcbbe39` | 2026-12-04T17:39:50Z | Correct the Codex handoff evidence details | 14-file tail, three isolated runs, ABSENT roles, 5s attribution |
| 8 | `ecfa3377f0508a47ba0ebdb071e78048921e09bd` | 2026-12-04T17:44:34Z | Reconcile the Codex handoff commit range and tip | 28-commit code push vs 31-commit documentation tip; full-suite head |

The parent of commit 1 is `bc667676`; the code-push range `e5ef4b9f..5782ec4c` contains 28
commits because earlier local campaign commits were published by the same fast-forward. This session
authored the five session rows above, not the other 23. Adding `6cf086d9`, `3aa49548`, and
`ecfa3377` makes 31 commits through `ecfa3377`; the correction commit that publishes this file is
later.

`main` was observed to advance externally from `140d08b6` to `18ba53a4` during this work. This lane
only pushed the feature branch and did not touch `main`.

---

## 6. Verification

All commands use `python -m pytest -o addopts="" -q -p no:cacheprovider` unless noted.

| Surface | Result | Notes |
|---|---|---|
| `tests_engine/test_native_validation.py` | **19 passed in 68.93s** | Includes the forced-timeout regression. A final independent audit re-ran the file: 19 passed in 57.56s. |
| Server native path (`test_ascendancy_server.py -k native_validation`) | **2 passed in 7.01s** (final audit) | The repaired case also passed three repeated isolated runs (6.04s, 4.73s, 6.74s); `-k native_validation` selects two tests. |
| `tests_engine/test_workspace_jobs.py` | **45 passed** | Independence proofs with 10s/30s windows. |
| Python 3.10 restart rehearsal | **2 passed** | `--capture-current` and `--prepare`; 30.16s under load in one run. |
| `tests_engine/test_doctor.py` | **10 passed** | Census, mutations, pyproject drift. |
| Tail from `test_workspace_intelligence_panels.py` (14 files; exact command in the manifest) | **293 passed / 1 skipped / 2 failed in 1188.52s** | Sampler failure used the pre-fix 3s window; remaining failure is the Windows symlink fixture. |
| Full suite (`tests_engine tests`) at `f15b8d7f` | **4,559 passed / 170 skipped / 113 subtests / 3 failed in 7,420.20s (2:03:40); exit 1** | Python 3.11.9, pytest 9.2.0, Node 26.13.0, `TZ=UTC`, Chromium available; no `--maxfail`; exact command in the manifest. |
| Local coordination mirror | **valid; 35 events / 3 sessions / 3 summaries** | `validate` exit 0; `report` exit 0, live CLEAR, lifetime CLEAR (34 events before the Codex handoff event). DATA, SCIENCE, and RELIABILITY are ABSENT in this local mirror; absence is not completion. |
| `git diff --check` | clean | Worktree clean at the final metadata commit. |

**Load caveat.** Before the attempt-identity fix, one native full-file run at 177s under peak host
contention produced 16/18: two real-worker tests recorded INCONCLUSIVE at the public 5s ceiling. The
pair passed immediately on retry (9.66s), the file then passed 18/18, and after `7e1dae47` the file
passed 19/19. The policy now retries only transient timeouts with a valid local source; deterministic
inconclusives are not retried.

**Full-suite receipt at the then-pushed documentation head.** At `f15b8d7f`, the repository suite was run
end-to-end with no `--maxfail`:

```sh
TZ=UTC python -m pytest tests_engine tests -q -o addopts="" -p no:cacheprovider \
  -rEf --durations=20 --continue-on-collection-errors
```

It completed in **7,420.20s (2:03:40)** with **4,559 passed, 170 skipped, 113 subtests passed, and 3
failed**, exit 1. The environment was Python 3.11.9 / pytest 9.2.0 / Node 26.13.0 with `TZ=UTC` and
Chromium available. This is the CI-primary 3.11 environment, not the Python 3.10 restart target, and
the mobile/npm CI job was not run.

**The receipt covers the pushed tip.** As of the final audit, HEAD and the remote ref both resolved to
`4834e50f`; every commit after `f15b8d7f` changes only `HANDOFF_LOG.md`, the two coordination JSON
records, and this file. No code or test file changed, so the tested tree at the pushed tip is
identical to the receipt head and the result above applies to it. A consumer that needs the exact
tested revision should use `f15b8d7f`; the tip is `git rev-parse HEAD`.

The three failures, classified separately:

1. **Intermittent browser deadline test.**
   `test_workspace_dashboard_browser.py::test_main_automatic_status_survives_a_chart_deadline_and_chart_recovers`
   timed out on its 14s wait for the chart deadline message during the full run. It then passed 4/4
   isolated runs here (32.57s, 33.39s, 27.45s, 31.34s); an independent rerun observed 1 failure in 5
   additional isolated runs. This is intermittent/timing-sensitive; the cause is unresolved. A later
   independent audit passed it in 83.24s.
2. **Environment-only symlink fixture.**
   `test_workspace_research_panels.py::test_research_rejects_linked_private_state_before_native_open`
   raises `OSError: [WinError 1314]` while creating its directory symlink. It fails deterministically
   on this Windows host without symlink privilege; it is not a product assertion failure.
3. **Unresolved Yahoo pacing failure (not environment-only).**
   `test_yahoo_request_pacing.py::test_shared_client_paces_concurrent_request_starts` observed a 15ms
   minimum gap against a 30ms threshold and failed 4/10 isolated runs (an independent run saw 0.0ms).
   A later independent audit passed it 5/5, so the failure is intermittent. The client reserves slots
   under a lock, but the test timestamps `urlopen` calls after that lock is released; the actual-start
   versus reservation contract remains unresolved. Neither the client nor the test was changed by this
   session.

The earlier committed record at `0c452653` (**4461 passed / 157 skipped / 2 failed / 113 subtests**
in 4107.92s) remains historical, not evidence for this head. The old no-maxfail attempt killed at 93%
remains historical; its 48 unsummarized FAILED/ERROR lines are still not counted as code failures.

---

## 7. Known limits and blockers

1. **Full-suite certification is open, not green.** The suite ran at `f15b8d7f`: 4,559 passed / 170
   skipped / 113 subtests / 3 failed in 7,420.20s, exit 1. Do not describe the branch as fully green.
   The run used Python 3.11.9 (CI primary), not the Python 3.10 restart target, and did not include
   the mobile/npm CI job. The 3.10-focused restart tests passed separately. The five session commits
   changed `icarus_engine/server.py` only in native-validation construction and the admin validation
   endpoint; none of the three failures exercises those hunks, and the failure files have no diff
   from `bc667676` to `HEAD`.
2. **Dashboard browser deadline test is intermittent.** The full run timed out waiting 14s for the
   chart deadline message. It passed 4/4 isolated runs here (27.45–33.39s) and a later independent
   audit passed it in 83.24s, but another independent rerun observed 1 failure in 5 additional isolated
   runs. The cause is unresolved; treat it as timing-sensitive until diagnosed with captured page state.
3. **Yahoo pacing test is an unresolved pacing failure, not environment-only.** It failed 4/10
   isolated runs, with a 15ms minimum observed gap against the 30ms threshold (an independent run saw
   0.0ms), then passed 5/5 in a later independent audit. The client reserves slots under a lock, but
   the test timestamps `urlopen` calls after the lock is released, so the actual-start versus
   reservation contract is unresolved. Neither file was changed by this session; do not weaken the
   assertion without deciding that contract.
4. **Windows symlink fixture is environment-blocked.** `tests_engine/test_workspace_research_panels.py`
   cannot create its directory symlink on this host without privilege (`WinError 1314`). It fails
   deterministically before the product assertion; it is an explicit environment limitation, not a
   passing test.
5. **Workspace API teardown outlier.** One `test_workspace_api.py` teardown took **2,227s**, about 30%
   of the full-suite wall time. It is a test-isolation defect, not a product assertion failure, but it
   can leave the host loaded enough to destabilize later browser tests. It was not changed here.
6. **Canonical bus is not writable here.** The local mirror is `LOCAL_MIRROR_ONLY`; a writer with
   access must relay the records. Do not claim the canonical bus saw this session.
7. **Retry regression scope.** The regression's second attempt uses a test-only 30s window to prove
   identity/admission. The public 5s ceiling is covered separately; do not conflate the two.
8. **No merge authority.** The branch is pushed, not merged. `main` advanced externally; re-check
   heads before any integration.
9. **Provider/data claims.** This pass made no provider call, credential read, or freshness claim.
   Re-read the canonical data/evidence files named by `AGENTS.md` before asserting source coverage.
10. **Local mirror role gaps.** The report lists DATA, SCIENCE, and RELIABILITY as ABSENT. Absence is
    not completion; the local mirror is not full cross-role evidence.

---

## 8. Audit trail

Three independent audit passes reviewed the code work, and the documentation then received its own
three-pass audit. The material corrections were:

1. **Shared native deadline.** The first split still let the source check consume the worker budget.
   Fixed by the independent 3s source window and the worker's full timeout.
2. **Dead retry.** `a7bff05e` added retry calls, but the deterministic `run_id` made `_claim` refuse
   them. Audit 2's direct probe showed the second cycle creating no run. Fixed by `7e1dae47` with
   `_next_attempt`, transient-only policy, and the forced-timeout regression.
3. **Final-head metadata.** The bus summary still pointed at `a7bff05e`/`6f2607ea` as the remote head.
   Corrected in `97f8e9ab` and `5782ec4c`.
4. **Documentation consistency.** `3aa49548` fixed the 14-file tail list, the 3/3 wording, the ABSENT
   roles, and the 5s attribution; `ecfa3377` reconciled the 28-commit code-push range with the
   documentation tip. This correction aligns the HANDOFF event's publication time and the summary's
   push boundary.
5. **Post-run record.** The full suite was then run at `f15b8d7f`; three tests failed, none in a path
   changed by this session. This addendum replaces the stale “not run” claim and separates the
   environment limit from the intermittent browser and unresolved Yahoo timing failures.

Audit reports are review evidence, not a substitute for your own verification.

---

## 9. Stopping point and next actions for Codex

**Stopping point:** the commit publishing this file on
`freebuff/icarus-integration-cross-agent-handoff` (the full-suite receipt was taken at `f15b8d7f`;
certified code head `7e1dae47`; code-push evidence head `5782ec4c`). As of the final audit the pushed
tip was `4834e50f`, and every commit after the receipt head touches only documentation/metadata, so
the tested code and test tree is unchanged. The worktree is clean, the branch is pushed, and it is
unmerged. The full suite was run at `f15b8d7f` and is **not green**: 4,559 passed /
170 skipped / 113 subtests / 3 failed in 7,420.20s (exit 1). This lane is stopped and waiting for a
new owner/Codex request.

Codex's useful sequence:

1. `git fetch origin` and `git rev-parse HEAD`; verify the remote ref, the five session code commits,
   and the three documented documentation commits.
2. Review the full-suite receipt in §6. If Python 3.10 or mobile certification is required, run the
   documented suite separately in that environment; do not count a focused pass as a full-suite pass.
3. Exercise the symlink fixture on a host with symlink privilege, or keep it explicitly unverified.
4. Resolve the Yahoo pacing contract (actual request starts versus reservation order) and make the
   dashboard deadline test deterministic. Both failures are outside this session's diff and remain
   unresolved; do not weaken the assertions to force green.
5. Read the local mirror and revalidate:
   `python -m icarus_control.integration_audit validate --mirror coordination/bus` and
   `report --mirror coordination/bus`. Relay the COMPLETE/HANDOFF records only if the canonical bus
   writer is available.
6. Review `7e1dae47` specifically: attempt identity, transient-only retry, `_claim` stage guard, and
   the forced-timeout regression. Do not revert to `a7bff05e`'s test-level retry.
7. Do not merge, arm live brokers, bypass gates, read credentials, call providers, or restart the
   runtime without owner authorization.

The stopping point changes only if the full suite is run clean at the head, the symlink fixture is
resolved or formally waived, the two timing failures are resolved, and the owner authorizes
integration.

---

## 10. References

- [Machine-readable handoff](../../coordination/CODEX_HANDOFF_20261204.json)
- [Local session summary](../../coordination/bus/summaries/freebuff-20261204-whole-system-certification.json)
- [COMPLETE event](../../coordination/bus/events/2026/12/04/freebuff-20261204-whole-system-certification/20261204T163601Z-complete-whole-system-certification.json)
- [Codex handoff event](../../coordination/bus/events/2026/12/04/freebuff-20261204-whole-system-certification/20261204T172959Z-handoff-codex.json)
- [Chronological work log](../../HANDOFF_LOG.md)
- [Prior Codebuff → Codex handoff](CODEBUFF_TO_CODEX_20261203.md)
- [Coordination mirror README](../../coordination/bus/README.md)
- `AGENTS.md`, `docs/AI_DATA_ACCESS.md`, `GITHUB_NATIVE_DATA_FEDERATION.md` — federation and
  evidence rules.
