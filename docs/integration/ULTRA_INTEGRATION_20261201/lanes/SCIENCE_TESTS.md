# SCIENCE lane isolated test run — `0b42dcaf`

## Scope

- Lane: `freebuff/icarus-science-worker-audit-guidelines` at `0b42dcaf`.
- Ten lane test files, run from temporary `git archive` extracts under the
  project (`.lane-test-science`).
- No source, ref, branch, commit, service or other report was edited; scratch
  trees were removed.

## Command

```bash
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

## Result

- **Unmodified lane: 273 passed, 1 failed, 2 skipped (276 collected), exit 1,
  100.28s.**
- **After the exact-constant fix: 274 passed, 0 failed, 2 skipped, exit 0,
  93.71s.**

The two skips are optional browser-presentation tests in
`test_command_center_routes.py` (Node/Chromium unavailable). They are not passes.

## Failure and correction

```text
tests_engine/test_slots_2_4.py::test_constant_loss_differences_are_not_certainty
assert 0.0 == 1.0
```

`paired_test([-0.1] * 10)` returned `p=0.0` for a constant loss difference.
The mean leaves ~`1.4e-17` deviations, so `se > 0` and the normal CDF produces a
huge negative z; the intended `se == 0` fail-closed branch never runs.

The verified correction checks exact constancy before variance:

```python
dev = [x - mean for x in d]
if max(d) == min(d):
    return {"n": n, "mean": mean, "se": 0.0, "lag": lag, "z": None, "p": 1.0}
var = sum(v * v for v in dev) / n
```

This is deliberately exact, not a magnitude tolerance: it cannot mask a
materially varying difference at large values. The focused regression passed,
and the full selected set is now **274 passed, 2 skipped**.

## Remaining limits

- The lane has no canonical SCIENCE summary; its 262/304-test claims remain
  self-filed prose. SCI-C2, SCI-S4 and SCI-R2 remain open.
- The fix is verified in a scratch copy, not applied to the unmerged lane.
- No CI, Chromium, Windows matrix or live-trading path was exercised.

VERDICT: **PASS AFTER EXACT-CONSTANT FIX — 274/276 selected tests pass, 2
browser skips; apply the fix and publish the canonical SCIENCE summary before
porting. The lane is not complete.**
