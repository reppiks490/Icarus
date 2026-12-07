# Full-suite receipt — 2026-12-07

**Status:** full suite run end-to-end to completion. Exit 1 with **8 failed, all environment-only on this
host**; no product regression observed. `execution_authorized=false` throughout. No merge, no push to main,
no provider call, no credential read, no live arming, no engine restart.

This receipt is the authoritative current-head receipt. The previous receipt at `4719c849` was taken on a
**parallel branch that is not an ancestor of this head** and is not evidence for this tree (see
"Relationship to the previous receipt").

## Receipt line

```text
TZ=UTC .venv/bin/python -m pytest tests_engine tests -q -o addopts="" -p no:cacheprovider \
  -rEf -rs --durations=25 --continue-on-collection-errors

8 failed, 5332 passed, 178 skipped, 190 subtests passed in 824.65s (0:13:44)   exit 1
```

- **Head:** `efc30f7ee4972295f4323ad326b0e5d5351167f6` (`fix(gateway): throttle /v1/session by peer, sweep limiter rows (#567)`)
- **Head identity:** equal to `origin/main` at run start (fetched through the workspace's authenticated path;
  `FETCH_HEAD` = `efc30f7e`). No commits were added before the run.
- **Run branch:** `freebuff/fullsuite-receipt-20261207`, created at `efc30f7e`. Only receipt records are added
  to it; no source or test file changed. The branch tip is this documentation-only receipt commit; the
  tested tree remains exactly `efc30f7e`.
- **Collected:** 5518 tests in 14.88s, no collection errors.
- **Conservation check:** 5332 passed + 178 skipped + 8 failed = 5518 collected. 190 subtests passed are
  additional and are not part of the 5518.
- **Warnings:** none emitted by this run (the prior receipt's `WinError 5` warning is Windows-only and cannot
  occur here).

## Durable log

| Item | Value |
| --- | --- |
| Log path (workspace) | `.receipt/fullsuite-20261207.log` |
| Log path (committed copy) | `docs/agent-handoffs/2026-12-07-fullsuite.log.txt` |
| Size / lines | 42,116 bytes / 502 lines |
| SHA-256 | `a4e3c31ffb2431f86e64b6f841ac72f1119950c1f4e92cb623399555114cc8ae` |
| Exit status file | `.receipt/fullsuite-20261207.exit` (`1`) |
| Metadata | `.receipt/fullsuite-20261207.meta` |

Verify the committed copy with:

```bash
sha256sum docs/agent-handoffs/2026-12-07-fullsuite.log.txt
# a4e3c31ffb2431f86e64b6f841ac72f1119950c1f4e92cb623399555114cc8ae
```

## Environment

| | This run | Previous receipt (2026-12-04/05) |
| --- | --- | --- |
| OS | Linux 7.0.0-38-generic x86_64 (sandbox) | Windows |
| Python | 3.12.3 (`.venv`) | 3.11.9 |
| pytest | 9.2.0 | 9.2.0 |
| Node | v24.22.1 | v26.13.0 |
| Chromium | **unavailable** (`libglib-2.0.so.0` and other system libraries missing; no root, no apt) | available |
| Extras | `dev,ml,bridge,databento` + `cryptography>=44,<47` + `pytest-subtests` + `playwright` | same intent |

Because Chromium cannot launch here, **126 browser tests self-skip**. This receipt therefore does **not**
cover browser behavior; the previous receipt (with Chromium) did.

## Relationship to the previous receipt at `4719c849`

The previous full-run receipt names `4719c849` on `freebuff/icarus-integration-cross-agent-handoff`.

- `4719c849` (`fix: unify the Yahoo request path behind one guard`, 2026-12-05) is **not an ancestor** of the
  current head. Merge base: `368ca57fb364e3ec1796136c24c78aaf9b0457a3`.
- HEAD has **533 commits** not in `4719c849`; `4719c849` has **64 commits** not in HEAD.
- `git diff --stat 4719c849..HEAD`: **587 files changed, 71,996 insertions, 16,998 deletions**.
- The Yahoo pacing-determinism commits (`d06c87ab`, `bdfb92ea`, `6654855c`, `4719c849`) and the
  chart-deadline determinism change exist **only on that branch**. At this head,
  `tests_engine/test_yahoo_request_pacing.py` contains **1 test** (the branch version has 4), and
  `test_main_automatic_status_survives_a_chart_deadline_and_chart_recovers` is the **pre-fix** version
  (no `pause_periodic=True`, no issuance-to-message latency assertion).
- Consequence: this run measures the **pre-fix** versions of both named tests. It can neither confirm nor
  refute the parallel branch's fixes.

## Per-failure reconciliation

All eight failures were reproduced **deterministically** in focused re-runs on the same head (see the
`focused-*.log` paths below). None is a product assertion failure.

| # | Test id | Phase | Duration (focused call) | Exact exception | Judgement |
| --- | --- | --- | --- | --- | --- |
| 1 | `tests_engine/test_connections_layout_browser.py::test_connections_long_alias_and_controls_fit_narrow_viewport[320]` | call | 0.55s | `playwright._impl._errors.TargetClosedError: BrowserType.launch: Target page, context or browser has been closed` — browser log: `chrome-headless-shell: error while loading shared libraries: libglib-2.0.so.0: cannot open shared object file` | environment-only (browser cannot start; this test has no skip guard) |
| 2 | `tests_engine/test_connections_layout_browser.py::test_connections_long_alias_and_controls_fit_narrow_viewport[390]` | call | 0.36s | same as #1 | environment-only |
| 3 | `tests_engine/test_umbra_agent_lab.py::test_wave_refuses_unapproved_and_low_ram` | call | 0.01s | `PermissionError: [Errno 13] Permission denied: '/sys/fs/cgroup/freebuff/82038e1f09f5c8ebaeb693b7'` at `pathlib.py:842` from `icarus_engine/umbra_lab/agent_lab.py:125` (`group.is_dir()`) via `available_ram()` at `agent_lab.py:171` | environment-only (sandbox cgroup is `drwx------ root:root`) |
| 4 | `tests_engine/test_umbra_agent_lab.py::test_wave_real_parallel_processes` | call | 0.01s | same as #3 | environment-only |
| 5 | `tests_engine/test_umbra_agent_lab.py::test_memory_measurement_without_optional_psutil` | call | 0.01s | same as #3 | environment-only |
| 6 | `tests_engine/test_umbra_campaign.py::test_campaign_moves_through_checkpoints_and_resumes` | call | 0.04s | same as #3 | environment-only |
| 7 | `tests_engine/test_umbra_campaign.py::test_campaign_fails_closed_on_stale_head_or_changed_spec` | call | 0.01s | same as #3 | environment-only |
| 8 | `tests_engine/test_umbra_campaign.py::test_campaign_no_progress_returns_without_spin` | call | 0.02s | same as #3 | environment-only |

Focused re-run logs: `.receipt/focused-browser.log` (`2 failed in 4.03s`), `.receipt/focused-umbra.log`
(`6 failed, 5 passed in 0.72s`).

Notes for the owner:

- The two `run_wave` tests inject a `memory=` callable, but `run_wave` still calls `available_ram()` for
  telemetry at `agent_lab.py:171`, so an unreadable cgroup breaks them anyway. This is **environment-only
  here**, but it is a portability gap in new code (the umbra lab files are new relative to `4719c849`:
  302 added lines). A host whose cgroup is readable, or a fallback to `/proc/meminfo`, would clear all six.
- `test_connections_layout_browser.py` lacks the `pytest.skip` guard that
  `test_workspace_dashboard_browser.py` has, so a Chromium launch failure there is a hard failure rather
  than a skip. That is a test-hygiene difference, not a product failure.

## Named-test evidence (passed vs inferred vs not observed)

**Yahoo pacing test — PASSED (observed).**

- Test at this head: `tests_engine/test_yahoo_request_pacing.py::test_shared_client_paces_concurrent_request_starts`
  (the only test in the file; the branch's three extra tests are absent here).
- Full-run evidence: 5518 collected, and the test is absent from both the failed set and the `-rs` skip
  list; with the counts summing exactly to the collected total, its outcome is `passed`.
- Direct proof: focused re-run `.receipt/focused-yahoo.log` with `-rA` prints
  `PASSED tests_engine/test_yahoo_request_pacing.py::test_shared_client_paces_concurrent_request_starts`
  and `1 passed in 0.44s`.
- Caveat: this is the pre-fix single test, not the branch's determinism-fixed suite.

**Dashboard chart-deadline test — NOT OBSERVED (skipped).**

- `tests_engine/test_workspace_dashboard_browser.py::test_main_automatic_status_survives_a_chart_deadline_and_chart_recovers`
  appears only as part of `SKIPPED [116] tests_engine/test_workspace_dashboard_browser.py:59: optional
  Chromium unavailable: BrowserType.launch: Target page, context or browser has been closed`.
- A focused re-run (`.receipt/focused-chart.log`) reproduces the skip: `1 skipped in 1.74s` with the same
  reason.
- Therefore its pass/fail status in this environment is **unknown**, not inferred. Do not cite this receipt
  for it.

## Skip reconciliation (178 vs 170)

Previous receipt: 170 skipped, on Windows with Chromium. This run: **178 skipped (+8)**, on Linux without
Chromium. The counts are not directly comparable: the tested tree differs by 533 commits, and the
environments differ in both directions.

| Reason | Count |
| --- | --- |
| Optional Chromium/browser unavailable | 126 |
| Real Icarus-engine checkout not configured | 14 |
| Native NautilusTrader 1.221.0 not installed | 16 |
| `torch` or other optional deep dependency not installed | 11 |
| Real Python 3.10 opt-in env var not set | 4 |
| Requires real Windows console API | 3 |
| HFTBacktest not installed | 2 |
| Opt-in packaging/Windows-CI only | 2 |
| **Total** | **178** |

The +8 net delta is the arithmetic of +126 browser skips minus 118 fewer non-browser skips. The previous
receipt recorded only the count 170, no skip names or reasons, so the non-browser delta cannot be attributed
per test. It is not evidence of new skip guards.

## What this run proves, infers, and does not cover

- **Proved:** at `efc30f7e`, the full 5,518-test suite runs to completion with no collection errors and no
  product regression; the 8 failures are exactly the browser-launch and cgroup-permission failures above,
  all reproduced deterministically; the single Yahoo pacing test passes.
- **Inferred (not observed):** nothing about the named tests' fixed versions on the parallel branch.
- **Not observed:** all 126 browser-dependent tests, including the dashboard chart-deadline test; the six
  umbra memory/campaign behaviors on a host with readable cgroup; macOS/Windows-specific paths; the Python
  3.10 restart rehearsal; Nautilus/HFTBacktest native parity; real engine-checkout evidence tests.

## Reproduction

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev,ml,bridge,databento]" "cryptography>=44,<47" \
  pytest-subtests playwright
TZ=UTC .venv/bin/python -m pytest tests_engine tests -q -o addopts="" -p no:cacheprovider \
  -rEf -rs --durations=25 --continue-on-collection-errors
```

## Boundaries

`execution_authorized=false`; paper/shadow only. No merge, no push to main, no credential read, no provider
call, no live broker arming, no gate bypass, no engine restart. Work is on
`freebuff/fullsuite-receipt-20261207` and unmerged.
