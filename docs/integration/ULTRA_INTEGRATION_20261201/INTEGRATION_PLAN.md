# ICARUS integration plan — multi-worker campaign, 2026-12-01

Worker: INTEGRATION worker 4 of 4 (session `freebuff-20261201-integration-worker-4`).
Branch: `freebuff/ec5684fd0f1022bdd8ab016d` (never `main`).
Base revision: `368ca57fb364e3ec1796136c24c78aaf9b0457a3` (= current `main` head, confirmed through the GitHub API).
Method: offline reads, independent test execution, and the canonical bus validator. No provider request, no credential read, no runtime start/restart, no broker/live path, no merge, and no push to `main`.

`execution_authorized=false` throughout. Nothing in this packet qualifies a provider, a feed, a model, a strategy or a trade.

## 1. Receipts available to integrate

The campaign has four roles. A role is only "present" when its session record, events and summary exist somewhere a lead can read.

| Role | Record | Evidence | Status |
|---|---|---|---|
| DATA | `freebuff-20261201-data-worker-1` on branch `freebuff/4b0cdcfc958932111f212294` | `docs/audits/DATA_PROVIDER_READINESS_20261201.md`, `config/provider_licensing.json`, 8 mirrored events, summary `2026-12-01T19:20:00Z` | **PRESENT, reproduced** |
| SCIENCE | — | — | **ABSENT** (`UNKNOWN`, not failure) |
| RELIABILITY | — | — | **ABSENT** (`UNKNOWN`, not failure) |
| INTEGRATION | this session | this directory, `coordination/bus/` records, `icarus_control/integration_audit.py` | **PRESENT** |

Only one `freebuff/*` branch exists on `origin` besides this one, so SCIENCE and RELIABILITY have published nothing reachable from this workspace. They are recorded as `ABSENT`, never as passing and never as "zero findings". If those lanes later push, re-run the audit below; no re-planning is needed.

## 2. Independent reproduction (not a re-read of the worker's claim)

Every number below was produced in this workspace on this branch or on a detached worktree of the DATA branch. Commands, revisions and outcomes:

| Claim | Revision | Command | Result | Verdict |
|---|---|---|---|---|
| DATA pass 1: `178 passed` | `d1f56d0e` | `pytest tests_engine/test_discovery_registry_*.py tests/test_catalog_registry_ingest.py` | `178 passed` | **matches** |
| DATA pass 2: `213 passed` | `41737dbf` | `pytest tests_engine/test_discovery_registry_*.py tests_engine/test_provider_readiness.py tests_engine/test_coordination_bus_records.py tests/test_catalog_registry_ingest.py` | `213 passed` | **matches** |
| Same scope on `main` (repair absent) | `368ca57f` | `pytest tests_engine/test_discovery_registry_*.py tests/test_catalog_registry_ingest.py` | `136 passed` | expected: the repair is reverted on `main` |
| Full engine suite, `main` | `368ca57f` | `pytest tests_engine` in six file chunks + slow files individually | **4,298 passed, 61 skipped, 0 failed, 111 subtests** over 4,359 of 4,447 collected test ids | see §2.1 |

Environment: Python 3.12.3, pytest 9.2.0, `tzdata`, `openpyxl`, `fastapi`, `httpx`, `mcp`, `cryptography`, `xgboost 3.4.1`, `databento 0.91.0`. No `torch`, no Playwright/Chromium, no Node-dependent browser run.

### 2.1 Baseline caveats (stated, not hidden)

- **88 test ids not executed.** `tests_engine/test_workspace_dashboard_browser.py` collects 88 ids and stalls at ~81% of a capped run in this sandbox; the file needs Chromium/Playwright and holds the process open. It is counted as *not executed*, not as passing.
- **Five failures were environmental, then resolved.** Before installing the optional SDKs, `test_data_integrity.py::test_fitted_artifacts_carry_the_dataset_manifest` and three `test_review_fixes.py` cases returned `blocked`/`KeyError: 'significance'` because XGBoost was absent, and `test_databento.py::test_doctor_roll_rule_contract_matches_adapter` reported `SDK=missing`. All five pass after installing `xgboost` and `databento`. They are dependency gaps, not defects, and are reported that way.
- **Skips are optional-dependency and platform skips** (Node, Chromium, Playwright, POSIX/Windows-only cases), identical in kind to CI's self-skips.
- A five-minute per-command cap forced chunking. Chunk boundaries and logs are recorded in `REPRODUCTION.json`; no chunk was skipped and no failure was filtered out.

## 3. Cross-agent compatibility audit

Checked against the canonical `coordination_fabric` rules (session `…-v2`, event `…-v2`, summary `…-v2`, safe relative paths, repo-qualified targets, unique event ids, terminal-only orphan events).

1. **The canonical validator passes vacuously at a repository root.** `python -m coordination_fabric --root <repo> validate` returns `{"events": 0, "sessions": 0, "summaries": 0, "valid": true}` because the fabric only reads `<root>/coordination/{sessions,events,summaries}` while the mirror lives at `<repo>/coordination/bus/…`. **A lead must stage the mirror as `<tmp>/coordination` before trusting a green result.** Staged, the DATA mirror validates as `sessions=1, events=8, summaries=1` and compiles to `terminal=1, collisions=0`; the staged union of both lanes validates as `sessions=2, events=11, summaries=2` and compiles to `terminal=2, collisions=0`. The local auditor therefore refuses to report `VALID` for an empty record set.
2. **`INDEX.json` is single-session and blocks a second worker.** `tests_engine/test_coordination_bus_records.py::test_index_lists_every_mirrored_record` asserts `listed == actual` over every record in the mirror, and the index carries one `session_id`, one `session_record` and one `summary_record`. Adding any second session's files therefore breaks that test even though the records themselves are valid. This is the one real merge blocker in the campaign; §5 gate G3 carries the fix.
3. **Trailing-slash reservations never collide in the canonical fabric.** A path written as `icarus_engine/umbra_lab/` is compared verbatim, so it cannot overlap `icarus_engine/umbra_lab/x.py`. The auditor normalizes trailing separators before applying the same ancestor rule, which can only surface more conflicts. Reported as a deliberate, documented divergence — stricter than the bus, never looser.
4. **Extra record keys are tolerated.** `publication_channel`, `canonical_bus`, `residual_blockers` and `goal_result` are additive and do not break either validator; `goal_result`, `residual_blockers` and `execution_authorized` are required by the DATA lane's own test, so any future worker should keep them.
5. **The DATA records carry no credential material** and declare `execution_authorized: false`; the auditor's hidden-key scan and the lane's own secret regexes both agree.

## 4. Conflict detection

Reservations were compiled to the DATA branch and to this branch with the bus's own rules (latest event replaces, `RELEASE`/terminal clears, stale sessions reserve nothing, mutual `cooperate` exempts).

| Owner | Reserved paths (abridged) |
|---|---|
| DATA `freebuff-20261201-data-worker-1` | `icarus_engine/discovery_registry/*`, `config/provider_licensing.json`, `coordination/bus/INDEX.json`, `docs/audits/DATA_PROVIDER_READINESS_20261201.md`, `tests_engine/test_discovery_registry_*`, `tests_engine/test_provider_readiness.py`, `tests_engine/test_coordination_bus_records.py` |
| INTEGRATION (this) | `icarus_control/integration_audit.py`, `tests_engine/test_integration_audit.py`, `docs/integration/ULTRA_INTEGRATION_20261201/`, `coordination/bus/sessions/freebuff-20261201-integration-worker-4.json`, `coordination/bus/summaries/…integration-worker-4.json`, `coordination/bus/events/2026/12/01/freebuff-20261201-integration-worker-4/` |
| MOBILE / DESKTOP | not touched, not duplicated |

**Conflict status: CLEAR.** No file path is claimed by two sessions; the only shared directory is `coordination/bus/`, and each side owns distinct files inside it. The canonical `collisions.json` view is stale (`2026-10-25T16:41:50Z`) and the canonical bus is read-only from this workspace, so this table — not `ACTIVE.md` — is the operative check for this campaign.

Two non-path conflicts remain and are *not* resolved here because they belong to other owners:

- **Generated-view conflict:** `coordination/bus/INDEX.json` will conflict at merge and must be regenerated (§5 G3).
- **History conflict:** `main` advanced to `6c377c33` and was reverted by `368ca57f`. Independently verified: `368ca57f^{tree} == c9bf2c4e^{tree} == f0c7b951e59c27f865ead01f4a99f92871a7225b`, so `main`'s content is byte-identical to its pre-incident state. The DATA branch was cut at `6c377c33`, so it carries the reverted commit as an ancestor; merging it re-applies the repair deliberately. Nothing is force-pushed and no content of that work remains on `main`.

## 5. Integration sequence

Each gate is independent, ordered, and reversible. No gate authorizes execution.

- **G0 — freeze check (complete).** `main` tree verified identical across the revert; DATA head pinned at `41737dbf`; 213-test claim reproduced; baseline recorded.
- **G1 — review the DATA branch (owner/lead).** Read `docs/audits/DATA_PROVIDER_READINESS_20261201.md` §1–§7 and the four commits. Acceptance: the eight repairs are additive, the external blockers stay explicit, and `execution_authorized=false` is unchanged.
- **G2 — rebase/merge under review (owner only).** Open one PR from `freebuff/4b0cdcfc958932111f212294` and let CI run; do not squash away the revert disclosure. The merge re-applies `6c377c33`'s content plus four passes.
- **G3 — regenerate the mirror index before or with the merge.**
  ```bash
  python -m icarus_control.integration_audit index --mirror coordination/bus --out coordination/bus/INDEX.json
  ```
  That writes `icarus-coordination-index-v2` with a `sessions[]` array covering both lanes. `tests_engine/test_coordination_bus_records.py::test_index_lists_every_mirrored_record` must then compare the union of `sessions[]`, `events[]` and each `summary_record` instead of the three singular keys. That file belongs to the DATA lane and was not edited here; the exact failing assertion and a verified workaround are in §6.
- **G4 — relay the mirror to the canonical bus (owner only).** Copy `coordination/bus/{sessions,summaries,events}` into `reppiks490/icarus-owner-actions:coordination/` on a branch, then run that repository's `python -m coordination_fabric validate` and `compile` before opening its PR. Stage it as `<tmp>/coordination` first (see §3.1).
- **G5 — full-suite CI on the merged head.** The GitHub `tests` workflow installs `ml`, `bridge` and `databento`, so the five dependency failures above do not appear there. The 88 browser ids that could not run here are covered by CI's browser-capable jobs; do not report this packet as cover for them.
- **G6 — close the campaign only with all four receipts.** SCIENCE and RELIABILITY are absent; the campaign is therefore *incomplete*, not green. The lead needs those two receipts or an explicit owner decision to close without them.

## 6. Known incompatibility, with evidence and remediation

Reproduced in a scratch tree with the DATA lane's own test file and both lanes' records: before regeneration it is **1 failed, 4 passed** (`test_index_lists_every_mirrored_record`, `listed != actual`); after regenerating `INDEX.json` to v2 and widening only the assertion, it is **5 passed**. Regenerating the index alone is not enough — the singular keys cannot describe two sessions, so the assertion must become a union over `sessions[]`. The scratch patch was never applied to the repository; the DATA lane owns that file.

Remediation (belongs to the DATA lane, not applied here):

```python
# test_index_lists_every_mirrored_record
assert index["schema_version"] == "icarus-coordination-index-v2"
listed = set(index["events"])
for entry in index["sessions"]:
    listed.add(entry["session_record"])
    if entry.get("summary_record"):
        listed.add(entry["summary_record"])
```

Until that lands, keeping the two mirrors separate is the only zero-edit alternative; it fragments the record and hides one lane from the other lane's index, so it is not recommended.

## 7. What this packet does not do

No merge, no force-push, no `main` write, no restart, no phone pairing, no broker arming or execution-authority change, no provider call, no credential read, no spending, no training, no scheduler change, no mobile or desktop source edits, and no claim that SCIENCE or RELIABILITY work exists.

## 8. Re-verification

```bash
python -m pytest tests_engine/test_integration_audit.py -q
python -m icarus_control.integration_audit validate   --mirror coordination/bus
python -m icarus_control.integration_audit conflicts  --mirror coordination/bus
python -m icarus_control.integration_audit report     --mirror coordination/bus \
    --reproduction docs/integration/ULTRA_INTEGRATION_20261201/REPRODUCTION.json \
    --out docs/integration/ULTRA_INTEGRATION_20261201/INTEGRATION_RECEIPT.json
```

Machine-readable results of the last execution are in `INTEGRATION_RECEIPT.json` next to this file.
