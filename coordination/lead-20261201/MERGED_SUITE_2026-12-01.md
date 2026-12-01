# Merged engine suite — 2026-12-01

Status: **SCRATCH MERGED TREE, `tests_engine`, NON-BROWSER TESTS ONLY.** This
is a broader verification of the three-lane merge plus G3 than the focused
suites, but it covers `tests_engine` only, not every test tree in the
repository. It is not hosted CI and does not include the browser harnesses.

## Method

Tree: `/tmp/icarus-rehearsal`, scratch merge at `7add9c8e` (the same tree used
for the G3 proof; base `main` `368ca57f`). The tree contains the three worker
lanes after the 10-path DATA resolution and the final G3 test patch.

Collection (`tests_engine`): **4,588 tests**. Seven `*browser*.py` harnesses account for **124
tests**; they require Chromium/Playwright and were excluded. The remaining
**4,464 tests** were split into six bounded file groups and run sequentially
with:

```bash
TZ=UTC PYTHONPATH=/tmp/icarus-rehearsal \
  /workspace/chats/fefde241e0f154e517d815bf/.venv/bin/python \
  -m pytest $(cat /tmp/groupN.txt) \
  -q -p no:cacheprovider -o addopts=''
```

The initial four-way partition put the last files in group 4; group 4a
completed normally. The combined group 4b run was then terminated by the
five-minute command wrapper at 64% after 295s, with no failure reported before
the cutoff. Group 4b was rerun as two smaller groups (4b1 and 4b2); both
completed with no failures. The combined 4b run is therefore cut off, not
proven slow, and the split reruns are the evidence for 4b's files.

## Results

| Group | Tests | Passed | Skipped | Duration |
|---|---:|---:|---:|---:|
| 1 | 1,104 | 1,100 | 4 | 117.20s |
| 2 | 1,094 | 1,086 | 8 | 52.35s |
| 3 | 1,097 | 1,095 | 2 | 110.26s |
| 4a | 392 | 386 | 6 | 50.20s |
| 4b1 | 508 | 503 | 5 | 188.25s |
| 4b2 | 269 | 267 | 2 | 62.21s |
| **Total** | **4,464** | **4,437** | **27** | **580.47s** |

Additional pytest subtests passed: 111. Zero failures.

Excluded browser files:

```
tests_engine/test_connections_layout_browser.py
tests_engine/test_paper_pnl_browser.py
tests_engine/test_runtime_layout_browser.py
tests_engine/test_subsystem_connections_browser.py
tests_engine/test_workspace_dashboard_browser.py
tests_engine/test_workspace_performance_browser.py
tests_engine/test_workspace_power_browser.py
```

## What this proves

The merged engine tree has no non-browser test regressions relative to its own
suite: 4,437 pass and 27 skip. This is stronger evidence than the focused
DATA/RELIABILITY/INTEGRATION commands alone. `MERGED_SUITE.json` carries each
group's exact file list so the partition is reproducible.

It does **not** prove hosted CI, the excluded browser tests, Windows, provider
access, phone pairing, or a live restart. Those remain owner/CI gates. The
scratch tree is not a published branch and must not be merged as-is; the owner
must apply the G3 patch through the authorized PR.
