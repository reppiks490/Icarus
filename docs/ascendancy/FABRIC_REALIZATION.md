# Whole-fabric realization contract

ICARUS registers research subsystems in `icarus_engine/brain.py`. Registration is a
claim about the research fabric, not evidence that a local implementation or test
exists. This contract records, per subsystem, which local paths implement it, and
enforces that every registered subsystem is either evidenced or explicitly
declared registry-only.

## Statuses

| Status | Meaning |
| --- | --- |
| `REFERENCED` | One or more named local modules in `EVIDENCE` implement the subsystem. A reference is not proof of completeness. |
| `REGISTRY_ONLY` | No local module or test evidence. The declaration stays in the fabric with a written reason; no runtime implementation is claimed. |
| `UNEXPLAINED` | No evidence and no declared reason. This is drift and fails CI. |

Test evidence is tracked separately (`test_evidence`) so a referenced subsystem
without a test is visible instead of being folded into a stronger claim.

## Current inventory

From the reviewed manifest in `icarus_engine/subsystem_realization.py`:

- 53 registered subsystems
- 47 referenced by implementing local modules
  - 46 with test evidence
  - 1 without test evidence: `psi` (`psi_evidence.py` has no dedicated test file)
- 6 registry-only declarations: `aegis`, `ascension`, `helios-prime`,
  `infrastructure`, `janus`, `prometheus`
- 0 unexplained

Three registry-only ids (`aegis`, `ascension`, `infrastructure`) are qualification
roles in `candidate_qualification.py`, not standalone modules. The other three are
agent declarations with no local realization. None are deleted and none are
presented as implemented.

Evidence points at implementing modules, not name registries:

- `athena` → `world_state.py`
- `argus` → `microstructure.py`
- `daedalus` → `qualification_receipts.py` and `qualification/`
- pantheon faculties → `pantheon/faculties.py`
- `oracle` → `pantheon/bridge.py`
- `data` → `corpus.py` and `market_sources.py`
- `ml` → `trainers/`
- `supermesh-x` → `discovery_registry/` and `external_capability_context.py`

## Enforcement

```bash
python -m icarus_engine.subsystem_realization --check
```

The check fails when:

- a registered subsystem has no evidence and no reason;
- a subsystem has both local evidence and a registry-only reason;
- the manifest names an id that is not registered;
- any evidence module or test path does not exist;
- a registry-only declaration has an empty reason;
- the manifest itself is malformed (reported as drift, not a traceback).

There is no separate baseline file: the reviewed manifest is the single owner of
statuses, evidence paths, test evidence and reasons. Brain rows, the brain UI and
the summary counts are all derived from the same audit. CI runs the check before
the engine test suite (`.github/workflows/test.yml`, `engine` job).

## Adding or implementing a subsystem

1. Add the id to `SUBSYSTEMS` in `brain.py`.
2. Add an `EVIDENCE` entry naming the implementing module(s) and test(s), or add a
   `REGISTRY_ONLY_REASONS` entry explaining why no local realization exists.
3. Run the check. Evidence paths are validated, so a typo or a deleted module
   fails immediately.
4. Review the diff. A status may only move `REGISTRY_ONLY` → `REFERENCED` when an
   implementing local module exists; do not accept a change that hides an
   unexplained subsystem behind a vague reason.

## Limits

- The manifest is curated: it proves that the named paths exist and are intended
  to implement the subsystem, not that the implementation is complete or correct.
- Test evidence is file-level: a named test file exists. It is not coverage
  measurement.
- Shared implementation modules are allowed: several pantheon faculties share
  `pantheon/faculties.py`, and several ASCENDANCY subsystems share tests.
- Nothing here grants broker, execution or production-decision authority; the
  audit payload pins both authority flags to `false`.
