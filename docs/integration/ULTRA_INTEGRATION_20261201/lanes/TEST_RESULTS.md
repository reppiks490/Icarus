# Selected lane test execution — 2026-12-02

Method: each lane tip was extracted with `git archive <tip> | tar -x -C .lane-test-*`
inside the project, tested from that scratch tree, and the scratch tree was removed.
No branch, ref, source file, service or commit was changed. These are **selected
lane files**, not the full lane suites.

| Lane | Tip | Files run | Collected | Passed | Failed | Skipped | Exit |
|---|---|---|---:|---:|---:|---:|---:|
| DATA | `47c1ab68` | 8 | 218 | 217 | 1 | 0 | **1** |
| RELIABILITY | `6cd1a777` | 11 | 95 | 95 | 0 | 0 | **0** |
| SCIENCE | `0b42dcaf` | 10 | 276 | 273 | 1 | 2 | **1** |

## DATA — `217 passed, 1 failed`

- Failure: `tests_engine/test_coordination_bus_records.py::test_index_lists_every_mirrored_record`.
- `coordination/bus/INDEX.json` lists event paths that are not present in the
  archived mirror record set. The assertion reports extra listed paths
  (`...claim-data-hardening-pass-2/3`, `...complete-data-pass5-receipt-provenance`
  and others); the index and records do not form the same set.
- This is an index/record consistency failure, not an import or dependency
  failure. The lane’s reported 259-test run is not reproduced by this 218-test
  selected run. See `DATA_TESTS.md`.

## RELIABILITY — `95 passed`

- Exit 0 across 11 files: bridge ingress, Schwab poll, ZIP bounds, engine/relay
  ingress, plant recovery, auth fail-closed, push egress and workflow hardening.
- Direct probe of `_is_loopback` in the extracted tree:
  `127.0.0.1` true, `localhost` true, `0.0.0.0` false, `[::1]` true, but
  **`127.evil.example` true and `127.0.0.999` true**. The prefix guard is broken;
  the 95 passing tests do not cover that case. See `RELIABILITY_TESTS.md`.
- This selected suite does not cover CI, browser/Chromium, a live tunnel,
  TradingView replay, provider collection or Windows.

## SCIENCE — `273 passed, 1 failed, 2 skipped`

- Failure: `tests_engine/test_slots_2_4.py::test_constant_loss_differences_are_not_certainty`.
  `paired_test([-0.1] * 10)` returns `p=0.0`, not `1.0`.
- Root cause: the mean of ten `-0.1` values leaves ~`1.4e-17` deviations, so
  `se > 0`, the normal CDF produces a huge negative z and p=0. The `se == 0`
  fail-closed branch is never reached. This is a real fail-open in the lane,
  not an environment error.
- Two browser-presentation tests skipped for missing Node/Chromium; skips are
  not passes.
- See `SCIENCE_TESTS.md`.

## Required remediation

1. DATA: regenerate `coordination/bus/INDEX.json` from the actual session,
   summary and event set, then rerun the selected 218-test group and the full
   lane set. Do not port while the index disagrees with its records.
2. RELIABILITY: replace the prefix predicate with a real loopback-IP check
   (`ipaddress.ip_address(...).is_loopback`, allowing `localhost` and bracketed
   `[::1]`), and add `127.evil.example` / `127.0.0.999` regression cases.
   Tighten the post-read body cap and ZIP exception/ratio bounds before calling
   the ingress/archive surface hardened.
3. SCIENCE: treat a numerically negligible deviation/standard error as zero
   (or use `math.isclose` with an explicit tolerance), keep the existing test
   as the regression, and rerun the full lane set. The lane is not test-green.

Detailed proposed code changes are in `REMEDIATION.md`. They are **not applied**
to the unmerged lane branches; applying them is an owner/lane action.

## Limits

- Selected files only: DATA 8 of 8 changed test files; RELIABILITY 11 of 25;
  SCIENCE 10 of 10. The RELIABILITY selected set is not the full 25-file suite.
- No CI, browser, Windows matrix, live tunnel, real provider collection or
  broker was exercised.
- The integration-audit suite itself is 69 passed on the integration branch.
