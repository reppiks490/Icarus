# SCIENCE lane isolated test run — `0b42dcaf`

## Scope

- Lane: `freebuff/icarus-science-worker-audit-guidelines` at `0b42dcaf`.
- Ten lane test files, run from a temporary `git archive` extracted under the
  project as `.lane-test-science`.
- No source, ref, branch, commit, service or other report was edited. The
  scratch tree was removed after the run.

## Command

```bash
rm -rf .lane-test-science
mkdir .lane-test-science
git archive 0b42dcaf | tar -x -C .lane-test-science
cd .lane-test-science
python -m pytest -o addopts="" -q -p no:cacheprovider \
  tests_engine/test_candidate_qualification.py \
  tests_engine/test_causal_events.py \
  tests_engine/test_command_center_routes.py \
  tests_engine/test_operator_qualification.py \
  tests_engine/test_qualification_receipts.py \
  tests_engine/test_qualification_tape.py \
  tests_engine/test_research.py \
  tests_engine/test_slots_2_4.py \
  tests_engine/test_temporal_integrity.py \
  tests_engine/test_xgb_slot1.py
```

Archive extraction exited 0. The pytest process exited **1**.

## Result

```text
276 tests collected
273 passed, 1 failed, 2 skipped in 100.28s (0:01:40)
```

This is **not a green lane**. The failure is in the lane’s own fail-closed test,
not an environment or dependency error.

## Failure

```text
tests_engine/test_slots_2_4.py::test_constant_loss_differences_are_not_certainty
assert 0.0 == 1.0
```

The test calls `paired_test([-0.1] * 10)` and expects `p == 1.0` for a constant
loss difference. The implementation returns `p == 0.0`.

Direct reproduction from the extracted lane:

```text
n=10
mean=-0.09999999999999999
max |deviation|=1.3877787807814457e-17
se=7.255486554779386e-18
z=-1.3782673187386346e+16
p=0.0
```

Root cause: `sum([-0.1] * 10) / 10` is not exactly `-0.1` in binary floating
point. Every deviation is a tiny non-zero value, so `se > 0` and the normal CDF
is evaluated at a huge negative `z`; the `se == 0` branch intended to return
`p=1.0` is never reached. The test correctly detects that a constant difference
is being reported as certainty instead of insufficient evidence.

Recommended correction, not applied here because this is an unmerged lane:
treat a numerically negligible deviation/standard error as zero, for example
using `math.isclose(se, 0.0, abs_tol=...)` or a tolerance on `max(abs(dev))`,
then add the existing test as the regression. The branch’s own test already
defines the expected behavior.

## Skips

Two tests were skipped, both optional browser presentation checks:

```text
SKIPPED [1] tests_engine/test_command_center_routes.py:318:
  optional Node/Chromium presentation environment unavailable
SKIPPED [1] tests_engine/test_command_center_routes.py:455:
  optional browser presentation environment unavailable
```

They are environment limitations, not passes and not evidence of gate success.

## Evidence

- Archive: `git archive 0b42dcaf | tar -x -C .lane-test-science`, exit 0.
- Full run: 276 collected, 273 passed, 1 failed, 2 skipped, exit 1.
- Focused skip report: `test_command_center_routes.py` — 30 passed, 2 skipped
  (the two browser skips above); this focused run exited 0.
- Scratch `.lane-test-science` removed; only this report was written.

VERDICT: **FAILED — 273 passed, 1 failed, 2 skipped; the lane’s own zero-variance test exposes a real `paired_test` floating-point fail-open. The SCIENCE lane is not test-green and must not be ported as verified until the tolerance fix and rerun.**
