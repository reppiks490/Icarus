# Browser verification — 2026-12-01

Status: **PARTIAL, NOT GREEN.** The seven browser files were executed against
the scratch merged tree with a real Chromium. This closes the “browser harness
not available” blocker for execution, but it does **not** close the browser
gate: 120 of 124 tests passed, 1 skipped, and 3 failed. Two failures are
pre-existing on `main`; one is an unresolved order/timing failure.

## Environment

- Python Playwright **1.65.3** in the chat venv.
- Playwright Chromium **159.0.8154.6** (headless shell), downloaded normally.
- The container has no root and no X/font packages. Browser libraries were
  extracted unprivileged with `apt-get download` + `dpkg-deb -x` into
  `/tmp/icarus-browser/root`; a local `fonts.conf` and DejaVu fonts provide
  rendering. Launch verified: title `ok`, heading `ICARUS`, version 159.
- Required environment:

```bash
LD_LIBRARY_PATH=/tmp/icarus-browser/root/usr/lib/x86_64-linux-gnu:/tmp/icarus-browser/root/lib/x86_64-linux-gnu
FONTCONFIG_FILE=/tmp/icarus-browser/fonts.conf
ICARUS_REQUIRE_WORKSPACE_BROWSER=1
TZ=UTC
PYTHONPATH=/tmp/icarus-rehearsal
```

The `/tmp` library prefix is disposable; the exact package extraction is
repeatable but not a repository artifact.

## Results

| File | Tests | Passed | Skipped | Failed |
|---|---:|---:|---:|---:|
| `test_connections_layout_browser.py` | 2 | 2 | 0 | 0 |
| `test_paper_pnl_browser.py` | 2 | 2 | 0 | 0 |
| `test_runtime_layout_browser.py` | 3 | 3 | 0 | 0 |
| `test_subsystem_connections_browser.py` | 12 | 12 | 0 | 0 |
| `test_workspace_dashboard_browser.py` | 88 | 87 | 0 | 1 |
| `test_workspace_performance_browser.py` | 1 | 0 | 1 | 0 |
| `test_workspace_power_browser.py` | 16 | 14 | 0 | 2 |
| **Total** | **124** | **120** | **1** | **3** |

Dashboard groups were split 29/29/30 to stay inside the command wrapper;
the smaller browser files were run together once and the power file was rerun
three times with the same two failures.

## Failures and baseline

1. **`test_workspace_dashboard_browser.py::test_common_backtest_job_and_csv_retain_accepted_source_revision`**
   — `#btTf` option never becomes enabled. Reproduces alone on clean
   `main` `368ca57f` (1 failed, 33.92s), so it is **pre-existing**, not caused by
   the merge. The dashboard tally is 87/88.

2. **`test_workspace_power_browser.py::test_owner_can_cancel_blocked_start_and_wait_for_stopped_readback`**
   — the monkeypatched `WorkspacePortfolio.start` is not entered before the
   assertion. It passes alone on the merged tree, fails in the full merged
   file, and failed once in a clean-`main` full-file run (then passed twice).
   This is an **order-dependent pre-existing/flaky test**, not a confirmed
   merge regression.

3. **`test_workspace_power_browser.py::test_starting_and_stopping_wait_for_real_http_readback`**
   — same assertion point, no server start entered. It passes alone on the
   merged tree and clean `main` passed the full power file twice, but the merged
   full power file failed three times. The source, test, and server files are
   byte-identical to `main`; the only merged-code differences are unrelated
   discovery/phone files. **Cause unresolved; do not call it merge-caused or
   green.** Treat the browser gate as blocked on this failure.

`test_workspace_performance_browser.py` has one skip; that is recorded as a
skip, not a pass.

## Non-browser companion

The separate `tests/` tree passes **107/107** on the same merged scratch tree
(20.10s). The earlier `tests_engine` non-browser receipt remains 4,437/27/0.
These are separate scopes and are not combined into a single “all tests” claim.

## What this changes

- The browser harness can run in this container without root; the old absolute
  “Chromium unavailable” blocker is now a partial-execution result.
- The browser gate is **not** passed: 3 failures, one of which has no root cause
  and appears only in the merged full-file order.
- Hosted exact-head CI, Windows, provider access and a real merge remain
  external owner gates. No live restart, provider call, merge or authority
  change was performed.
