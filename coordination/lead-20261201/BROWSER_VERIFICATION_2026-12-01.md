# Browser verification — 2026-12-01

Status: **PARTIAL, NOT GREEN.** The seven browser files were executed against
the scratch merged tree with a real Chromium. This closes the “browser harness
not available” blocker for execution, but it does **not** close the browser
gate: 120 of 124 tests passed, 1 skipped, and 3 failed. All three failures are
pre-existing or order/timing and reproduced on `main` in at least one sequence;
none is a confirmed merge regression. The gate is still not green.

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

The `/tmp` library prefix is disposable. It can be recreated without root:

```bash
mkdir -p /tmp/icarus-apt/lists/partial /tmp/icarus-apt/cache/archives/partial
apt-get -o Debug::NoLocking=1 \
  -o Dir::State::lists=/tmp/icarus-apt/lists \
  -o Dir::Cache=/tmp/icarus-apt/cache \
  -o APT::Get::List-Cleanup=0 update
mkdir -p /tmp/icarus-browser/debs /tmp/icarus-browser/root
cd /tmp/icarus-browser/debs
for p in fontconfig fontconfig-config fonts-dejavu-core libasound2t64 \
  libatk-bridge2.0-0t64 libatk1.0-0t64 libatspi2.0-0t64 libbrotli1 \
  libdbus-1-3 libdrm2 libfontconfig1 libfreetype6 libgbm1 \
  libglib2.0-0t64 libnspr4 libnss3 libpng16-16t64 libx11-6 libxau6 \
  libxcb1 libxcomposite1 libxdamage1 libxdmcp6 libxext6 libxfixes3 \
  libxi6 libxkbcommon0 libxrandr2 libxrender1; do
  apt-get -o Debug::NoLocking=1 \
    -o Dir::State::lists=/tmp/icarus-apt/lists \
    -o Dir::Cache=/tmp/icarus-apt/cache download "$p"
done
for d in *.deb; do dpkg-deb -x "$d" ../root; done
```

`/tmp/icarus-browser/fonts.conf` is exactly:

```xml
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "fonts.dtd">
<fontconfig>
  <dir>/tmp/icarus-browser/root/usr/share/fonts</dir>
  <cachedir>/tmp/icarus-browser/fontcache</cachedir>
  <config></config>
</fontconfig>
```

Then:

```bash
python -m playwright install chromium
```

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
   the merge. Live `main` is now `f4a239dc`, a receipt-only child of `368ca57f`;
   that advance does not change the code baseline. The dashboard tally is 87/88.

2. **`test_workspace_power_browser.py::test_owner_can_cancel_blocked_start_and_wait_for_stopped_readback`**
   — the monkeypatched `WorkspacePortfolio.start` is not entered before the
   assertion. It passes alone on the merged tree, fails in the full merged
   file, and failed once in a clean-`main` full-file run (then passed twice).
   This is an **order-dependent pre-existing/flaky test**, not a confirmed
   merge regression.

3. **`test_workspace_power_browser.py::test_starting_and_stopping_wait_for_real_http_readback`**
   — same assertion point, no server start entered. It passes alone; the merged
   full power file failed three times while clean `main` passed it twice. A
   cross-file sequence (connections-layout tests immediately before this test)
   then **passed 3/3 on the merged tree but failed on clean `main`** (1 failed,
   2 passed). The source, test, and server files are byte-identical to `main`;
   the only merged-code differences are unrelated discovery/phone files. The
   failure is **order/timing and reproduces on both trees**, not a confirmed
   merge regression. It still leaves the browser gate not green.

`test_workspace_performance_browser.py` has one skip; that is recorded as a
skip, not a pass.

## Non-browser companion

The separate `tests/` tree passes **107/107** on the same merged scratch tree
(20.10s). The earlier `tests_engine` non-browser receipt remains 4,437/27/0.
These are separate scopes and are not combined into a single “all tests” claim.

## What this changes

- The browser harness can run in this container without root; the old absolute
  “Chromium unavailable” blocker is now a partial-execution result.
- The browser gate is **not** passed: 3 failures, all pre-existing or
  order/timing; the start failure reproduced on clean `main` in the cross-file
  sequence while the merged cross-file sequence passed.
- Live `main` advanced to `f4a239dc` (parent `368ca57f`); the only added file is
  a catalog receipt, so the code baseline for these tests is unchanged.
- Hosted exact-head CI, Windows, provider access and a real merge remain
  external owner gates. No live restart, provider call, merge or authority
  change was performed.
