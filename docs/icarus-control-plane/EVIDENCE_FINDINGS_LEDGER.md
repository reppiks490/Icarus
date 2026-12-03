# ICARUS Evidence & Findings Ledger — Consolidated Delta

## VERIFIED

### F-001 — public plant CLI contract repaired and verified locally
`icarus_plant/cli.py` attaches a subcommand-local `--root` option (with `argparse.SUPPRESS`) to each plant subcommand while retaining the global form.
Verified 2026-12-03 on `freebuff/icarus-reliability-audit-and-claim`:
- `tests_engine/test_plant.py::test_plant_cli_setup_accepts_root_after_subcommand` — PASS
- `tests_engine/test_plant.py::test_plant_cli_setup_writes_next_txt` (global-root form) — PASS
Status: **VERIFIED_LOCAL**.
Boundary: PR #18 remains the older CI workaround head; this repair is in the local worktree and still needs the reserved Windows/CI lane for external verification.

### F-002 — control-plane receipt verification implemented
PR #18 adds deterministic JSON canonicalization, SHA-256 receipt digests, same-cycle policy/snapshot checks, maturity ceilings, origin de-duplication and structural promotion gates.
Status: **IMPLEMENTED_STACKED_PENDING_FINAL_HEAD**.
Boundary: final-head CI evidence is still outstanding; structural coherence does not prove a trading claim or grant execution authority.

### F-003 — market-data vintage preservation implemented
PR #19 records point-in-time observations/revisions before canonical history merge and fails closed on provenance failure.
Verified run: `36065964176`.
Status: **VERIFIED_STACKED**; a later local continuation is **VERIFIED_LOCAL** at code revision `7ef8a423a9dfdf28db14b41627d96484db3460e5` (branch `freebuff/icarus-reliability-audit-and-claim`, not PR #19).
Residual: external signature/venue attestation and automatic strategy/backtest consumption remain open. The cryptographic chain/head verification and explicit as-of reconstruction are now implemented and locally verified; see `docs/handoffs/ICARUS_VINTAGE_CHAIN_CODEX_HANDOFF_20261203.md`.

### F-004 — OMNIVISION Stage 0 temporal controls verified
Runs:
- `36071102061` success
- `36071102460` success
at revision `511814e1d4f4a2527abaa3b6e3472a66df666281`.
Coverage includes non-reused walk-forward boundaries, decision-time/availability-time safety, boundary tests and Python 3.10-3.13 verification.
Status: **VERIFIED GO FOR STAGE-0 SCOPE**.

### F-005 — OMNIVISION Stage 1 partially implemented; plan reconciled, store/gateway deferred
The local worktree now contains executable Stage 1 primitives:
- `SourceCapability` / `SourceCapabilityRegistry`
- `ProvenanceDAG`
- `TrialLedger` / `TrialRecord`
- `AdmissionRequest` / `evaluate_admission`
- `tests_engine/test_omnivision_stage1_integration.py`

Verified 2026-12-03:
- full OMNIVISION suite: **148 passed** (rerun 2026-12-03)
- Stage 1 focused slice (capabilities/provenance/trials/admissibility/contracts/integration): **101 passed** (rerun 2026-12-03)
- Stage 1 integration file alone: **3 passed** (re-collected 2026-12-03; the earlier “6 passed” record did not match the file’s three tests)

Plan/code reconciliation (2026-12-03): the Stage 1 plan was renormalized to the implemented contract. The reconciled plan is `docs/superpowers/plans/2026-09-24-omnivision-v2-stage1-trust-substrate.md`; it names `capability_id`/`valid_from` and the in-module registry/DAG/ledger/admission. The older `2026-09-24-omnivision-v2-stage1-control-plane.md` plan (`identity.py`, `control_store.py`, `gateway.py`, `test_omnivision_gateway.py`, `version_id`/`available_at`) is superseded and was not executed.
Status: **PARTIAL / PLAN_RECONCILED**; the governed store/gateway is **explicitly deferred**, not implemented.
Boundary: no provider adapter and no execution authority. Stage 1 still needs its audit/checkpoint before it can be called complete.

### F-006 — AION replay gap history integrity gap
Current pinned head: `12a7cb8ef99e84ce50b766db0aea1592b3906f80`.
Replay-relevant `source_gap_history` is not covered by the main integrity verification chain.
Status: **OPEN DEFECT**.

### F-007 — DAEDALUS protected-evidence lineage gap
Current pinned head: `74ad94149b02ddd3f69d535ee5fdc00c1fdbe096`.
Protected exposure identity is tied to full snapshot SHA without proven stable logical-source ancestry across descendants.
Status: **OPEN DEFECT**.

### F-008 — canonical ARGUS/ATHENA/NEXUS/ORACLE repos not found
Installed-repository searches found AION and DAEDALUS only for these named sibling systems.
Status: **FAIL-CLOSED / CANONICAL IDENTITY REQUIRED**.

### F-009 — provider capability is runtime/versioned state
Observed during provider admission work:
- some connectors reachable and useful,
- some authenticated but plan/entitlement constrained,
- some quota exhausted,
- some blocked by network/source policy,
- some syntactically usable but semantically irrelevant.
Status: **ARCHITECTURAL REQUIREMENT**.

### F-010 — evidence independence must follow upstream lineage
Two vendors sourcing the same upstream record are not independent corroboration.
Status: **LOCKED IN OMNIVISION v2 DESIGN**.

## REPORTED / NOT YET CANONICALLY RECONCILED

### R-001 — AEGIS isolated hardening work
Conversation history reported deterministic replay, nanosecond temporal checks, fail-closed qualification, monotonic uncertainty authority, tamper-evident ledger behavior and multiple passing test batches.
Do not call merged/current until canonical repo/revision is located and revalidated.

### R-002 — empirical qualification contamination
Conversation history reported isotonic calibration using a nominal holdout, implying the affected performance claims are NOT QUALIFIED until clean calibration/evaluation separation is rerun.
Treat as a high-priority research-integrity warning pending canonical artifact revalidation.

### R-003 — empirical research candidate domains
Carry/term structure, variance-risk-premium, intraday/session effects, pre-FOMC behavior and cross-market transmission were explored.
Several proxy shortcuts were rejected.
Do not promote any as live edge without exact data/provenance + chronological OOS evidence.

## Supersession rule

A later finding supersedes an earlier one only when:
- scope is compatible,
- revision/config is equal or newer,
- validation is equal or stronger,
- no load-bearing conflict remains.

Green CI alone does not supersede a root-cause defect if the behavior was merely bypassed.
