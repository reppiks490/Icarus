# ICARUS five-chat campaign charter — 2026-12-01

Lead session: `freebuff-20261201-lead-1`
Lead branch: `freebuff/fefde241e0f154e517d815bf`
Source head at charter: `3db4db34a46c8e89b750326742b2a5fdb1422690` (86 uncommitted files across 71 status entries)
Packet commit: `a96f4c969c3bd17ee568626985251b607fe7389c` (published to `origin`, not `main`)
Ownership hold: `.github/workflows/test.yml` and top-level `README.md` are under
active canonical reservations; see `OWNERSHIP_HANDOFF.md`. The lead claims only
`coordination/lead-20261201/**` for this campaign.
Canonical bus: `reppiks490/icarus-owner-actions` at `aacf4b4` (read-only from this workspace)
Publication channel: `LOCAL_MIRROR_ONLY`; relay is an owner action.

This charter assigns non-overlapping work. It is not a merge authorization, a
restart instruction, a provider credential, a data licence or an execution
authority. `execution_authorized=false` and
`production_decision_authorized=false` remain in force.

## 1. Ownership matrix

| Role | Branch / head | Owned paths (exclusive) | State |
|---|---|---|---|
| **DATA** | `freebuff/4b0cdcfc958932111f212294` @ `7509fbe459624b06bd5f57d8764c4e8fe695d550` | `icarus_engine/discovery_registry/**`, `config/provider_licensing.json`, `docs/audits/DATA_PROVIDER_READINESS_20261201.md`, `tests_engine/test_discovery_registry_*.py`, `tests_engine/test_provider_readiness.py`, `tests_engine/test_coordination_bus_records.py`; bus files: `coordination/bus/{HANDOFF.md,INDEX.json}`, its session/summary and `events/2026/12/20261201T*.json` | **TERMINAL** — 234 tests reproduced; merge **held** |
| **SCIENCE** | not published | New-only scope: `icarus_engine/science_review/**` (new package), `tests_engine/test_science_review_*.py`, `docs/science/**`, `coordination/outbox/science-*` | **ABSENT / WAITING** — no branch, session, event or summary |
| **RELIABILITY** | `freebuff/4b49acd7fe3c1274dd3f3872` @ `05b5a4fd16198784f65a4c2c3821edb93f6152f5` | `icarus_engine/bounded_http.py`, `icarus_engine/phone_access_proxy.py`, `icarus_mobile_gateway/{server,push}.py`, `tests_engine/test_ingress_resource_guards.py`, `tests_engine/test_push_egress.py`, `tests_engine/test_plant_supervisor_recovery.py`, `tests_engine/test_workflow_hardening.py`, non-reserved `.github/workflows/*`, `docs/reliability/**`, its `coordination/outbox/**` records | **TERMINAL** — 22 tests reproduced; merge **held** |
| **INTEGRATION** | `freebuff/ec5684fd0f1022bdd8ab016d` @ `17c29054c697974cc14e611064ee9998bef048ed` | `icarus_control/integration_audit.py`, `tests_engine/test_integration_audit.py`, `docs/integration/ULTRA_INTEGRATION_20261201/**`; bus files: `coordination/bus/README.md`, its session/summary and `events/2026/12/01/freebuff-20261201-integration-worker-4/**` | **TERMINAL** — 42 tests reproduced; merge **held** |
| **LEAD** (this chat) | `freebuff/fefde241e0f154e517d815bf` @ source `3db4db34`; packet commit `a96f4c96` | `coordination/lead-20261201/**` only. The pre-existing 86-file worktree (including `icarus_engine/feeds/**`, `runtime.py`, `golive.py`, `data_contract.py`, `qualification/**`, `desktop/**`, `mobile/**`) is prior local work, not a new campaign claim. `.github/workflows/test.yml` and top-level `README.md` are **contested and held** (see `OWNERSHIP_HANDOFF.md`). | **ACTIVE** — evidence reviewed; no merge; two ownership holds |

The lead's pre-existing 86 files have **zero intersection** with all three
published worker branches (checked with `git status --porcelain -uall` and
`comm`; see `BRANCH_STATUS.json`). The two contested paths are separate active
canonical reservations, not worker collisions.

## 2. SCIENCE assignment while absent

SCIENCE has published nothing reachable from `origin` (no branch, no bus record;
checked with `git ls-remote`). Its assignment is new-only so it cannot collide:

- Build a read-only review of existing research evidence: holdout-once,
  preregistration, multiple-testing correction, corpus provenance and
  unavailable/standby lanes treated as absence rather than zero.
- Deliver a v2 session, `PLAN`/`CLAIM`/`UPDATE`/`COMPLETE` events and a terminal
  summary plus a machine-readable receipt in its own branch.
- Do **not** touch `icarus_engine/qualification/**`,
  `qualification_receipts.py`, `backtest.py`, `learning_fabric.py`,
  `trainers/**`, `corpus_manifest.py`, `data_contract.py`, `feeds/**`,
  `runtime.py`, `golive.py`, `mobile/**`, `desktop/**`,
  `.github/workflows/**`, `docs/icarus/research/**`, `docs/icarus/handoffs/**`,
  `HANDOFF_LOG.md`, `coordination/CURRENT_FINDINGS.md`, `state.json`,
  `instruction.txt`, or any lead-packet path.
- No provider call, credential, strategy promotion, live arming or claim that an
  absent lane produced observations. A review-only receipt is acceptable; an
  invented result is not.

If SCIENCE does not publish, the campaign closes only by an explicit owner
decision. Absence is never recorded as a pass.

## 3. Integration gates

| Gate | Requirement | State |
|---|---|---|
| G0 | Freeze the branches and verify `main`'s tree after the revert | **PASS** — `main` `368ca57f` tree `f0c7b951…`; DATA carries reverted `6c377c33` as an ancestor |
| G1 | Lead source review of each lane, not only its tests | **PASS for evidence; merge held** — see `REVIEW_2026-12-01.md` |
| G2 | Any DATA or RELIABILITY merge is an owner-authorized PR with exact-head CI; no automatic merge, no force push | **OPEN** — DATA merge deliberately re-applies the reverted repair; RELIABILITY has H1–H5 decisions |
| G3 | Reconcile the v2 index, event enum and optional session extras before a combined merge, including the relay-stage mirror | **PASS IN SCRATCH** — code merge 233/1 → 234; full relay mirror 27 events before/28 after, 3 failed/3 passed → 6 passed; final patch `G3_TEST_WIDENING.patch` (12+ bearer) |
| G4 | Relay the 21 worker events / 3 sessions / 2 summaries plus this lead packet (12 events / 1 session, total 33/4/2) to the canonical bus, then validate and compile | **BLOCKED** — no push credential; 33/4/2 validates locally |
| G5 | Hosted exact-head CI, including the 124 browser tests across seven files (88 dashboard ids) | **PARTIAL** — browser harness ran 120/1/3; dashboard 87/88 has a pre-existing main failure; power order/timing failures also reproduce on main; hosted CI/Windows open |
| G6 | Four role receipts, or an explicit owner decision to close without SCIENCE | **OPEN** — 3/4 present |

## 4. Boundaries

- No live restart, broker arming, order authority or trading-authority change.
- No provider collection, credential access, raw vendor payload publication,
  spend, training or scheduler change.
- No force push, no automatic merge, no write to `main`, no write to
  `reppiks490/icarus-owner-actions` from this workspace.
- No phone pairing or physical-device claim; the phone work remains deferred
  under the prior owner directive.
- No claim that a test passed unless it was run here or the worker's exact
  command is reproduced here; no claim that absent work exists.
- Worker branches remain isolated. Integration is a reviewed PR decision, not a
  side effect of this packet.
