# Federation health, deeper pass — 2026-12-03 (Talos)

Adds to `FEDERATION_REPO_MATRIX_20261202.md`, which remains the reference for 2026-12-02's window. This pass
re-read every default-branch tip before reusing a single verdict, and it found two things that changed overnight:
Engine `main` moved, and the canonical health file changed its verdict for the first time in the window.

## 1. Tips re-read (2026-12-03T01:15Z)

| repo | tip | where it stood on 2026-12-02 |
|---|---|---|
| Icarus | `9b960cc0` 2026-12-02T08:57Z | unchanged |
| Icarus-engine | **`3abe9f08` 2026-12-03T01:10:33Z** | was `f7db3626` 18:30Z; **5 commits landed overnight**, all `[skip ci]` |
| icarus-owner-actions | `02777461` 2026-12-02T14:10Z | unchanged |
| icarus-csv-evidence-lab | `76ec8d5b` 2026-12-02T13:57Z | unchanged |
| icarus-causal-router | `3239192f` 2026-10-25 | unchanged |
| divine-providence | `c7d57c3c` (main); branch push 2026-12-02T02:17Z | unchanged on main |
| umbra-sovereign-worlds | `b18d8a1a` (main) | **branch pushed 2026-12-03T00:57Z** |
| builds | `eabb38ba` 2026-12-02T09:19Z | unchanged |

Every other org repository is unchanged since the matrix pass. All 41 remain public; write access is still
`reppiks490/Icarus` only.

## 2. The 37th `FAILING` did not exist yesterday

Live `automation_intelligence/sentinel/data_health.json` at 2026-12-03T01:10:33Z:

```
"counts": {"BLOCKED": 6, "DEGRADED": 3, "FAILING": 37, "OK": 35, "STALE": 5}
```

The matrix recorded `FAILING: 36` and attributed all of it to 34 cached feeds + 2 genuine workflow failures.
Enumerating the 86 source rows live gives the third workflow entry:

```
FAILING workflow:cl-depth-sweep.yml                     latest run failure
FAILING workflow:databento-depth-research-context.yml    latest run failure
FAILING workflow:interrepo-peer-intelligence.yml        latest run cancelled
```

Run `46980829880` (`workflow_run`, head `75d2a1f3`) was created 22:02:41Z, cancelled 22:04:36Z, and its
`/jobs` endpoint returns `total_count: 0` — **cancelled while queued, no job ever started**. The lane's real last
execution is `46980276682` (`0759540b`): `export` job, 14 steps, `success`, updated **22:05:11Z**, i.e. after the
cancel. So no work failed; `FAILING` is a classifier artefact, and it is what tipped federation health (below).
Fix and measured A/B: `coordination/engine-fix/ENGINE_FIX_RECEIPT_20261203.md` (37 → 2 with both Engine fixes;
baseline recomputation reproduces the committed counts exactly).

## 3. Federation health flipped GREEN → DEGRADED at 01:10Z, and the chain is complete

`automation_intelligence/cl_lab/federation_health.json`:

| field | 16:14:07Z (unchanged since 12-02) | 01:10:14Z |
|---|---|---|
| `verdict` | `GREEN` | **`DEGRADED`** |
| `peer_packet_age_s` | 331.6 | **11110.1** |
| `reasons` | `[]` | `["peer packet age 11110.1 s exceeds 1800 s"]` |
| `scheduled_runs_24h` | `restored-five-durability-watchdog: 3` | `restored-five-durability-watchdog: 2` |

11110.1 s before 01:10:14Z is 22:05:11Z — the `interrepo-peer-intelligence` success above. So:

1. the lane's last successful export was 22:05:11Z on 2 Dec;
2. the newest attempt (22:02:41Z) was cancelled in the queue, so no later export ran;
3. all later triggers on that lane were `skipped` (a `[skip ci]` commit lands about hourly and fires
   `workflow_run`, which the job `if:` skips), so the packet aged past 1800 s;
4. `federation_health` therefore reported `DEGRADED` with the age reason;
5. the same age is why `interrepo-peer-intelligence.yml` (sentinel `stale_h` = 1) is `STALE` once the cancel is
   classified correctly.

This is the first live firing of the 1800 s freshness gate in the window, so it is the empirical support for
the matrix's durability claim: a scheduled producer alone does not hold the window; only repeated successful runs
(or an external dispatch) do. It also shows the sentinel reports the consequence twice — once as `STALE` on the
workflow, once as `DEGRADED` on federation health — and both are truthful after the fix.

## 4. `umbra-sovereign-worlds` "pushed today" is a telemetry ref, not main

`main` is still `b18d8a1a` (2026-11-24). The repository's `pushed_at` of 2026-12-03T00:57Z is a branch push:
every event is a `PushEvent` to `refs/heads/telemetry/myriad-live` with `size: 0` (no commits — an empty
workflow-dispatch ref update, roughly hourly). This does not change the matrix's "healthy" triage: 94 runs, latest
three green on `b18d8a1a`, local `npm test` 31/31.

## 5. `divine-providence` PR #61: the blocker is `draft`, not CI

Re-read live: `mergeable: true`, `mergeable_state: "clean"`, `draft: true`, head `codex/icarus-loopback-client-20261026@d8b49aee`,
base `main@c7d57c3c`, `updated_at 2026-10-26T22:18:52Z`, **0 review comments**. The head's 19 checks are
18 `success` plus `publish` `skipped`. So the durable artifact (`d8b49aee`, bundle `82e650f6…`) is conflict-free
against current main; marking it ready and merging is a one-click owner action. It is not waiting on CI or review.

## 6. Claim register (C15–C19, additions)

| # | claim | evidence | disposition |
|---|---|---|---|
| C15 | the live `FAILING: 37` includes a queue-cancelled workflow | `/actions/runs/46980829880` → `conclusion: cancelled`, `jobs total_count: 0`; `/actions/runs/46980276682` → 14-step `success`, `updated_at 22:05:11Z`; live `data_health.json` row cites the cancelled run | supported |
| C16 | the sentinel baseline reproduces the committed counters | `build()` on 15 fetched run lists + tree receipts at 01:20:01Z → `{6,3,37,35,5}`, identical to the 01:10Z file; patched → `{6,37,2,35,6}` | supported |
| C17 | federation health went DEGRADED because the peer packet aged out | `peer_packet_age_s 11110.1` at 01:10:14Z points at 22:05:11Z, the last successful export; later attempts cancelled/skipped | supported |
| C18 | umbra's 2026-12-03 push is meaningful work | events are `PushEvent` to `telemetry/myriad-live`, `size: 0`; `main` unchanged at `b18d8a1a` | **corrected**: ref update only |
| C19 | PR #61 is blocked on CI/review | 18/19 checks `success` (`publish` `skipped`), `mergeable_state: clean`, `draft: true`, 0 review comments | **corrected**: the blocker is draft status |

## 7. What is still open

1. `contents:write` on `reppiks490/Icarus-engine` — the only credential item.
2. If the Engine fix lands, its hourly sentinel rewrites `data_health.json` to `FAILING: 2`; that is the
   completion signal to watch, not a new task.
3. `interrepo-peer-intelligence` will keep reporting `STALE`/`DEGRADED` until something refreshes the packet; the
   fix classifies it truthfully but cannot make it deliver (that needs a successful run or an external dispatch).

No `main` push, no merge, no provider call, no credential, no live arming. `execution_authorized=false`.
