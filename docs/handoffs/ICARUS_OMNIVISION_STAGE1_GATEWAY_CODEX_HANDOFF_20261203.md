# ICARUS OMNIVISION Stage 1 gateway — Codex handoff

Status: **IMPLEMENTED, AUDITED AND VERIFIED GREEN — LOCAL ONLY**
Audience: Codex lead and any next ICARUS worker.
Date: 2026-12-03
Canonical bus: `reppiks490/icarus-owner-actions` — **not writable from this
workspace**. All coordination records here are `LOCAL_MIRROR_ONLY`; relay them.

## Start here

Read in this order:

1. `AGENTS.md` — federation rules, provider ownership, execution boundary and
   coordination requirements.
2. `docs/audits/OMNIVISION_STAGE1_GATEWAY_20261203.md` — implementation record,
   implementation audits plus handoff audits, fixes, verification and residual risks.
3. `docs/superpowers/plans/2026-09-24-omnivision-v2-stage1-control-plane.md` —
   original Stage 1 plan. The gateway follows its admission ordering; the
   implementation composes the already-existing capability registry, provenance
   DAG and trial ledger instead of duplicating them.
4. This handoff — exact state, API, reproduction, continuation checklist and
   transport instructions.
5. `coordination/bus/HANDOFF.md` and the latest event under
   `coordination/bus/events/` — relay digest and machine-readable state.

## One-paragraph result

Added the missing governed evidence path for OMNIVISION Stage 1. A local,
provider-free `EvidenceGateway` now admits factual world-state evidence only
when a current source capability, semantic admission firewall, exact
capability/raw provenance edge, point-in-time admission, and immutable control
record all agree. `ControlPlaneStore` provides durable append-only storage for
capabilities, provenance, trials, admissions and invalidations, while reusing the
tested capability registry, provenance DAG and trial ledger. The work passed
three implementation audits, three handoff audits and three continuation audits;
all confirmed defects found
in those passes were fixed with regression tests. No live broker arming,
provider call, credential use, production decision, merge or push was added.

## Exact state

| Item | Value |
| --- | --- |
| Worktree | `C:/Users/tripl/.freebuff/worktrees/8253b774/1491c9d42fc1618e038950cf687d2b15dc96843cb2ac1f40` |
| Branch | `freebuff/icarus-data-readiness-audit` (never `main`) |
| Base tip before this slice | `9ad65b94` — `Publish the evidence-complete Codex export` |
| Commit made for this slice | **none** — changes are uncommitted |
| Transport patch | `docs/handoffs/icarus-omnivision-stage1-gateway-20261203.patch` (12 files, single diff from `9ad65b94`; does not include itself) |
| Remote | none configured; not pushed |
| Canonical bus | not writable; local mirror requires relay |
| Execution | `execution_authorized=False`; live arming disabled |
| Reserved files | untouched |
| Full suite | **exit 0 on the current continuation tree**; earlier unrelated failures are historical; see evidence |

Uncommitted files:

```text
M  icarus_engine/omnivision/__init__.py
M  coordination/bus/INDEX.json
M  coordination/bus/HANDOFF.md
M  tests_engine/test_omnivision_stage1_integration.py
?? icarus_engine/omnivision/control_store.py
?? icarus_engine/omnivision/gateway.py
?? tests_engine/test_omnivision_control_store.py
?? tests_engine/test_omnivision_gateway.py
?? docs/audits/OMNIVISION_STAGE1_GATEWAY_20261203.md
?? docs/audits/evidence/OMNIVISION_STAGE1_GATEWAY_20261203_verification.txt
?? docs/handoffs/ICARUS_OMNIVISION_STAGE1_GATEWAY_CODEX_HANDOFF_20261203.md
?? docs/handoffs/icarus-omnivision-stage1-gateway-20261203.patch
?? coordination/bus/events/2026/12/20261203T032000Z-update-omnivision-gateway.json
```

If Codex is working in the same worktree, use it directly. If not, apply the
transport patch from a clean checkout of `9ad65b94` with
`git apply --index docs/handoffs/icarus-omnivision-stage1-gateway-20261203.patch`
(after copying the patch into that checkout). The patch preserves content, not
commit objects, and deliberately does not include itself. Do not claim the
branch exists on a remote; no commit or push has been made.

## Architecture

```text
SourceCapabilityRegistry ─┐
TrialLedger ──────────────┼──> ControlPlaneStore
ProvenanceDAG ────────────┘         │
                                    │ immutable SQLite journal
AdvisoryLedger ───────────┐         │
                          └──> EvidenceGateway
                                    │
                                    ├─ factual admission only
                                    ├─ capability version exact match
                                    ├─ semantic admission firewall
                                    ├─ raw event in AdvisoryLedger
                                    ├─ capability/raw provenance
                                    ├─ produced_by edge binding
                                    └─ governed_observations()
                                            │
                                            └─ only complete admissions
```

### Admission order

`EvidenceGateway.admit_world_event()` is intentionally sequential:

1. type validation and whole-second time validation;
2. current capability lookup at `now`;
3. exact capability-version match;
4. review, entitlement and rate-limit gates;
5. `evaluate_admission` for `factual_world_state`;
6. `AdvisoryLedger.ingest_event`;
7. capability provenance node;
8. raw-evidence provenance node;
9. `produced_by` edge;
10. immutable admission record last.

The admission record is the commit marker. Raw ledger evidence without a
complete admission is never visible through the governed path.

### Projection order

`governed_observations(asset, as_of)`:

1. read ledger events as of the ISO cutoff;
2. keep only `world_state` events;
3. require an admission visible as of the same cutoff;
4. drop non-factual admissions before looking up capabilities;
5. require the exact historical capability version and its validity window;
6. require the raw node, its kind, and `as_of <= cutoff`;
7. require the matching `produced_by` edge, run ID, evidence hash and
   `created_at <= cutoff`;
8. exclude invalidated nodes and descendants;
9. call existing `observation_from_event`;
10. sort deterministically.

## Public API

```python
from icarus_engine.omnivision import (
    ControlPlaneStore, ControlPlaneError,
    EvidenceGateway, EvidenceGatewayError,
    SourceCapability, WorldEvent,
)
```

Minimal construction:

```python
ledger = AdvisoryLedger(
    "research.sqlite3",
    {"cftc": ["publicreporting.cftc.gov"]},
)
control = ControlPlaneStore("control.sqlite3")
gateway = EvidenceGateway(ledger, control)

control.put_capability(capability)
admission = gateway.admit_world_event(
    capability,
    world_event,
    purpose="factual_world_state",
    now=decision_at,
    run_id="ingest-run-1",
)
observations = gateway.governed_observations("NQ", as_of_iso)
```

Important behavior:

- `purpose` must be exactly `factual_world_state`; the gateway does not accept
  opinion/media/aggregator purposes.
- `now` and `as_of` must be whole non-negative epoch seconds. Sub-second values
  are rejected rather than rounded forward.
- admission returns `execution_authorized=False` and
  `production_decision_authorized=False`.
- `ControlPlaneStore.provenance_binding()` returns the actual edge, not just a
  node; an ambiguous match returns `None`.
- `ControlPlaneStore.put_trial()` writes the trial ledger and the
  hypothesis/trial/dataset-snapshot provenance graph.
  `repair_trial_lineage(trial_id)` idempotently completes that graph after a
  simulated or real partial write.
- `put_node()` and `put_edge()` validate inside a SQLite `BEGIN IMMEDIATE`
  transaction; concurrent writers cannot both pass a stale endpoint/cycle check.

## What each audit changed

The full audit record is `docs/audits/OMNIVISION_STAGE1_GATEWAY_20261203.md`.
Codex should know these were not cosmetic:

- **Purpose leak:** non-factual admissions were projected as ordinary
  observations. Gateway now accepts only factual world state and filters
  purpose before capability lookup.
- **Commit-marker gap:** admission did not require capability provenance or the
  `produced_by` edge. It now requires both, plus edge run/evidence/time binding.
- **Future provenance:** future nodes/edges could appear in earlier projections.
  Nodes and edges are now checked against admission and projection cutoffs.
- **Invalidation gap:** invalidating a node did not affect descendants appended
  later. `invalidated()` now checks the node and all ancestors.
- **Sub-second leak:** `ceil` could round an admission or cutoff forward. Gateway
  now rejects non-whole-second times.
- **Entitlement breadth:** `not_required` is accepted only for public access.
- **Ambiguity:** multiple matching `produced_by` edges fail closed.
- **Stale DAG:** a second store instance now refreshes through a SQLite
  generation counter, and every committed graph write reloads the journal so an
  interleaved external write cannot be missed.
- **Trial lineage:** hypothesis and dataset-snapshot nodes with `tests` and
  `depends_on` edges are written with each trial; `repair_trial_lineage()`
  completes a graph after a partial write.
- **Default now:** omitting `now` passed a fractional timestamp into the
  whole-second validator and always failed. It now uses a whole-second default.
- **Concurrent graph race:** endpoint/cycle checks were outside the write
  transaction. They now run inside `BEGIN IMMEDIATE`; a concurrent-cycle
  regression proves the journal stays loadable.
- **Missing end-to-end path:** added a Stage 1 integration test covering
  gateway admission, restart, trial lineage and future-only invalidation.
- **Admission race:** `put_admission()` now validates and inserts inside
  `BEGIN IMMEDIATE`; concurrent duplicates return the same admission id and
  lock/constraint failures map to `ControlPlaneError`.

## Verification commands

Focused (final code state, 51 tests):

```bash
cd C:/Users/tripl/.freebuff/worktrees/8253b774/1491c9d42fc1618e038950cf687d2b15dc96843cb2ac1f40
PYTHONTZPATH="$(pwd)/.venv/Lib/site-packages/tzdata/zoneinfo" \
  .venv/Scripts/python.exe -m pytest \
  tests_engine/test_omnivision_control_store.py \
  tests_engine/test_omnivision_gateway.py -q
```

Adjacent suites:

```bash
PYTHONTZPATH="$(pwd)/.venv/Lib/site-packages/tzdata/zoneinfo" \
  .venv/Scripts/python.exe -m pytest \
  tests_engine/test_omnivision_*.py tests_engine/test_advisory.py -q
```

Full repository (optional browser file excluded):

```bash
PYTHONTZPATH="$(pwd)/.venv/Lib/site-packages/tzdata/zoneinfo" \
  .venv/Scripts/python.exe -m pytest tests_engine tests/test_provider_corpus_intake.py \
  -q --ignore=tests_engine/test_workspace_dashboard_browser.py
```

Static checks:

```bash
.venv/Scripts/python.exe -m compileall -q icarus_engine/omnivision
git diff --check
```

The current continuation tree completed the full suite with **exit 0**. Two
earlier attempts exited 1, each only on unrelated tests that pass in isolation:
a Yahoo request-pacing timing test in attempt 1, and two native-validation
worker tests in attempt 2. Those attempts predate the transaction hardening and
integration test and are superseded. See
`docs/audits/evidence/OMNIVISION_STAGE1_GATEWAY_20261203_verification.txt`.

## Codex continuation checklist

1. Verify the worktree, branch and `git status`; do not work on `main`.
2. Read the audit record and this handoff.
3. Run the focused 51-test command.
4. Run the adjacent OMNIVISION/advisory suites.
5. Preserve the recorded exit 0 from the current tree; re-run the full suite in
   a quiet environment if the tree changes. Do not substitute an earlier
   attempt or the pre-refresh run for a changed tree.
6. Review the residual risk list before adding live/provider behavior.
7. If continuing, prioritize, in order:
   - trusted append timestamps for capabilities and trials;
   - a journal/facade split to reduce `control_store.py` concentration;
   - candidate/validation/integration-decision lineage;
   - a retry/merge policy for concurrent graph writers;
   - integration of the governed projection into a higher-level research flow.
8. Do not add live arming, provider adapters, credential copying or execution
   authority. Keep `STANDBY_PREFERRED_OWNER` and bounded failover unchanged.
9. If publishing, commit on the isolated branch, create a portable export, and
   relay the local coordination records to the canonical bus. Publishing,
   pushing and canonical-bus writes require the owner/lead authorization.

## Residual risks

- Append times are deterministic historical labels (`valid_from`,
  `decision_at`), not wall-clock write proofs.
- No distributed transaction spans the advisory ledger, trial ledger and control
  journal; a crash can leave invisible raw evidence. Retrying the same event is
  idempotent.
- Concurrent graph writers are serialized by SQLite but can still fail closed on
  a stale endpoint check; no retry/merge protocol exists.
- Trial lineage is partial: hypothesis, trial and dataset snapshots only.
- `health_state="degraded"` remains unusable under the existing stricter
  admissibility firewall.
- `control_store.py` is large and would benefit from a journal/facade split.
- The optional 88-item Chromium-only suite was not run and is not counted as
  passing.
- No commit, push, deployment, provider call or credential use was performed.

## Coordination

Session: `freebuff-20261201-data-worker-1`
Channel: `LOCAL_MIRROR_ONLY`
Canonical bus: `reppiks490/icarus-owner-actions` (unwritable here)

The local mirror contains the session, summary, `INDEX.json`, `HANDOFF.md` and
the new `UPDATE` event
`coordination/bus/events/2026/12/20261203T032000Z-update-omnivision-gateway.json`
for this slice. The event records the exact focused pass and the two failed
full-suite attempts; the lead must relay the digest and event and must not
present the local mirror as already published to the canonical bus.
