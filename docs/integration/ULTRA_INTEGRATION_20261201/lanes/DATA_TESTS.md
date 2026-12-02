# DATA lane test execution — `47c1ab68`

## Scope

- Source: `freebuff/icarus-data-readiness-audit` at `47c1ab68`, extracted with
  `git archive` into a temporary `.lane-test-data` tree; no branch checkout,
  merge, source edit, service start or commit.
- Purpose: execute the lane's own discovery-registry, readiness, coordination
  and catalog tests in isolation, rather than relying on the lane's reported
  259-test receipt.
- The scratch tree was removed after the run.

## Command

From the project root:

```bash
rm -rf .lane-test-data
mkdir .lane-test-data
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

Captured with the real pytest exit status; no `|| true`, no swallowed status.
Environment: Python 3.11.9, pytest 9.2.0, pluggy 1.7.0, Windows.

## Result

**Exit status: 1. 217 passed, 1 failed, 0 skipped (218 collected) in 19.62s.**

The selected set is 218 tests, not the lane's full reported 259; the remaining
lane tests were not part of this execution and are not claimed here.

## Failure

`tests_engine/test_coordination_bus_records.py::test_index_lists_every_mirrored_record`

```text
AssertionError: assert {'coordinatio...-2.json', ...} == {'coordinatio...-2.json', ...}

Extra items in the left set:
'coordination/bus/events/2026/12/20261201T185900Z-claim-data-hardening-pass-3.json'
'coordination/bus/events/2026/12/20261201T184400Z-claim-data-hardening-pass-2.json'
'coordination/bus/events/2026/12/20261202T035500Z-complete-data-pass5-receipt-provenance.json'
'coordination/bus/events/2026/12/20261201T181820Z-claim-data-provider-readiness-taxonomy.json'
'coordination/bus/events/2026/12/20261201T182500Z-handoff-data-checkpoint-1.json'
...
tests_engine/test_coordination_bus_records.py:148: AssertionError
```

The index lists record paths that are not present in the enumerated
session/event/summary set, so `INDEX.json` and the archived mirror do not agree
as a set. Pytest truncated the full difference; the failure is an index/record
consistency failure, not an import or dependency failure. The isolated run had
no skip and no collection error.

## Evidence

- Full run: `217 passed, 1 failed in 19.62s`, exit 1.
- Focused rerun of the failing test: `1 failed in 0.77s`, exit 1, same assertion.
- Scratch tree removed; no source file in the repository was modified.
- The failure prevents this execution from supporting the lane's reported
  “259 passed” claim. It should be treated as a lane-level test failure to
  resolve in the DATA worktree before any port/merge decision.

## Verdict

**FAIL — 217 passed, 1 failed, exit 1; `INDEX.json` and the mirrored records do
not form the same set at `47c1ab68`.** Do not claim a green DATA lane from this
run; rerun the full lane set after correcting the index and record set.
