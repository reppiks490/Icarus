# Engine data-health fix on `3abe9f08` — 2026-12-03 (Talos)

Applicable artifact for Engine `main` at `3abe9f08fa330453a69f77dcac828926f5967d19`. Three changes in
`tools/data_sentinel.py`, all measured. Supersedes `ENGINE_FIX_RECEIPT_20261202.md` and the earlier
`b7d4a8f7` build of this artifact.

## Artifacts

| artifact | value | sha256 | size |
|---|---|---|---|
| base (public main) | `3abe9f08fa330453a69f77dcac828926f5967d19` (2026-12-03T01:10:33Z) | — | — |
| fix commit | `6f23eb5f3714ade513465c0ec53e177fd2dd578e`, parent `3abe9f08` | — | — |
| thin bundle | `coordination/engine-fix/engine-health-6f23eb5f-thin.bundle` | `9b359bbe285bfe6f300856267a1af1f0c102e4515f09bdb602afba5ac4268be1` | 2,683 B |
| patch | `coordination/patches/engine-health-verdicts-20261203.patch` | `e75716c503a57b4bd5cef03f0f6e455e650bbf9ce52fb6668fae4d93d9c583c2` | 141 lines |

The bundle is thin (prerequisite: the public main commit) because Engine `main` has 18,523+ commits and Git
2.43 cannot record a shallow boundary in a bundle. It was produced from a non-shallow clone; the restore below
fetches the base first.

## The three defects

**1. `cl_feeds`: cached feeds counted as failed collections.** `status: "cached"` → `FAILING`, although the
manifest has `54 feeds: 20 ok, 34 cached` (`root not in CL_DATABENTO_ROOTS`) with 110k–158k stored rows each.
Now `cached` → `DEGRADED` with the row count; genuine errors stay `FAILING`.

**2. `workflows`: a queue-cancelled run reported as a failed workflow.** `interrepo-peer-intelligence.yml`'s
newest non-skipped run is `46980829880` on `75d2a1f3`: created 22:02:41Z, cancelled 22:04:36Z, `/jobs` →
`total_count: 0` (no job ever started). A 14-step `export` success on `0759540b` finished after it, at
22:05:11Z (`46980276682`). A cancel that a later success supersedes is scheduler noise; a cancel nothing
recovered stays `FAILING`.

**3. (found by self-review, new) age came from the wrong run.** After recovery, the verdict was about the
superseding success but `age_h` still came from `ok[0]` (newest by creation), which can be a *different*
success with an older finish. The age now comes from `last` when `last` is that success. Pinned by
`test_recovered_age_comes_from_the_superseding_success` (two successes, recovered age 0.5 h vs `ok[0]`'s 0.9 h).

## Live reproduction and measured A/B (01:20:01Z)

All 15 `WORKFLOWS` run lists cached, then `build()` on the same receipts and payloads:

| rules | counts |
|---|---|
| committed `3abe9f08` | `{"BLOCKED": 6, "DEGRADED": 3, "FAILING": 37, "OK": 35, "STALE": 5}` |
| fix `6f23eb5f` | `{"BLOCKED": 6, "DEGRADED": 37, "FAILING": 2, "OK": 35, "STALE": 6}` |

The baseline reproduces the committed `data_health.json` counters at 01:10Z exactly. `cl_feeds` alone: 54 rows,
`{OK: 20, DEGRADED: 34}`, feed `FAILING []`.

## The two remaining `FAILING` rows are fail-closed gates, not code defects

- `workflow:cl-depth-sweep.yml` fails at step 16 **Enforce paid sweep durability**
  (`tools.databento_sweep_inventory --check`). Evidence: `databento_depth_sweep_primary.json` has
  `status: "CAP_REACHED"`, `bought: []`, `errors: []`, `cap_usd 33.315377`, `spent_before_usd 34.317511`;
  `databento_sweep_inventory.json` has `missing_paid_days: 22` (primary `paid_days: 18`, `vaulted_days: 0`).
- `workflow:databento-depth-research-context.yml` fails at step 10 **Refuse partial, empty or
  authority-bearing context**: the live context has `summary.accounts {"secondary": 67, "third": 64}` (no
  `primary`) and `source_feature_caches` length 1, while the gate asserts `primary > 0` and length `2`.

Both are correct refusals of a partial primary lane. They clear only when the primary Databento account can buy
days again — an owner funding decision, not a patch. All other sweep steps (9–15) completed successfully; the
sweep steps themselves are `continue-on-error`.

## Suites on the restored fix tree

| suite | result |
|---|---|
| `pytest tests/test_data_sentinel.py tests/test_federated_data_surface.py` | **29 passed** |
| `pytest tests_engine` | **654 passed, 17 subtests passed** (34.96 s) |
| `pytest tests` | **805 passed** (22.43 s) |
| `pytest tests_cl` | **167 collected, exit 0**, no failures |

## Restore proof (executed from the published bundle)

```
$ git clone -q --depth 1 --no-tags https://github.com/reppiks490/Icarus-engine.git engproof
BASE=3abe9f08fa330453a69f77dcac828926f5967d19
$ git fetch './engine-health-6f23eb5f-thin.bundle' \
    'refs/heads/talos/engine-health-verdicts-20261203:refs/heads/fix'; echo $?
0
$ git checkout fix && git rev-parse HEAD && git rev-parse HEAD^
6f23eb5f3714ade513465c0ec53e177fd2dd578e
3abe9f08fa330453a69f77dcac828926f5967d19
$ pytest -q tests/test_data_sentinel.py tests/test_federated_data_surface.py
29 passed
$ build() recount
{"BLOCKED": 6, "DEGRADED": 37, "FAILING": 2, "OK": 35, "STALE": 6}
```

## Owner commands (exact)

```
git clone --depth 1 https://github.com/reppiks490/Icarus-engine.git
cd Icarus-engine                                   # HEAD = 3abe9f08 (main)
git fetch ../engine-health-6f23eb5f-thin.bundle \
  'refs/heads/talos/engine-health-verdicts-20261203:refs/heads/fix'
git checkout fix                                   # HEAD = 6f23eb5f, parent 3abe9f08
git push origin fix:talos/engine-health-verdicts-20261203
# then open/refresh the PR against main
```

Patch route: `git checkout 3abe9f08 && git am ../engine-health-verdicts-20261203.patch`.

## Open items

1. `contents:write` on `reppiks490/Icarus-engine` — the only credential item.
2. Primary Databento cap/credit: raise it so `--account primary` can buy the 22 missing paid days, then
   dispatch `cl-depth-sweep` and let `databento-depth-research-context` re-run. Until then both rows stay
   `FAILING` by design, and the sentinel reporting them is correct.
3. After the fix lands, the hourly `[sentinel] data health` run rewrites the counters to `FAILING: 2`.

No `main` push, no merge, no provider call, no credential, no live arming. `execution_authorized=false`.
