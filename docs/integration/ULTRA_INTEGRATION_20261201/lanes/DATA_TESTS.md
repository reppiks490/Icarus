# DATA lane test execution — `47c1ab68`

## Scope

- Source: `freebuff/icarus-data-readiness-audit` at `47c1ab68`, extracted with
  `git archive` into a temporary `.lane-test-data` tree; no branch checkout,
  merge, source edit, service start or commit.
- Purpose: execute the lane's discovery-registry, readiness, coordination and
  catalog tests in isolation.
- The scratch tree was removed after each run.

## Command

```bash
git archive 47c1ab68 | tar -x -C .lane-test-data
cd .lane-test-data
python -m pytest -o addopts="" -q -p no:cacheprovider \
  tests_engine/test_discovery_registry_contracts.py \
  tests_engine/test_discovery_registry_federation.py \
  tests_engine/test_discovery_registry_licensing.py \
  tests_engine/test_discovery_registry_policy.py \
  tests_engine/test_discovery_registry_store.py \
  tests_engine/test_provider_readiness.py \
  tests_engine/test_coordination_bus_records.py \
  tests/test_catalog_registry_ingest.py
```

Environment: Python 3.11.9, pytest 9.2.0, pluggy 1.7.0, Windows.

## Result

- **Unmodified test file: 217 passed, 1 failed, 0 skipped (218 collected) in 19.62s; exit 1.**
- **After portable path normalization: 218 passed in 18.32s; exit 0.**

The selected set is 218 tests, not the lane's full reported 259; the remaining
lane tests were not part of this execution and are not claimed here.

## Failure and correction

The failure is
`tests_engine/test_coordination_bus_records.py::test_index_lists_every_mirrored_record`.
It is **not** an index/record mismatch: the committed `INDEX.json` and the
archive both contain 12 event records, and the session/summary records are
present. The test uses:

```python
str(path.relative_to(BUS.parents[1]))
```

On Windows that yields backslashes, while `INDEX.json` uses POSIX paths, so the
set comparison fails only because of the separator. Replacing the three
occurrences with:

```python
path.relative_to(BUS.parents[1]).as_posix()
```

and rerunning the same eight files produced **218 passed**. The lane’s test is
not portable; the lane data is consistent.

## Evidence

- Unmodified run: 217 passed, 1 failed, exit 1.
- Focused rerun after `.as_posix()`: 6 passed in the coordination-bus file.
- Full selected group after `.as_posix()`: **218 passed in 18.32s**, exit 0.
- Scratch trees removed; no source file in the repository was modified.
- The correction is recorded in `REMEDIATION.md` and is not applied to the
  unmerged lane.

VERDICT: **PASS AFTER TEST NORMALIZATION — 218/218; the initial failure was a
Windows path-separator defect in the lane’s test, not an INDEX/record mismatch.
Apply `.as_posix()` and rerun the full 259-test lane set before porting.**
