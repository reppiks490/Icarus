# ICARUS Evidence & Findings Ledger — Consolidated Delta

## VERIFIED

### F-001 — public plant CLI contract repaired and verified locally
`icarus_plant/cli.py` attaches a subcommand-local `--root` option (with `argparse.SUPPRESS`) to each plant subcommand while retaining the global form.
Verified 2026-12-03 on `freebuff/icarus-reliability-audit-and-claim`:
- `tests_engine/test_plant.py::test_plant_cli_setup_accepts_root_after_subcommand` — PASS
- `tests_engine/test_plant.py::test_plant_cli_setup_writes_next_txt` (global-root form) — PASS
Status: **VERIFIED_LOCAL**.
Boundary: PR #18 remains the older CI workaround head. The repair is now externally exercised at `3f2ee16a`: tests run `47069337858` passed the `engine` and `engine-windows` jobs; the workflow itself remains reserved under H1.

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
Pinned evidence head: `12a7cb8ef99e84ce50b766db0aea1592b3906f80`; observed head on 2026-12-03: `60954aa2c241612f464fcd5e8dc3d636d2e3e3dd`.
Replay-relevant `source_gap_history` is not covered by the main integrity verification chain.
Revalidated 2026-12-03 at observed head `60954aa2`: `source_gap_history` now has immutable update/delete triggers, but it has no hash-chain columns and `EventStore.verify_chain` verifies only sources and events. The defect persists, with partial SQL-level mitigation.
Status: **OPEN DEFECT**.

### F-007 — DAEDALUS protected-evidence lineage gap
Pinned evidence head: `74ad94149b02ddd3f69d535ee5fdc00c1fdbe096`; observed head on 2026-12-03: `b40ac86cfac985aaeb641ce845f2c24aefcbda6b`.
Protected exposure identity is tied to full snapshot SHA without proven stable logical-source ancestry across descendants.
Revalidated 2026-12-03 at observed head `b40ac86c`: `holdout.py` still keys `holdout_exposures` by `source_sha256`; no lineage module or descendant-mapping test was found. The defect persists.
Status: **OPEN DEFECT**.

### F-008 — NEXUS found in-repo; ARGUS/ATHENA/ORACLE still missing
NEXUS is present at `icarus_engine/native_subsystems/_divine/nexus/{__init__,contracts,source_health}.py` in this branch and on Icarus `main`. It defines `StreamIdentity`, `StreamManifest`, `BarEvent`, `VectorEvent`, `SourceHealthPlane`/`SourceHealthRegistry`, and is imported by `icarus_engine/subsystem_connections.py`; tests live in `tests_engine/test_native_subsystem_sources.py` and `test_subsystem_connections.py`. Contract/version and admission semantics still need review.

ARGUS, ATHENA and ORACLE still have no canonical `.py` module in the Icarus or Engine `main` trees. Only code-atlas and MCP evidence events were observed on 2026-12-03. They remain fail-closed; do not infer adapters.
Status: **PARTIAL — NEXUS IDENTIFIED, THREE REMAIN UNVERIFIED**.

### CONN-001 — desktop/GitHub connection restored and exercised (2026-12-03)
Verified `2026-12-03T08:38Z–08:57Z`:
- `gh` authenticated as `reppiks490` with `repo`, `workflow`, `read:org` and `gist` scopes; `api.github.com` returned 200; `origin` configured as `https://github.com/reppiks490/Icarus.git`.
- Branch fast-forwarded `3768a747..3f2ee16a` (36 ahead, 0 behind; no force).
- Canonical bus session + CLAIM published at `aafe18d887c326ec9f5127a9e9cc5001bc8c68c8`; `python -m coordination_fabric validate` reported `valid: true` (444 events, 66 sessions, 0 collisions).
- H3 external evidence: dispatch `47069379605` succeeded while dispatch `47069412531` stayed queued; `47069412531` then started and succeeded instead of being cancelled.
- Tests run `47069337858`: `engine` success; `engine-windows` success at `2026-12-03T09:11:20Z`; `engine-windows-python310-restart-setup` success; `mobile` failed on pre-existing Expo patch drift (`expo@57.0.31` vs `~57.0.34`, `expo-constants@57.0.22` vs `~57.0.25`, `expo-notifications@57.0.24` vs `~57.0.26`), the same failure present at `3768a747`. The overall run is red only because of mobile.
- Engine evidence at `078316fe`: `data_health.json` generated `2026-12-03T08:26:27Z` with 86 sources (OK 34, FAILING 37, BLOCKED 6, DEGRADED 3, STALE 6; `execution_authorized=false`); manifest has 55 sources (sha256 `82c6649b…`); the provider gap ledger remains the 2026-10-16 audit.
- NEXUS exists in-repo; its focused tests (`test_native_subsystem_sources.py`, `test_subsystem_connections.py`) passed **20 passed, 1 skipped, 21 collected** locally; ARGUS/ATHENA/ORACLE do not have canonical modules.

Boundary: no merge, deployment, provider collection, live broker arming or execution-authority change. Publication is not completion, and health counts are not entitlement.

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
