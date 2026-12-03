# Engine data-health fix on `3abe9f08` — 2026-12-03 (Talos)

Supersedes `ENGINE_FIX_RECEIPT_20261202.md` as the applicable artifact. That receipt's fix (`26d38245`, parent
`61069019`) still applies but is now two main commits behind; this one is built on the tip main had at
2026-12-03T01:10:33Z. Both defects below are in `tools/data_sentinel.py` and both are measured, not inferred.

## Artifacts

| artifact | path | sha256 | size |
|---|---|---|---|
| base (public main) | `3abe9f08fa330453a69f77dcac828926f5967d19` | — | 2026-12-03T01:10:33Z |
| fix commit `b7d4a8f76851a079e237b9cd90b770a8ab86173f` | in bundle below | — | — |
| thin bundle | `coordination/engine-fix/engine-health-b7d4a8f7-thin.bundle` | `6468ce00a17b69812a81a16c624e300cc7e76d31e03c2981c175cd90142c41db` | 2,327 B |
| patch | `coordination/patches/engine-health-verdicts-20261203.patch` | `f21647d4488b5c20ba4c941ffcd89a3ae1a9ca97bb97b52700c9d0216e111b34` | 117 lines |

Prerequisite: the public main commit `3abe9f08`. The bundle is thin for the same reason as before (Engine `main`
has 18,523+ commits and Git 2.43 cannot record a shallow boundary in a bundle), so the restore fetches the base
first — one command, and the base is already main.

## Defect 1 — cached feeds were counted as failed collections

`tools/data_sentinel.py:cl_feeds` maps `status: "cached"` to `FAILING`. The live
`automation_intelligence/cl_lab/feeds_manifest.json` has **54 feeds: 20 `ok`, 34 `cached`**
(`error: "root not in CL_DATABENTO_ROOTS"`), and those 34 carry real stored rows (110k–158k each). A cached entry
is a bounded configuration gap, not a failed collection. The fix makes `cached` → `DEGRADED` with the row count in
the reason, keeps genuine errors `FAILING`. Covered by `test_cached_feed_is_degraded_not_failing`.

## Defect 2 (new) — a queue-cancelled run was reported as a failed workflow

`workflows()` filters `skipped` runs but keeps `cancelled`, and judges the lane on the newest by `created_at`.
For `interrepo-peer-intelligence.yml` the newest non-skipped run is **46980829880**, cancelled on `75d2a1f3`:
created 22:02:41Z, cancelled 22:04:36Z, and `/jobs` returns `total_count: 0` — **no job ever started**, so no
work failed. A success finished *after* it: run **46980276682** on `0759540b`, 14-step `export` job, `success`,
updated 22:05:11Z. The live `data_health.json` therefore reports
`FAILING workflow:interrepo-peer-intelligence.yml | latest run cancelled`, which is the third workflow `FAILING`
entry and the 37th `FAILING` source overall.

The fix: when the newest completed non-skipped run is `cancelled` and a `success` run finished at or after it, judge
the lane on that success. A cancel that nothing recovered stays `FAILING` (test
`test_unrecovered_cancelled_run_stays_failing`). After the fix the lane is `STALE` —
"last success 3.2 h ago (expected within 1 h)" — which is the truthful verdict: the refresh lane is not delivering,
but nothing failed. `tests.yml` has the same cancel/recovery shape; its newest run is already `success`, so its
verdict does not change.

## Live reproduction and measured A/B

All 15 `WORKFLOWS` run lists were fetched and cached (`/tmp/runs/*.json`), then `build()` was run on the same
receipts and payloads at 2026-12-03T01:20:01Z under both rule sets:

| rules | counts |
|---|---|
| committed `3abe9f08` (baseline) | `{"BLOCKED": 6, "DEGRADED": 3, "FAILING": 37, "OK": 35, "STALE": 5}` |
| both fixes (`b7d4a8f7`) | `{"BLOCKED": 6, "DEGRADED": 37, "FAILING": 2, "OK": 35, "STALE": 6}` |

The baseline row reproduces the committed `automation_intelligence/sentinel/data_health.json` counts at 01:10Z
**exactly**, so the A/B is on live inputs, not a fixture. `FAILING` falls 37 → 2; the two that remain are the
genuine workflow failures (`cl-depth-sweep.yml`, `databento-depth-research-context.yml`). `cl_feeds` alone:
`54` rows, `{'OK': 20, 'DEGRADED': 34}`, feed `FAILING []`.

## Restore proof (executed from the published bundle)

```
$ git clone -q --depth 1 --no-tags https://github.com/reppiks490/Icarus-engine.git engrestore
$ git rev-parse HEAD
3abe9f08fa330453a69f77dcac828926f5967d19
$ git fetch './eng-health-20261203-thin.bundle' \
    'refs/heads/talos/engine-health-verdicts-20261203:refs/heads/fix'; echo $?
0
$ git checkout fix && git rev-parse HEAD && git rev-parse HEAD^
b7d4a8f76851a079e237b9cd90b770a8ab86173f
3abe9f08fa330453a69f77dcac828926f5967d19
$ python -m pytest -q tests/test_data_sentinel.py tests/test_federated_data_surface.py
28 passed
$ build() recount at 01:20:01Z, restored tree
{"BLOCKED": 6, "DEGRADED": 37, "FAILING": 2, "OK": 35, "STALE": 6}
```

## Owner commands (exact)

```
git clone --depth 1 https://github.com/reppiks490/Icarus-engine.git
cd Icarus-engine                                   # HEAD = 3abe9f08 (main)
git fetch ../engine-health-b7d4a8f7-thin.bundle \
  'refs/heads/talos/engine-health-verdicts-20261203:refs/heads/fix'
git checkout fix                                   # HEAD = b7d4a8f7, parent 3abe9f08
git push origin fix:talos/engine-health-verdicts-20261203
# then open/refresh the PR against main
```

Patch route: `git checkout 3abe9f08 && git am ../engine-health-verdicts-20261203.patch`.
After the fix lands, the hourly `[sentinel] data health` run will rewrite `data_health.json` with
`FAILING: 2`; no other artifact changes.

## Open item

`contents:write` on `reppiks490/Icarus-engine` — the one owner-facing item, unchanged. No other item needs an
exception. `execution_authorized=false`.
