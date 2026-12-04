# Whole-fabric realization contract

ICARUS registers research subsystems in `icarus_engine/brain.py`. Registration is a
claim about the research fabric, not evidence that a local implementation or test
exists. This contract records, per subsystem, which local paths intentionally
represent it, and enforces that every registered subsystem is either evidenced or
explicitly declared registry-only.

## Statuses

| Status | Meaning |
| --- | --- |
| `REFERENCED` | One or more named local modules in `EVIDENCE` represent the subsystem. A reference is not proof of a complete implementation. |
| `REGISTRY_ONLY` | No local module or test evidence. The declaration stays in the fabric with a written reason; no runtime implementation is claimed. |
| `UNEXPLAINED` | No evidence and no declared reason. This is drift and fails CI. |

Test evidence is tracked separately (`test_evidence`) so a referenced subsystem
without a test is visible instead of being folded into a stronger claim.

## Current inventory

From the reviewed manifest in `icarus_engine/subsystem_realization.py`:

- 53 registered subsystems
- 43 referenced by named local modules
  - 41 with test evidence
  - 2 without test evidence: `icarus` (the package identity) and `psi`
    (`psi_evidence.py` has no dedicated test file)
- 10 registry-only declarations: `aegis`, `argus`, `ascension`, `athena`,
  `daedalus`, `helios-prime`, `infrastructure`, `janus`, `prometheus`,
  `supermesh-x`
- 0 unexplained

Five declarations (`aegis`, `argus`, `ascension`, `daedalus`, `infrastructure`)
are qualification labels in `candidate_qualification.py`, not standalone modules.
The other five (`athena`, `helios-prime`, `janus`, `prometheus`, `supermesh-x`)
are agent declarations with no local realization. None are deleted or presented
as implemented.

## Enforcement

```bash
python -m icarus_engine.subsystem_realization --check
```

The check fails when:

- a registered subsystem has no evidence and no reason;
- a subsystem has both local evidence and a registry-only reason;
- the manifest names an id that is not registered;
- any evidence module or test path does not exist;
- a registry-only declaration has an empty reason.

There is no separate baseline file: the reviewed manifest is the single owner of
statuses, evidence paths, test evidence and reasons. CI runs the check before the
engine test suite (`.github/workflows/test.yml`, `engine` job). The brain snapshot
surfaces the contract per subsystem (`realization`, `realization_test_evidence`,
`realization_reason`) and in `architecture.realization_contract`; the brain UI shows
the realization status and evidence line for each subsystem.

## Adding or implementing a subsystem

1. Add the id to `SUBSYSTEMS` in `brain.py`.
2. Add an `EVIDENCE` entry naming the local module(s) and test(s), or add a
   `REGISTRY_ONLY_REASONS` entry explaining why no local realization exists.
3. Run the check. Evidence paths are validated, so a typo or a deleted module
   fails immediately.
4. Review the diff. A status may only move `REGISTRY_ONLY` → `REFERENCED` when a
   local module path exists; do not accept a change that hides an unexplained
   subsystem behind a vague reason.

## Limits

- The manifest is curated: it proves that the named paths exist and intentionally
  represent the subsystem, not that the implementation is complete or correct.
- Test evidence is file-level: a named test file exists. It is not coverage
  measurement.
- Contract-level agents point at `pantheon/contracts.py` or
  `pantheon/faculties.py`, where their contract/faculty is defined, not at
  incidental mentions elsewhere.
- Nothing here grants broker, execution or production-decision authority; the
  audit payload pins both authority flags to `false`.
