# ICARUS Gap and Goal Registry — 2026-12-03

**Status:** registry only; no execution authority is granted by this file.

**Authority:** this is the consolidated human-facing status index for this snapshot. `README.md`, `MASTER_INTEGRATION_INDEX.md`, and `EVIDENCE_FINDINGS_LEDGER.md` remain evidence/history and should link here rather than introduce conflicting status labels.
**Snapshot:** branch `freebuff/icarus-reliability-audit-and-claim`, base head `a4eafa1ba04dc09dfc055d24116904f7f3c5ec3e` plus the H2/H3/F-001 reconciliation work. H2 and H3 now have local focused evidence and are recorded as `VERIFIED_LOCAL`, not pre-change placeholders.

This registry is the cross-program index for what is known, owned, verified, blocked, reserved, or still only a goal. It deliberately links to the underlying finding documents instead of copying their long evidence. A status is not a release verdict, and a recorded fix is not re-proven merely by appearing here.

## Status vocabulary

| Status | Meaning |
|---|---|
| `VERIFIED_LOCAL` | Implemented and covered by fresh local evidence in this worktree. |
| `VERIFIED_LOCAL_SLICE` | A named slice is implemented and locally verified; the full stage/scope remains partial. |
| `VERIFIED_STACKED` | Implemented on a stacked branch/PR with recorded CI evidence; not merged here. |
| `IMPLEMENTED_STACKED_PENDING_FINAL_HEAD` | Implemented on a stacked branch, with final-head CI evidence still outstanding. |
| `PLAN_CODE_DIVERGENCE` | The written plan and implemented contract disagree; do not call the stage complete. |
| `PLAN_RECONCILED` | The written plan now names the implemented contract; the divergence is closed without a code migration. |
| `DEFERRED_EXPLICIT` | A named plan surface is deliberately not implemented, with a recorded decision and no hidden reimplementation. |
| `CONTROL_PLANE_IMPLEMENTED_ENGINE_PARTIAL` | Control-plane contract exists; engine-wide enforcement remains partial. |
| `RESIDUAL_OWNER` | Locally verified, with a remaining owner decision. |
| `LOCAL_CHAIN_AND_PIT` | Local hash-chain and point-in-time reconstruction evidence only. |
| `STALE_SNAPSHOT` | Observation is historical and not a current entitlement/health claim. |
| `FIXED_RECORDED` | The source audit records a repair and its focused verification; this registry pass did not rerun it. |
| `PARTIAL` | Meaningful controls exist, but the full invariant is not proven. |
| `STRONG_PARTIAL` | A substantial control exists; a named proof obligation or independent oracle remains. |
| `PLANNED` | A design/plan exists; implementation is absent or incomplete. |
| `OPEN` | No repository-native control closes the gap. |
| `OPEN_DEFECT` | A specific evidence-backed defect remains. |
| `STALE_CONTROL_PLANE` | Repository code/tests contradict the older control-plane text; reconcile the text, do not reimplement blindly. |
| `REPORTED_UNRECONCILED` | Reported evidence is useful but lacks canonical repo/revision revalidation. |
| `UNVERIFIED` | Canonical implementation/ownership/evidence is not established; fail closed. |
| `BLOCKED_EXTERNAL` | Requires an inaccessible repository, provider, credential, or sibling implementation. |
| `OWNER_DECISION` | Requires an owner policy/authority choice; engineering must not invent the answer. |
| `RESERVED` | A reserved path or coordination-owned resource prevents independent mutation. |
| `POLICY_INVARIANT` | A standing constraint, not a defect to close. |

## Parallel lanes

| Lane | Scope | Ready now? | Boundary |
|---|---|---|---|
| P1 | Control-plane truth reconciliation | Reconciled for F-001 and the OMNIVISION Stage 1 plan/code text; maintain links | Preserve the corrected status text; the governed store/gateway is explicitly deferred; no algorithm change was required for F-001. |
| P2 | Repo-native assurance / AEGIS | Yes, one finding at a time | AEGIS 019–030; do not convert partial controls into maturity claims. |
| P3 | Runtime and CI handoffs | H3 verified; H2 opt-in CLI with owner-controlled default; H1 reserved | No live restart, broker arming, or reserved workflow edit. |
| P4 | Sibling contracts | No | AION/DAEDALUS are sibling-owned; ARGUS/ATHENA/NEXUS/ORACLE lack canonical access. |
| P5 | Data federation and providers | No | Requires Engine-side evidence/health and provider entitlement; never copy plaintext credentials. |
| P6 | Authority and reserved resources | No | Live authority remains false; canonical bus/remote access is unavailable in this worktree. |

---

## 1. Control-plane findings (F-series)

Source: [`EVIDENCE_FINDINGS_LEDGER.md`](EVIDENCE_FINDINGS_LEDGER.md), [`MASTER_INTEGRATION_INDEX.md`](MASTER_INTEGRATION_INDEX.md), [`NEXT_CONNECTION_SEQUENCE.md`](NEXT_CONNECTION_SEQUENCE.md).

| ID | Current status | Owner / evidence | Smallest next action | Class |
|---|---|---|---|---|
| F-001 Public plant CLI contract | `VERIFIED_LOCAL` (control-plane text reconciled) | `icarus_plant/cli.py`; `tests_engine/test_plant.py::test_plant_cli_setup_accepts_root_after_subcommand`; `test_plant_cli_setup_writes_next_txt`; verified **2 passed** 2026-12-03. | Retain both invocation-order tests; run the reserved plant CI/Windows lane when H1 is released. | P1/P3, repo-addressable + reserved CI |
| F-002 Repo-verifiable control receipts | `IMPLEMENTED_STACKED_PENDING_FINAL_HEAD` | `icarus_control`; contracts under `docs/icarus-control-plane/contracts/`; PR #18 evidence | Obtain final-head CI evidence for the documentation/matrix head before treating PR #18 as finally verified. | P3, CI-bound |
| F-003 Market-data vintage preservation | `VERIFIED_LOCAL` with residual | `icarus_engine/feeds/vintage.py`; `tests_engine/test_data_vintage.py`; `docs/handoffs/ICARUS_VINTAGE_CHAIN_CODEX_HANDOFF_20261203.md`; 41 focused tests recorded | Decide external signature/venue attestation and owner-approved runtime consumption; do not make as-of replay a silent fallback. | P2/P6, owner decision |
| F-004 OMNIVISION Stage 0 | `VERIFIED_STACKED` | Runs `36071102061`, `36071102460` at `511814e1`; Stage 0 boundary tests | Preserve as the baseline for Stage 1; do not re-label the whole program from Stage 0. | P2, repo-addressable |
| F-005 OMNIVISION Stage 1 | `PARTIAL` + `PLAN_RECONCILED` | `icarus_engine/omnivision/{capabilities,provenance,trials,admissibility}.py`; `tests_engine/test_omnivision_stage1_integration.py`; verified 2026-12-03: **101 passed** focused, **148 passed** total OMNIVISION suite. The plan now points to the reconciled counterpart naming `capability_id`/`valid_from`; the older `control_store`/`gateway`/`version_id`/`available_at` plan is superseded and not executed. | Record the Stage 1 audit/checkpoint; the governed store/gateway and shared identity helpers stay explicitly deferred; no provider adapters. | P1/P2, repo-addressable |
| F-006 AION gap-history integrity | `OPEN_DEFECT` | Sibling `reppiks490/aion-parallax-research` at `12a7cb8e`; artifact `AION-GAP-INTEGRITY-v1` | Implement in AION: chain `source_gap_history` transitions, verify as-of consumption, add mutation/deletion/reorder regressions. | P4, sibling-owned |
| F-007 DAEDALUS protected-holdout lineage | `OPEN_DEFECT` | Sibling `reppiks490/daedalus-research-os` at `74ad9414`; artifact `DAEDALUS-PROTECTED-LINEAGE-v4` | Implement stable `source_lineage_id` + append-only descendant mapping and a no-holdout-recycling regression in DAEDALUS. | P4, sibling-owned |
| F-008 Missing ARGUS/ATHENA/NEXUS/ORACLE | `BLOCKED_EXTERNAL` | `SUBSYSTEM_ROTATION_FINDINGS.md`; no canonical implementations found | Locate canonical repo/revision/owner or record an explicit no-replacement decision; do not infer adapters. | P4, blocked |
| F-009 Provider capability is runtime state | `POLICY_INVARIANT` | `PROVIDER_CAPABILITY_SNAPSHOT.json`, `GITHUB_NATIVE_DATA_FEDERATION.md` | Refresh through Engine data-health evidence; keep installed/reachable/entitled/relevant independent. | P5, policy |
| F-010 Evidence independence follows upstream lineage | `POLICY_INVARIANT` | OMNIVISION v2 design; `CONNECTION_CONTRACTS.md` | Enforce shared-upstream de-duplication in Stage 1/admission; never count vendor copies as independent. | P2/P5, policy |

---

## 2. AEGIS findings 019–030

Source: [`AEGIS_IMPLEMENTATION_MATRIX.md`](AEGIS_IMPLEMENTATION_MATRIX.md). Statuses are copied conservatively from that matrix; none is a release verdict.

| ID | Status | Existing anchor | Smallest next action | Class |
|---|---|---|---|---|
| 019 Numerical stability / threshold topology | `PARTIAL` | `runtime.py::validate_values`; backtest validation | Inventory HARD vs EMPIRICAL thresholds; add epsilon/one-tick sweeps and authority non-increase checks. | P2, repo-addressable |
| 020 Checkpoint / recovery equivalence | `STRONG_PARTIAL` | `activation.py`; frozen replay tests | Add uninterrupted-vs-restart differential replay across indicators, MTF, overlays, pending state and journal. | P2, repo-addressable |
| 021 Artifact identity / substitution | `PARTIAL` | activation/backtest hashes; control receipts | Add typed domain-separated identities and a mutation matrix for model/config/dataset/calendar/cost artifacts. | P2, repo-addressable |
| 022 Configuration authority | `CONTROL_PLANE_IMPLEMENTED_ENGINE_PARTIAL` | activation overlays; control-plane ceilings | Bind authority-changing runtime defaults/overrides to a qualified bundle; fuzz FORBIDDEN/REPLAY/RECALIBRATE/REQUALIFY. | P2, owner-sensitive |
| 023 Validator monoculture | `PARTIAL` | pytest/TradingView/frozen replay; S4 oracle fields | Record oracle ancestry and add mutation/fault injection; cloning a validator cannot raise authority. | P2, repo-addressable |
| 024 Specification drift | `STRONG_PARTIAL` | `SPEC.md`/`spec.py`; `test_spec.py`; contracts | Add Requirement→Implementation→Test trace IDs and a deliberate-enforcement-removal mutation test. | P2, repo-addressable |
| 025 Resource exhaustion | `PARTIAL` | `orchestration.py`; activation locks/timeouts | Saturation/fault sweep across queue, SQLite lock, audit I/O, provider timeout and replay backlog. | P2, repo-addressable |
| 026 Multi-timeframe leakage | `STRONG_PARTIAL` | `pine/timeframe.py`; calendar; frozen replay | Make PARTIAL/FINAL and as-of semantics explicit; add future-tail and live-vs-causal parity tests. | P2, repo-addressable |
| 027 Vintage integrity | `STRONG_PARTIAL` | vintage chain/as-of; handoff; 41 focused tests | Preserve the local chain claim; decide external attestation and runtime consumption. Do not claim venue proof. | P2/P6, owner decision |
| 028 Latency leakage | `OPEN` | runtime timing fields; no end-to-end deadline | Add decision deadline/readiness envelope and p50/p95/p99 stress; late mandatory evidence cannot retain authority. | P2, repo-addressable |
| 029 Training-serving skew | `PARTIAL` | frozen `FEATURE_KEYS`; trainers; runtime/Pine paths | Run one causal stream through offline and live/incremental paths; compare keys, order, values, missingness and timing. | P2, repo-addressable |
| 030 Multiple comparisons | `STRONG_PARTIAL` | `research.py` holdout ledger and search counts | Extend exposure accounting across studies/agents/assets/timeframes; add a null-search benchmark. | P2, repo-addressable |

---

## 3. Reliability repairs R1–R16

Source: [`RELIABILITY_AUDIT_2026-12-01_ULTRA3.md`](../reliability/RELIABILITY_AUDIT_2026-12-01_ULTRA3.md), with the 2026-12-02 expansion in [`ICARUS_HISTORY_EXPANSION_2026-12-02.md`](../reliability/ICARUS_HISTORY_EXPANSION_2026-12-02.md). All rows here are `FIXED_RECORDED`: the source audit recorded the repair and focused/non-vacuous evidence; this registry did not independently rerun the production suites.

| ID | Area / recorded repair | Evidence anchor | Residual / next check |
|---|---|---|---|
| R1 | Expo push redirect/ambient-proxy credential leak | `test_push_egress.py`; audit §3 | Re-run in the applicable CI lane. |
| R2 | Phone relay idle timeout + bounded workers | `test_ingress_resource_guards.py`; audit §3 | Preserve `BoundedThreadingHTTPServer` contract. |
| R3 | Mobile gateway idle timeout + bounded workers | same | Preserve shared bounded server semantics. |
| R4 | Relay idle-close logging traceback | same | Keep log helper safe when request line is unparsed. |
| R5 | Workflow timeout gaps | `test_workflow_hardening.py`; audit §4 | All non-reserved jobs must retain bounded timeouts. |
| R6 | CI token permission gaps | same | PR-reachable jobs must remain read-only. |
| R7 | Workflow contract test | `test_workflow_hardening.py` | Add any new workflow to the same contract. |
| R8 | Supervisor restart coverage | `test_plant_supervisor_recovery.py`; `test_plant_supervisor_crash_loop.py` | H2 opt-in cap, stable-uptime reset, CLI flag and terminal add/spawn refusal covered; 17 passed with the recovery suite. |
| R9 | Relay client-abort handling | `test_ingress_resource_guards.py`; audit §3 | Re-run under Windows CI when H1 unblocks. |
| R10 | Relay framing/target/header bypasses | `test_relay_request_boundaries.py` | Keep raw-socket boundary tests. |
| R11 | Engine in-flight cap | `test_engine_server_bounds.py` | Preserve 503 overflow behavior. |
| R12 | CSV symlink/path escape | `test_path_boundary_attacks.py` | Keep realpath containment and malformed-root behavior. |
| R13 | Plant pid/birth-token/reaper races | `test_plant_recovery_edges.py` | Cross-process lock remains a known follow-up. |
| R14 | Token/base64/Bearer canonicalisation | `test_auth_boundary_failclosed.py` | Keep duplicate-header rejection. |
| R15 | CI no-op/fail-fast/credential persistence | `test_workflow_hardening.py` | Keep the contract synchronized with workflow edits. |
| R16 | Corrupt device store fail-closed | `test_auth_boundary_failclosed.py` | Keep clean 503, no traceback. |

---

## 3a. Reported / unreconciled research findings

Source: [`EVIDENCE_FINDINGS_LEDGER.md`](EVIDENCE_FINDINGS_LEDGER.md), sections R-001–R-003. These are not folded into the reliability repairs above because they require canonical revalidation or clean reruns.

| ID | Finding | Status | Evidence / next action | Class |
|---|---|---|---|---|
| R-001 | AEGIS isolated hardening work | `REPORTED_UNRECONCILED` | Ledger R-001; recover canonical repo/revision and rerun before claiming merged/current. | P2/P4, blocked pending identity |
| R-002 | Empirical qualification contamination | `OPEN_DEFECT` | Ledger R-002; isotonic calibration used a nominal holdout. Rerun clean calibration/evaluation separation; affected performance claims remain unqualified. | P2, high-priority research integrity |
| R-003 | Empirical research candidate domains | `UNVERIFIED` | Ledger R-003; carry/term structure, variance-risk-premium, intraday/session, pre-FOMC and cross-market results are leads only. Require exact data/provenance and chronological OOS before promotion. | P2, no promotion |

## 4. Reliability handoffs H1–H5 and B1

| ID | Status | Owner / blocker | Smallest next action | Class |
|---|---|---|---|---|
| H1 Windows CI test list and reserved workflow guards | `RESERVED` | `.github/workflows/test.yml` reserved by `icarus2-20261020-federation-integration`; audit §5 | When released: workflow `permissions: contents: read`, job timeouts, include the nine new test files (or run the full engine suite). No edit now. | P3, reserve-bound |
| H2 Unbounded supervisor crash-loop | `VERIFIED_LOCAL` capability + `OWNER_DECISION` default | `icarus_plant/supervisor.py`; `tests_engine/test_plant_supervisor_crash_loop.py`; audit §7.4 | Opt-in `Service.max_restarts` and `icarus-plant start --max-restarts N` allow N consecutive respawns and report `crash_loop` on the next consecutive crash; a 30-second stable run resets the streak, and default `0` remains unlimited. A terminal `crash_loop` rejects further `add`/`spawn` calls; fix the root cause and recreate the plant. Owner still decides whether a positive default is desirable. **17 passed** with the recovery suite. | P3, owner decision |
| H3 Acceptance persistence can be cancelled | `VERIFIED_LOCAL` | `.github/workflows/live-engine-federation-gate.yml`; `tests_engine/test_workflow_hardening.py`; audit H3 | Workflow now uses `cancel-in-progress: false` plus `queue: max` (up to 100 pending runs); the hardening test requires every main-writing workflow to use an explicit non-cancelling policy and pins the acceptance gate's retained pending queue. **15 passed**. | P3, workflow |
| H4 Actions pinned by major tags | `OWNER_DECISION` | all workflows; audit H4 | Decide repo-wide SHA pinning and automate verification; not a single-workflow fix. | P3, owner/workflow |
| H5 Engine in-flight cap | `FIXED_RECORDED` | `icarus_engine/server.py`; `test_engine_server_bounds.py` | Keep cap and non-daemon join behavior. | P3, repo-addressable |
| B1 Canonical coordination bus cannot be pushed | `BLOCKED_EXTERNAL` | `reppiks490/icarus-owner-actions`; no push credential | Stage records in `coordination/outbox/`; an authorized worker must publish; never manufacture a canonical event. | P6, blocked |

---

## 5. OMNIVISION program

Source: [`docs/superpowers/specs/2026-09-24-omnivision-epistemic-control-plane-v2-design.md`](../superpowers/specs/2026-09-24-omnivision-epistemic-control-plane-v2-design.md), [`docs/superpowers/plans/2026-09-24-omnivision-v2-stage1-trust-substrate.md`](../superpowers/plans/2026-09-24-omnivision-v2-stage1-trust-substrate.md) (reconciled counterpart; the [control-plane plan](../superpowers/plans/2026-09-24-omnivision-v2-stage1-control-plane.md) is superseded), and current `icarus_engine/omnivision/`.

| ID | Stage / goal | Status | Evidence / remaining gap | Class |
|---|---|---|---|---|
| OMN-0 | Foundation verification / remediation | `VERIFIED_STACKED` | Stage 0 runs `36071102061`, `36071102460`; boundary tests. | P2, complete for scope |
| OMN-1 | Capability registry + provenance DAG + search-aware trial ledger + governed admission | `PARTIAL` + `VERIFIED_LOCAL_SLICE` + `PLAN_RECONCILED` | `SourceCapabilityRegistry`, `ProvenanceDAG`, `TrialLedger`, `evaluate_admission`; **101 focused tests** and **148 total OMNIVISION tests** passed 2026-12-03. The plan now names `capability_id`/`valid_from`; the governed `control_store`/gateway path is explicitly deferred. | P1/P2, repo-addressable |
| OMN-2 | Calibration, confidence decomposition, abstention, staleness | `PLANNED` | Spec §19 Stage 2; no implementation claim. | P2, repo-addressable |
| OMN-3 | Negative knowledge, stronger novelty, search-aware statistics | `PLANNED` | Spec §19 Stage 3; depends on trial accounting. | P2, repo-addressable |
| OMN-4 | Regime/changepoint and causal-validation layers | `PLANNED` | Spec §19 Stage 4; after trial accounting. | P2, repo-addressable |
| OMN-5 | Authorized domain adapters | `BLOCKED_EXTERNAL` / owner | Spec §19 Stage 5; needs Stage 1 governance and provider/licensing decisions. No provider collection here. | P5/P6, owner |
| OMN-6 | Shadow system integration + proof-carrying candidates | `PLANNED` | Spec §19 Stage 6; no live execution authority. | P2/P6, owner |

No Stage 1 record may authorize live execution; all artifacts must retain `execution_authorized=false`.

---

## 6. Sibling systems

Source: [`SUBSYSTEM_ROTATION_FINDINGS.md`](SUBSYSTEM_ROTATION_FINDINGS.md), [`CONNECTION_CONTRACTS.md`](CONNECTION_CONTRACTS.md).

| ID | System | Status | Owner / evidence | Next smallest action | Class |
|---|---|---|---|---|---|
| SIB-AION | AION time/identity/replay | `OPEN_DEFECT` | Public repo `aion-parallax-research` at `12a7cb8e`; F-006 | Implement gap-history chain in AION; then revalidate the boundary. | P4, sibling |
| SIB-DAEDALUS | DAEDALUS research/holdout lineage | `OPEN_DEFECT` | Repo at `74ad9414`; F-007 | Stable lineage + descendant mapping + no-recycling test. | P4, sibling |
| SIB-ARGUS | ARGUS microstructure | `PARTIAL` / unavailable | Code-atlas evidence only; no live canonical tree | Recover/pin canonical ARGUS; implement source-manifest-vs-event-hash admission tests. | P4, blocked |
| SIB-ATHENA | ATHENA uncertainty/advisory | `PARTIAL` / unavailable | Code-atlas evidence only | Recover/pin ATHENA; preserve contributor lineage for uncertainty aggregates. | P4, blocked |
| SIB-NEXUS | NEXUS | `UNVERIFIED` | No canonical implementation found | Recover canonical repo/revision/contract or record no-replacement decision. | P4, blocked |
| SIB-ORACLE | ORACLE | `UNVERIFIED` | No canonical implementation found | Same as NEXUS; no inferred function. | P4, blocked |

The universal admission rule is in `CONNECTION_CONTRACTS.md`: missing canonical identity/timing/provenance/uncertainty/replay evidence means `UNVERIFIED`, no adapter, no authority.

---

## 7. Data federation and provider goals

Source: [`docs/AI_DATA_ACCESS.md`](../../docs/AI_DATA_ACCESS.md), [`GITHUB_NATIVE_DATA_FEDERATION.md`](../../GITHUB_NATIVE_DATA_FEDERATION.md), [`PROVIDER_CAPABILITY_SNAPSHOT.json`](PROVIDER_CAPABILITY_SNAPSHOT.json), and `AGENTS.md`.

| ID | Goal / gap | Status | Owner / evidence | Next smallest action | Class |
|---|---|---|---|---|---|
| DATA-01 Provider ownership and bounded failover | `POLICY_INVARIANT` | Intrinio preferred in Icarus; other K1 providers preferred in Icarus-engine; collector rules | Preserve `STANDBY_PREFERRED_OWNER`; do not duplicate requests. | P5, policy |
| DATA-02 Credential authority | `POLICY_INVARIANT` | GitHub Actions Secrets/Variables; `AI_DATA_ACCESS.md` | Use approved workflow injections only; never copy plaintext keys. | P5/P6, policy |
| DATA-03 Current data-health and gap ledger | `BLOCKED_EXTERNAL` | Engine `data_ingestion_manifest.json`, `DATA_GAP_LEDGER.md`, `data_health.json` not present in this worktree | Obtain Engine-side evidence/health; record inaccessible paths explicitly. | P5, blocked |
| DATA-04 Provider capability state is versioned | `PARTIAL` + `STALE_SNAPSHOT` | `PROVIDER_CAPABILITY_SNAPSHOT.json` observed 2026-09-24; no current provider collection here | Refresh via Engine lanes; do not treat the snapshot as current entitlement. | P5, external |
| DATA-05 Provider breadth only after governance | `PLANNED` / `BLOCKED` | OMNIVISION Stage 1/5; F-009/010 | Complete Stage 1 and source-admission contracts before adapters. | P5/P6, owner |
| DATA-06 Licensed raw data storage/redistribution | `OWNER_DECISION` | Provider terms; `CONNECTION_CONTRACTS.md` provider admission | Obtain explicit licensing/storage decision; do not publish raw licensed rows. | P5/P6, owner |

The 2026-09-24 capability snapshot is evidence of that observation, not a current health claim. Installed != reachable != entitled != relevant != independent != authoritative.

---

## 8. Authority, reserved paths, and environment blockers

| ID | Invariant / blocker | Status | Evidence | Action |
|---|---|---|---|---|
| AUTH-01 Live broker arming disabled | `POLICY_INVARIANT` | `AGENTS.md`, control-plane docs | Preserve; no runtime restart or order authority. |
| AUTH-02 No merge/push/deploy from this lane | `POLICY_INVARIANT` | task/coordination boundary | Keep commits local; do not publish. |
| AUTH-03 Reserved paths | `RESERVED` | `.github/workflows/test.yml`, `pyproject.toml`, `LICENSE.md`, root `README.md` | Do not edit; use H1 handoff. |
| AUTH-04 No git remote / canonical bus push | `BLOCKED_EXTERNAL` | `git remote -v` empty; B1 | Use the local handoff patch/outbox; authorized worker must transfer. |
| AUTH-05 No synthetic bars / no holdout recycling / no invented features | `POLICY_INVARIANT` | `AGENTS.md`, `SPEC.md`, AEGIS matrix | Preserve; never weaken to obtain green. |
| AUTH-06 No inferred sibling implementation | `POLICY_INVARIANT` | sibling rotation findings | Fail closed until canonical evidence exists. |

---

## 9. Program goals

| ID | Goal | Current status | Evidence / dependency |
|---|---|---|---|
| GOAL-01 Close known ICARUS-owned gaps | In progress | This registry; F/AEGIS/reliability rows | Prioritize repo-addressable rows; do not relabel external blockers. |
| GOAL-02 Preserve explicit external blockers | Active | F-006/7/8, DATA-03/04, B1 | Record source, reason and owner; no silent omission. |
| GOAL-03 Deterministic provenance and replay | Strong partial | vintage chain/as-of; OMNIVISION Stage 1; frozen replay | External attestation and runtime consumption remain open. |
| GOAL-04 Uncertainty cannot increase authority | Policy | AEGIS/OMNIVISION contracts | Enforce in every promotion/admission path. |
| GOAL-05 Complete OMNIVISION stage ladder | Stage 1 partial (plan reconciled) | OMN-0..6 | No provider adapters before Stage 1; the governed store/gateway is deferred; no live execution. |
| GOAL-06 Federated provider evidence with bounded ownership | Partial/policy | DATA-01..06 | Engine health and licensing decisions are external. |
| GOAL-07 Verified sibling integration | Blocked | SIB-* rows | Recover canonical implementations before adapters. |
| GOAL-08 Release evidence without authority inflation | Active | control receipts, CI, pinned revisions | Green CI/structural checks are not trading authority. |

---

## 10. Immediate execution order

1. **P1:** F-001 and the OMNIVISION Stage 1 plan/code text are reconciled; keep them pinned to fresh tests. Next Stage 1 action is the audit/checkpoint; the governed store/gateway stays deferred. Do not reimplement the CLI.
2. **P2:** first rerun the R-002 clean calibration/evaluation separation; then choose one AEGIS proof obligation (029 or 026 is the best next parity/leakage lever) and write the failing contract first. Do not claim parity from key-order checks alone.
3. **P3:** H3 is repaired and pinned; H2 has an opt-in cap and CLI with an unchanged default, pending owner policy; H1 stays reserved.
4. **P4:** do not touch sibling implementations from this repository; record handoffs instead.
5. **P5:** refresh data-health/provider evidence only through the Engine authority; keep the 2026-09-24 snapshot historical.
6. **P6:** preserve `execution_authorized=false`, no live broker, no reserved-path edits, and no canonical-bus claims.

## 11. Linked evidence

- Control plane: [`README.md`](README.md), [`MASTER_INTEGRATION_INDEX.md`](MASTER_INTEGRATION_INDEX.md), [`EVIDENCE_FINDINGS_LEDGER.md`](EVIDENCE_FINDINGS_LEDGER.md), [`NEXT_CONNECTION_SEQUENCE.md`](NEXT_CONNECTION_SEQUENCE.md), [`INTEGRATION_MANIFEST.json`](INTEGRATION_MANIFEST.json), [`HANDOFF_STATE.json`](HANDOFF_STATE.json).
- Assurance: [`AEGIS_IMPLEMENTATION_MATRIX.md`](AEGIS_IMPLEMENTATION_MATRIX.md), [`SUBSYSTEM_ROTATION_FINDINGS.md`](SUBSYSTEM_ROTATION_FINDINGS.md), [`CONNECTION_CONTRACTS.md`](CONNECTION_CONTRACTS.md).
- Reliability: [`RELIABILITY_AUDIT_2026-12-01_ULTRA3.md`](../reliability/RELIABILITY_AUDIT_2026-12-01_ULTRA3.md), [`ICARUS_HISTORY_EXPANSION_2026-12-02.md`](../reliability/ICARUS_HISTORY_EXPANSION_2026-12-02.md), [`ICARUS_TRIPLE_ANALYSIS_2026-12-02.md`](../reliability/ICARUS_TRIPLE_ANALYSIS_2026-12-02.md).
- Vintage continuation: [`ICARUS_VINTAGE_CHAIN_CODEX_HANDOFF_20261203.md`](../handoffs/ICARUS_VINTAGE_CHAIN_CODEX_HANDOFF_20261203.md).
- OMNIVISION: [`design`](../superpowers/specs/2026-09-24-omnivision-epistemic-control-plane-v2-design.md), [`Stage 1 plan`](../superpowers/plans/2026-09-24-omnivision-v2-stage1-trust-substrate.md) (superseded counterpart: [`control-plane plan`](../superpowers/plans/2026-09-24-omnivision-v2-stage1-control-plane.md)).
- Coordination/authority: [`AGENTS.md`](../../AGENTS.md), [`docs/AI_DATA_ACCESS.md`](../../docs/AI_DATA_ACCESS.md), [`GITHUB_NATIVE_DATA_FEDERATION.md`](../../GITHUB_NATIVE_DATA_FEDERATION.md).

## 12. Snapshot caveat

H2/H3 rows were updated after their focused tests passed in this worktree; the registry snapshot now reflects the integrated local state. No row here claims merge, deployment, provider collection, or execution authority. The external CI/Windows confirmation remains blocked by H1's reserved workflow and the absence of a configured remote.
