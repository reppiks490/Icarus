# Whole-fabric realization contract

ICARUS registers research subsystems in `icarus_engine/brain.py`. Registration is a
claim about the research fabric, not evidence that a local implementation or test
exists. This contract makes the difference explicit, deterministic and enforced.

## Statuses

| Status | Meaning |
| --- | --- |
| `REFERENCED` | At least one local `icarus_engine` module references the subsystem, or an explicit override names its canonical module(s). |
| `REGISTRY_ONLY` | No local module or test evidence. The declaration stays in the fabric with a written reason; no runtime implementation is claimed. |
| `UNEXPLAINED` | No local evidence and no declared reason. This is drift and fails CI. |

Test evidence is tracked separately (`test_evidence`) so a referenced subsystem
without a test is visible instead of being folded into a stronger claim.

## Current inventory

Pinned in `icarus_engine/subsystem_realization_baseline.json`:

- 53 registered subsystems
- 48 referenced by local modules with test evidence
- 1 referenced without test evidence (`ascension`: it is a qualification role in
  `candidate_qualification.py`, not a standalone module)
- 5 registry-only declarations: `athena`, `helios-prime`, `janus`, `prometheus`,
  `supermesh-x`
- 0 unexplained

Registry-only declarations are not deleted and are not presented as implemented.
They remain part of the research fabric until federated evidence or a local module
lands.

## Enforcement

```bash
python -m icarus_engine.subsystem_realization --check
```

The check recomputes the audit from the live tree and fails when:

- a registered subsystem has no evidence and no reason;
- a status differs from the pinned baseline;
- test evidence changes;
- a subsystem is added or removed without updating the baseline;
- a registry-only declaration loses its reason.

CI runs this before the engine test suite (`.github/workflows/test.yml`, `engine`
job). The brain snapshot also surfaces the contract per subsystem
(`realization`, `realization_test_evidence`, `realization_reason`) and in
`architecture.realization_contract`.

## Adding or implementing a subsystem

1. Add the id to `SUBSYSTEMS` in `brain.py`.
2. Implement it locally, or add a reason to `REGISTRY_ONLY_REASONS` in
   `icarus_engine/subsystem_realization.py`.
3. Regenerate the baseline:

   ```bash
   python - <<'PY'
   import json
   from pathlib import Path
   from icarus_engine import subsystem_realization as r

   audit = r.audit_realization(".")
   Path("icarus_engine/subsystem_realization_baseline.json").write_text(
       json.dumps(r.build_baseline(audit), indent=2, ensure_ascii=False) + "\n",
       encoding="utf-8",
   )
   PY
   ```

4. Review the diff. A status may only move `REGISTRY_ONLY` → `REFERENCED` when
   local evidence exists; the review must not accept a baseline change that hides
   an `UNEXPLAINED` subsystem.

## Limits

- The reference scan is a token match over local Python files. It proves presence,
  not completeness, correctness or runtime behavior.
- Test evidence is file-level: a test file references the subsystem token. It is
  not coverage measurement.
- `apex-omega` and `capability-orchestrator` use explicit overrides because their
  ids do not appear verbatim in their modules.
- Nothing here grants broker, execution or production-decision authority; the
  audit payload pins both authority flags to `false`.
