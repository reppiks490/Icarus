# OMNIVISION Stage 1 governed evidence gateway — audit record

Status: **IMPLEMENTED, AUDITED AND VERIFIED GREEN — local branch, uncommitted**
Date: 2026-12-03
Base tip: `9ad65b94` (`Publish the evidence-complete Codex export`)
Branch: `freebuff/icarus-data-readiness-audit`
Canonical bus: `reppiks490/icarus-owner-actions` — **not writable here**

## Why this slice exists

The Stage 1 design calls for a governed evidence path that binds a source
capability, raw evidence, provenance and admission into one control plane. The
repository already had `SourceCapabilityRegistry`, `ProvenanceDAG`, `TrialLedger`,
`evaluate_admission`, `WorldEvent` and the read-only `ledger_observations`
bridge. It did **not** have a durable admission journal or an `EvidenceGateway`.

This slice implements that missing path without adding a provider adapter, a
broker action, or any execution authority.

## Implemented surface

### `icarus_engine/omnivision/control_store.py`

`ControlPlaneStore` is an append-only SQLite control journal over the existing
tested components:

- capability versions: delegated to `SourceCapabilityRegistry`;
- trial history: delegated to `TrialLedger`;
- provenance nodes and edges: validated by `ProvenanceDAG`, journaled with
  digest checks and immutable triggers;
- governed admissions: unique by ledger `event_id`, immutable;
- invalidation: append-only closure rows;
- generation counter: lets a second store instance refresh its in-memory DAG
  without restarting.

Public methods:

```python
put_capability(capability) -> capability_id
capability_as_of(source_id, as_of) -> SourceCapability | None
capability_versions(source_id) -> tuple[SourceCapability, ...]
capability_by_id(source_id, capability_version_id) -> SourceCapability | None

put_node(node) -> node_id
put_edge(edge) -> edge_id
put_trial(trial) -> trial_id
repair_trial_lineage(trial_id) -> TrialRecord
trial(trial_id) -> TrialRecord | None
trials_for_family(family_id) -> tuple[TrialRecord, ...]
trial_family_count(family_id) -> int

provenance_binding(capability_version_id, raw_node_id, *, run_id=None,
                   event_id=None) -> ProvenanceEdge | None
put_admission(*, event_id, capability_version_id, raw_node_id, run_id,
              admitted_at, purpose) -> admission_id
admission_for_event(event_id, *, as_of) -> dict | None
invalidate(node_id, *, reason, run_id, as_of) -> affected_node_ids
invalidated(node_id, *, as_of) -> bool
```

### `icarus_engine/omnivision/gateway.py`

`EvidenceGateway(ledger, control)` is local and provider-free.

`admit_world_event()` order is fixed:

```text
validate types and whole-second time
resolve the current capability at now
require exact capability version match and review/entitlement/rate gates
evaluate the semantic admission firewall for factual_world_state
ingest raw evidence into AdvisoryLedger
create SourceCapability and RawEvidence provenance nodes
create produced_by edge
write immutable admission record last
return execution_authorized=False, production_decision_authorized=False
```

`governed_observations(asset, as_of)` is fail-closed:

- only `factual_world_state` admissions are projected;
- the admission must exist by the cutoff;
- the exact capability version must have been valid at admission time;
- the raw node must exist, be `raw_evidence`, and not be newer than the cutoff;
- the `produced_by` edge must match run, event evidence hash and cutoff;
- an invalidation on the node or any ancestor excludes it;
- observations retain the ledger `event_id` and use the same deterministic sort
  as the existing bridge.

### Trial lineage

`put_trial()` writes the trial ledger record and adds:

```text
Hypothesis --tests--> Trial <--depends_on-- DatasetSnapshot
```

The trial node carries family, status and dataset-snapshot count. This is the
first executable trial lineage in the control store; candidate/validation nodes
remain future work.

### Concurrent graph writes

`put_node()` and `put_edge()` open a SQLite `BEGIN IMMEDIATE` transaction,
reload the complete graph inside that transaction, validate endpoints/cycles
against it, insert, bump the generation and only then publish the new local
graph. Two writers therefore cannot both pass a stale check and persist a
cyclic edge. A blocked writer waits up to the connection timeout and then fails
closed; there is still no cross-process retry protocol.

### Package surface

`icarus_engine/omnivision/__init__.py` now exports:

```python
ControlPlaneError, ControlPlaneStore, EvidenceGateway, EvidenceGatewayError
```

## Safety invariants

| Invariant | Enforcement |
| --- | --- |
| No execution authority | Admission result always has `execution_authorized=False` and `production_decision_authorized=False`; no broker/provider code is called. |
| No provider call | Gateway only touches `AdvisoryLedger` and the local control store. |
| Current capability only | Gateway resolves `capability_as_of` at the decision time and compares the exact `capability_id`. |
| Purpose firewall | Only `factual_world_state` is accepted; opinion/media/aggregator purposes fail before ledger ingest. |
| Semantic source firewall | `evaluate_admission` rejects non-factual roles, domain/entity mismatch, forbidden research use and negative controls. |
| Complete provenance | Admission requires the exact capability node and `produced_by` edge to the raw event. Edge creation time cannot follow admission. |
| Point-in-time projection | Nodes, edges, admissions and invalidations are all checked against the cutoff. |
| No retroactive health rewrite | Later capability versions do not remove past admitted observations. |
| Explicit invalidation | Invalidation is append-only and follows ancestors, including descendants appended later. |
| Immutable records | SQLite triggers reject UPDATE/DELETE for capabilities, nodes, edges, admissions and invalidations. |
| No sub-second rounding leak | Gateway rejects non-whole-second `now` and `as_of` instead of rounding forward. |
| No silent ambiguity | More than one matching `produced_by` edge fails admission. |

## Audit passes

Three implementation audit passes, three handoff audits and three continuation
audits were run.
Each finding below was reproduced or reviewed, fixed, and covered by a
regression test where executable behavior was involved.

### Pass 1

- Confirmed purpose leak: non-factual admissions could be projected as
  observations. Fixed by restricting the gateway to factual world state and
  filtering purpose before capability resolution.
- Admission did not require a capability node or `produced_by` edge. Fixed.
- Provenance could postdate admission; projection did not check node creation
  time. Fixed with node/edge cutoff checks.
- Invalidation was materialized once and missed later descendants. Fixed with
  ancestor-aware invalidation.
- Trial history was absent from the control facade. Fixed by composing
  `TrialLedger`.
- Removed unused snapshot/provenance/`require_provenance` scaffolding.

### Pass 2

- Confirmed future `produced_by` edge and mismatched run/evidence could be
  admitted. Fixed by binding the edge itself.
- Purpose check happened after capability resolution. Moved earlier.
- Simplified one-purpose mapping.
- Added future-edge, run-mismatch, evidence-mismatch and non-factual-admission
  regressions.

### Pass 3

- Confirmed a sub-second `ceil` leak: admission or projection could round
  forward. Fixed by requiring whole non-negative epoch seconds.
- Tightened `not_required` entitlement to public access only.
- Removed first-match ambiguity for multiple provenance edges.
- Added hypothesis and dataset-snapshot lineage to trial recording.
- Confirmed append-time backdating as a residual model limitation; see below.

### Handoff audit (pass 4)

- Confirmed a two-store generation race: store B could refresh, store A could
  insert, and B could then write while retaining a DAG missing A's node.
  Fixed by reloading the journal after every committed graph write; added an
  interleaving regression test.
- Corrected the earlier draft's full-suite language to mark the post-refresh run
  provisional rather than recorded.
- Added the missing local coordination event, INDEX entries and handoff digest.

### Handoff audit 2 (pass 5)

- Required a transportable export and exact-tree full-suite evidence before the
  package can be called Codex-ready.
- Added `repair_trial_lineage()` so a trial-ledger record whose graph write
  failed can be reconciled idempotently; added a partial-write regression.
- Aligned the audit-pass count between the audit record and the handoff.

### Handoff audit 3 (pass 6)

- Confirmed the no-`now` path always failed because it passed a fractional
  wall-clock value into the whole-second validator. Fixed with a whole-second
  default and a live-event regression.
- Caught a stale transport patch and inconsistent coordination counts. The final
  patch is regenerated from the final docs; that package used 47 focused tests.

### Post-handoff continuation

- Moved provenance endpoint/cycle validation inside a `BEGIN IMMEDIATE`
  transaction, eliminating the check-then-insert race that could previously
  poison the journal. Added stale-local-DAG and concurrent-cycle regressions.
- Added a real Stage 1 end-to-end gateway test covering admission, restart,
  trial-lineage persistence and future-only invalidation projection.
- Focused suite is now 51 tests and the Stage 1 integration file is 4 tests.

### Continuation audit 1 (pass 7)

- Found the transport patch and coordination counts stale after the hardening.
- Found the new integration test checked the trial record but not its provenance
  lineage; added node and ancestor assertions after restart.
- Found SQLite lock failures escaped as raw `OperationalError`; graph writes now
  translate them to `ControlPlaneError`, with a regression.

### Continuation audit 2 (pass 8)

- Found `put_admission()` still validated outside the write transaction. It now
  loads the graph and validates inside `BEGIN IMMEDIATE`.
- Added a two-store concurrent duplicate-admission regression and mapped
  `IntegrityError`/`OperationalError` to `ControlPlaneError`.

### Continuation audit 3 (pass 9)

- Confirmed the remaining completion blocker was the missing full-suite result
  for this exact tree. It was closed by attempt 3, which exited 0.
- Recorded the continuation audit history and made the older unrelated full-suite
  checkpoint explicitly historical in the coordination handoff.

## Verification

Focused suite:

```bash
PYTHONTZPATH="$(pwd)/.venv/Lib/site-packages/tzdata/zoneinfo" \
  .venv/Scripts/python.exe -m pytest \
  tests_engine/test_omnivision_control_store.py \
  tests_engine/test_omnivision_gateway.py -q
```

Result: **51 passed, exit 0** after the transaction hardening and default-now changes.

Stage 1 integration suite:

```bash
PYTHONTZPATH="$(pwd)/.venv/Lib/site-packages/tzdata/zoneinfo" \
  .venv/Scripts/python.exe -m pytest \
  tests_engine/test_omnivision_stage1_integration.py -q
```

Result: **4 passed, exit 0**, including a full gateway path that restarts,
preserves the governed observation and trial lineage, and invalidates only the
future projection.

Full repository command (optional Chromium file excluded):

```bash
PYTHONTZPATH="$(pwd)/.venv/Lib/site-packages/tzdata/zoneinfo" \
  .venv/Scripts/python.exe -m pytest tests_engine tests/test_provider_corpus_intake.py \
  -q --ignore=tests_engine/test_workspace_dashboard_browser.py
```

The exact current tree completed the full suite with **exit 0**. Earlier attempts
on the pre-hardening tree failed only on unrelated timing/worker tests that pass
in isolation; those failures are historical and superseded:

- attempt 1: only `test_yahoo_request_pacing.py::test_shared_client_paces_concurrent_request_starts`
  failed (observed 16 ms against a 30 ms floor); the file passes alone;
- attempt 2: only two `test_native_validation.py` worker tests failed, leaving
  `next_stage` at `CONTRACT_VALIDATION`; the whole file passes alone (17 passed);
- attempt 3 (current tree): **exit 0**.

Evidence is in
`docs/audits/evidence/OMNIVISION_STAGE1_GATEWAY_20261203_verification.txt`.

Additional checks:

- `python -m compileall -q icarus_engine/omnivision` — passed;
- `git diff --check` — passed;
- no reserved path modified (`pyproject.toml`, `.github/workflows/test.yml`,
  `LICENSE.md`, `README.md`);
- no provider call, credential use, live arming, merge, push or canonical-bus
  write occurred.

## Residual risks and honest limits

1. **Deterministic append times.** `put_capability()` records at
   `capability.valid_from`; `put_trial()` records at `trial.decision_at`. The
   control plane is a deterministic replay model, not proof that a record was
   written to disk at that wall-clock second. A future version should persist a
   trusted append clock and gate historical reads on it.
2. **Cross-process writes.** The generation counter refreshes a second store's
   DAG, but there is no distributed transaction across `AdvisoryLedger`,
   `TrialLedger` and the control journal. A crash can leave raw evidence without
   an admission; that evidence is invisible to the governed path and retrying
   the same event is idempotent.
3. **Concurrent graph writes.** `BEGIN IMMEDIATE` now serializes the check and
   insert, so a peer cannot poison the journal between them. A writer that
   cannot acquire the write lock within the timeout fails closed as a
   `ControlPlaneError`; there is no retry/merge protocol.
4. **Trial lineage is partial.** Hypothesis, trial and dataset-snapshot nodes
   exist. Candidate, validation, integration-decision and gateway-event chains
   are not yet connected.
5. **Store size.** `control_store.py` owns persistence, verification, the
   public facade and invalidation. A future refactor should split a
   `ControlJournal` from the validated facade; this pass deliberately avoided a
   broad rewrite.
6. **Existing admissibility semantics.** `health_state="degraded"` remains
   unusable because the existing `evaluate_admission` firewall is stricter than
   the Stage 1 prose. This slice did not weaken that firewall.
7. **Optional browser suite.** The 88-item Chromium-only file was not run and is
   not counted as passing.
8. **No publication.** The branch has no remote and the canonical bus is not
   writable. The handoff and local bus mirror require relay by the lead.
