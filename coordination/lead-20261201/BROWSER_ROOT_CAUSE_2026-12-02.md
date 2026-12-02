# Browser gate root cause — Windows host, 2026-12-02

Status: **all three previously open browser failures root-caused; a test-only
patch makes the affected files green on Windows.** The production code is not
implicated. The patch is staged for the owner, not applied to the repository
(the lead claims `coordination/lead-20261201/**` only).

## Why this run exists

The 2026-12-01 browser receipt recorded 120 passed / 1 skipped / 3 failed of
124 on a Linux scratch merge tree, and classified all three failures as
pre-existing or order-dependent without a mechanism. The packet also listed
"Windows not run" as a standing limitation. This host supplied both a Windows
environment and a working Chromium, so both gaps could be attacked directly.

## Environment and tree (stated precisely)

| Item | Value |
|---|---|
| Host | Windows (`win32`), Git Bash, `core.autocrlf=true` |
| Python | 3.11.9 |
| pytest | 9.2.0 (installed for this run) |
| playwright | 1.65.3 |
| Chromium | 159.0.8154.6, `chromium-headless-shell` revision 1255 |
| Data deps | `tzdata` 2026.6, `openpyxl` 3.1.5 (declared project deps, absent on host) |
| Flags | `ICARUS_REQUIRE_WORKSPACE_BROWSER=1`, `TZ=UTC` |
| Tree | landing snapshot `HEAD` = `31d01091`, plus the campaign's 86 pre-existing worktree entries |
| Not available | `368ca57f`, `f4a239dc`, `236f09f2`, `7add9c8e` are absent from this snapshot's object database |

The last row matters: this host is `refs/freebuff/landing/<id>/head`, not the
Linux clone. It can reproduce the failures but **cannot** re-run the merge
candidate or verify live `main`. Nothing here supersedes the Linux receipt;
it adds an independent platform and a mechanism.

## Failure 1 — dashboard backtest retains accepted source revision

`tests_engine/test_workspace_dashboard_browser.py::test_common_backtest_job_and_csv_retain_accepted_source_revision`

### Mechanism

The step at line 288 selects timeframe `1`:

```python
page.locator('#btTf').select_option('1')
```

`#btTf` is rendered from `chart_capabilities.available_from_cache`; any
timeframe outside that list is emitted as `<option ... disabled>`. The status
document is a **published snapshot** (`publish_read_views` stores an immutable
`_summary()`/`_chart()` pair, served with `view_stale`), not a live read.

The fixture helper `_job_tape()` mutates the runner's tape *after* the last
publication and never republishes:

```python
runner.subbars = [(Bar(...), 1) for k in range(30)]
```

So the engine can rebuild 1-minute charts while the published status still says
it cannot. Direct probe on the fixture:

```
PROBE chart_minutes=20 chart_tf='20' subbars=[1]
PROBE status_caps_available=['20']
PROBE status_caps_sources=[]
PROBE direct_caps_available=['1','2','3','5','10','15','20','30','45','60','120','180','240','D','W']
PROBE one_in_status=False
```

The dashboard therefore disables `1`, and Playwright's `select_option` does not
fail fast on a disabled option — it retries for 30 s and raises
`Locator.select_option: Timeout 30000ms exceeded`. That single behaviour
explains the recorded 33.92 s failure duration.

**This is a fixture defect, not a product defect.** Production republishes on
its ingest and rewarm paths and marks intentionally stale views explicitly;
`_seed()` already calls `publish_read_views()`. `_job_tape()` is the helper that
bypasses the contract.

### Proof

| Run | Result |
|---|---|
| unpatched, alone | **1 failed in 43.59 s** — `Locator.select_option: Timeout 30000ms exceeded` |
| patched, alone | **1 passed in 30.88 s** |

Fix (one line, after the tape is installed):

```python
    with runner.lock:
        runner.publish_read_views()
```

## Failures 2 and 3 — power start/cancel readback

`test_workspace_power_browser.py::test_starting_and_stopping_wait_for_real_http_readback`
`test_workspace_power_browser.py::test_owner_can_cancel_blocked_start_and_wait_for_stopped_readback`

### Mechanism

Both tests wait for the UI to display `STARTING`, then assert *immediately*
that the monkeypatched `WorkspacePortfolio.start` has already been entered:

```python
page.wait_for_function("... textContent === 'STARTING'")
assert start_entered.is_set() and switch.is_disabled()
assert entered.is_set() and switch.is_disabled() and not switch.is_checked()
```

`STARTING` is published when the runtime mutation is accepted; the
provider-facing `start()` runs on the server's worker thread. The assertion
races that thread's scheduling. Under load it loses, which is why the failure
tracked "order" on Linux. It is not a merge regression: the same two tests fail
on this Windows tree, which contains none of the merged lanes' code.

Two corrections to the 2026-12-01 record:

- The cancel test does **not** reliably pass alone. On Windows it failed alone
  (1 failed, 1 passed in 30.85 s), at `assert (False)` for `entered.is_set()`.
- The failures are deterministic enough to be treated as a test race, not
  random flake.

### Proof

| Run | Result |
|---|---|
| full file, unpatched | **2 failed, 14 passed in 84.69 s** (same two assertions) |
| two tests alone, unpatched | **1 failed, 1 passed in 30.85 s** |
| full file, patched | **16 passed in 152.67 s** |

Fix: bound the wait instead of asserting instantaneity. The requirement that
the call happen is preserved; only the deadline becomes explicit.

```python
assert start_entered.wait(5) and switch.is_disabled()
assert stop_entered.wait(5) and switch.is_disabled()
assert entered.wait(5) and switch.is_disabled() and not switch.is_checked()
```

## Patch

`BROWSER_GATE_FIX.patch` — 2 files, 4 hunks, test-only, no production code.

- applies to the committed `HEAD` versions of both files (`git apply --check`)
  as well as to this worktree;
- reverse-applies cleanly against the patched files;
- SHA-256 `d7aeda86d22286ece5ea5027c58f4cc464c371bae9a3393a1d933fbd8cf7c400`
  (LF-normalised, see the note below).

The worktree was restored byte-for-byte after every run; the two test files
carry no uncommitted change from this work.

## Integrity notes for future verifiers

- **Hash checks must use the object, not the worktree.** `G3_TEST_WIDENING.patch`
  hashes to `d3531458…` on disk here but the stored blob is exactly the
  recorded `755663fb…`; `core.autocrlf=true` rewrote CRLF on checkout. Verify
  with `git cat-file blob HEAD:<path> | sha256sum`, or normalise CRLF to LF
  first. The 2026-12-01 patch hash is **correct**.
- The packet's receipt arithmetic re-verified on this host: group sums
  reproduce 4,464 / 4,437 / 27 / 0 exactly, and the browser file rows sum to
  124 / 120 / 1 / 3.

## What this does not show

- Not the merge candidate, not Linux, not hosted CI. The patch must be applied
  and re-run on the owner's merge head.
- No production behaviour was changed or claimed to be changed.
- No merge, push, restart or execution-authority change.
