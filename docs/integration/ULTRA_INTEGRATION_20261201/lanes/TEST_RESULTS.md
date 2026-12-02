# Selected lane test execution — 2026-12-02

Method: each lane tip was extracted with `git archive <tip> | tar -x -C .lane-test-*`
inside the project, tested from that scratch tree, and removed. No branch, ref,
source file, service or commit was changed. These are **selected lane files**,
not the full lane suites.

| Lane | Tip | Files run | Initial result | Corrected result |
|---|---|---:|---|---|
| DATA | `47c1ab68` | 8 | 217 passed, 1 failed, 0 skipped | **218 passed** after portable paths |
| RELIABILITY | `6cd1a777` | 11 | **95 passed**, 0 failed, 0 skipped | same, but one rerun hit a 94/1 flake |
| SCIENCE | `0b42dcaf` | 10 | 273 passed, 1 failed, 2 skipped | **274 passed, 0 failed, 2 skipped** after exact-constant fix |

## DATA — Windows path separator, not an index defect

- Initial failure: `tests_engine/test_coordination_bus_records.py::test_index_lists_every_mirrored_record`.
- `INDEX.json` and the tree both have 12 events; there are no missing or extra
  records. The test compared `str(Path.relative_to(...))` (backslashes on
  Windows) with POSIX index strings.
- Replacing the three occurrences with `.as_posix()` produced **218 passed** in
  the same eight-file group. The lane data is consistent; the test is not
  portable. The correction is recorded in `REMEDIATION.md` and is not applied to
  the unmerged lane.
- Full 259-test lane set not run.

## RELIABILITY — 95 selected tests pass, guard still broken

- Two full runs passed 95/95. A third rerun produced **94 passed, 1 failed** at
  `tests_engine/test_engine_server_bounds.py::test_engine_server_refuses_requests_over_the_cap_and_keeps_serving`
  with `ConnectionAbortedError`; the isolated test then passed 3/3. Report this
  as one pass plus a flake, not a deterministic 95/95 guarantee. The selected
  files cover bridge ingress, Schwab poll, ZIP bounds, engine/relay ingress,
  plant recovery, auth fail-closed, push egress and workflow hardening.
- Direct probe of `_is_loopback` in the extracted tree:
  `127.0.0.1` true, `localhost` true, `0.0.0.0` false, `[::1]` true, but
  **`127.evil.example` true and `127.0.0.999` true**. The prefix guard is broken;
  the 95 passing tests do not cover that case. `a5d64e26` later fixes the body
  cap, but still uses the broken prefix.
- No CI, browser/Chromium, live tunnel, TradingView replay, provider collection
  or Windows matrix was exercised.

## SCIENCE — zero-variance fail-open, fixed and rerun

- Initial failure: `tests_engine/test_slots_2_4.py::test_constant_loss_differences_are_not_certainty`.
  `paired_test([-0.1] * 10)` returned `p=0.0`, not `1.0`, because residual
  floating-point deviations kept `se > 0`.
- An exact-constant branch (`if max(d) == min(d): ... p=1.0`) was verified in a
  scratch copy; the focused regression passed and the full selected set became
  **274 passed, 2 skipped**. Using exact equality avoids masking material
  differences at large values.
- The two skips are optional browser-presentation tests; they are not passes.
- No canonical SCIENCE summary exists; SCI-C2, SCI-S4 and SCI-R2 remain open.

## Remaining blockers

1. RELIABILITY: apply the `ipaddress` loopback predicate and regression tests;
   run the full 25-file suite and CI.
2. DATA: apply `.as_posix()` to the test and rerun the full 259-test lane set.
3. SCIENCE: apply the exact-constant fix and publish a canonical summary; keep
   C2/S4/R2 open.
4. Full lane suites, CI, browser and Windows were not exercised for any lane.

Detailed proposed code changes are in `REMEDIATION.md`. They are **not applied**
to the unmerged lanes; applying them is an owner/lane action. The integration
branch’s own suite is 70 passed, including the new lane-aggregate guard.
