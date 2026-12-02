# ICARUS integration plan — multi-worker campaign, 2026-12-01

Worker: INTEGRATION worker 4 of 4 (session `freebuff-20261201-integration-worker-4`).
Branch: `freebuff/ec5684fd0f1022bdd8ab016d` (never `main`).
Base revision: `368ca57fb364e3ec1796136c24c78aaf9b0457a3`. Remote `main` then advanced to `f4a239dc12b1e056e1d06f4c03aba898c890072a` — one intervening commit, `research: refresh discovery catalogs catalog-registry-46765911186-1 [skip ci]`, which adds one catalog receipt JSON and changes no source, test, config or coordination path. `368ca57f` is an ancestor of `f4a239dc`; this branch merges into the new head cleanly (scratch worktree, zero conflicted paths) because every file here is an addition.
Status clock: `2026-12-02T05:32Z`. The first-packet pins in `HEADS.json` (`2026-12-02T04:02:49Z`) are historical: DATA `47c1ab68`, RELIABILITY `fb01bbf5`, LEAD `31d01091`, TALOS `dd267ba9`, `main` `f4a239dc`. The reviewed RELIABILITY tip is **`6cd1a777` with 95 selected tests and a confirmed `127*` loopback blocker**; do not merge `fb01bbf5` as current. §10 records each delta. A head listed here is a snapshot, not a promise: re-run `git ls-remote` before merging.

Method: offline reads, independent test execution, and the canonical bus validator. No provider request, no credential read, no runtime start/restart, no broker/live path, no merge, and no push to `main`.

`execution_authorized=false` throughout. Nothing in this packet qualifies a provider, a feed, a model, a strategy or a trade.

## 1. Receipts available to integrate

| Role | Record | Evidence | Status |
|---|---|---|---|
| DATA | `freebuff-20261201-data-worker-1`, branch `freebuff/4b0cdcfc958932111f212294` @ `47c1ab68` ("Reconcile collection receipts with catalog provenance") | `docs/audits/DATA_PROVIDER_READINESS_20261201.md`, `config/provider_licensing.json`, `coordination/bus/HANDOFF.md`, 12 mirrored events (pass-5 `UPDATE` and `COMPLETE`), updated summary | **PRESENT, reproduced at 259** |
| RELIABILITY | `freebuff-20261201-reliability-ultra3`, branch `freebuff/4b49acd7fe3c1274dd3f3872` @ `fb01bbf5` historical; reviewed `6cd1a777` | `coordination/outbox/reliability-ultra-3-20261201/` (session + 6 events, one `COMPLETE`, three handoffs, one parallel `UPDATE`), `docs/reliability/RELIABILITY_AUDIT_2026-12-01_ULTRA3.md` | **PRESENT at 29 (historical); reviewed 6cd1a777/95 selected, loopback blocker** |
| SCIENCE | — | — | **ABSENT** (`UNKNOWN`, not failure) |
| INTEGRATION | this session | this directory, `coordination/bus/` records, `icarus_control/integration_audit/` | **PRESENT** |

No SCIENCE branch exists on `origin`. `git ls-remote` shows five `freebuff/*` heads — DATA, RELIABILITY, this one, LEAD and TALOS — but only the first three are campaign roles. SCIENCE is recorded as `ABSENT`, never as passing and never as "zero findings". LEAD and TALOS are audited read-only in §10; neither changes the four-role receipt.

## 2. Independent reproduction (not a re-read of a claim)

| Claim | Revision | Command | Result | Verdict |
|---|---|---|---|---|
| DATA pass 1: `178 passed` | `d1f56d0e` | `pytest tests_engine/test_discovery_registry_*.py tests/test_catalog_registry_ingest.py` | `178 passed` | **matched that head** |
| DATA pass 2: `213 passed` | `41737dbf` | `pytest tests_engine/test_discovery_registry_*.py tests_engine/test_provider_readiness.py tests_engine/test_coordination_bus_records.py tests/test_catalog_registry_ingest.py` | `213 passed` | **matched that head** |
| DATA pass 3: `234 passed` | `7509fbe` | same four-target command as pass 2 | `234 passed` | **matched that head; superseded** |
| DATA pass 4 (historical): `249 passed` | `cdfd76f6` | same four-target command as pass 2 | `249 passed` | **matched that head; superseded by pass 5** |
| DATA pass 5 (snapshot): `259 passed` | `47c1ab68` | same four-target command as pass 2 | `259 passed` | **matches snapshot head** |
| Same discovery scope on `main` | `368ca57f` | `pytest tests_engine/test_discovery_registry_*.py tests/test_catalog_registry_ingest.py` | `136 passed` | expected: the repair is reverted on `main` |
| Same discovery scope on new `main` | `f4a239dc` | same command | `136 passed` | **matches**; DATA and RELIABILITY are still not merged |
| Reverted DATA repair on current `main` | `f4a239dc` + the `6c377c33` hunks (derived worktree, not a branch head) | `pytest tests_engine/test_discovery_registry_*.py tests/test_catalog_registry_ingest.py` | `167 passed` | **matches TALOS's resurrection audit** |
| Integration audit suite (current branch tip) | current tip (70 passed) | `pytest tests_engine/test_integration_audit.py tests_engine/test_integration_audit_edges.py tests_engine/test_refs.py` | `70 passed` | **matches** |
| RELIABILITY regression set: workflow hardening, supervisor recovery, ingress guards (three-file subset, historical) | `05b5a4fd` | `pytest tests_engine/test_workflow_hardening.py tests_engine/test_plant_supervisor_recovery.py tests_engine/test_ingress_resource_guards.py` | `20 passed` | **matched that head** |
| RELIABILITY regression set incl. push egress (historical) | `05b5a4fd` | the same three files plus `tests_engine/test_push_egress.py` | `22 passed` | **matched; superseded by 29** |
| RELIABILITY regression set after the parallel wave (historical) | `fb01bbf5` | the same four files | `29 passed` | **historical; reviewed 6cd1a777/95 selected, one 94/1 flake** |
| Full engine suite, `main` | `368ca57f` | `pytest tests_engine` in six file chunks plus slow files individually | **4,298 passed, 61 skipped, 0 failed, 111 subtests** over 4,359 of 4,447 collected ids | see §2.1 |

The full-suite row describes the code at `368ca57f`; `f4a239dc` adds one data receipt and no executable file, so the baseline applies unchanged there. The DATA four-target command cannot run on `main` at all — `tests_engine/test_provider_readiness.py` and `tests_engine/test_coordination_bus_records.py` exist only on the DATA branch.

The DATA count moved `178 → 213 → 234 → 249 → 259` and the RELIABILITY count `20 → 22 → 29` across the campaign, each time with a matching branch head. Each number was correct **at the revision it was run on**; no lane published a false count. The `167` row is a derived tree (`f4a239dc` plus only the reverted commit's hunks), not a branch head; it proves the reverted repair's tests pass on current `main`, not that the revert should be undone. The lesson is structural, not accusatory: an evidence line that names a target file set but not a revision drifts silently. `REPRODUCTION.json` keeps all four heads so the drift itself is auditable.

Environment: Python 3.12.3, pytest 9.2.0, `tzdata`, `openpyxl`, `fastapi`, `httpx`, `mcp`, `cryptography`, `xgboost 3.4.1`, `databento 0.91.0`. No `torch`, no Playwright/Chromium.

### 2.1 Baseline caveats (stated, not hidden)

- **88 test ids not executed.** `tests_engine/test_workspace_dashboard_browser.py` collects 88 ids and stalls at ~81% of a capped run here; it needs Chromium/Playwright. Counted as *not executed*, never as passing.
- **Five failures were environmental, then resolved.** Before installing the optional SDKs, `test_data_integrity.py::test_fitted_artifacts_carry_the_dataset_manifest` and three `test_review_fixes.py` cases returned `blocked`/`KeyError: 'significance'` for missing XGBoost, and `test_databento.py::test_doctor_roll_rule_contract_matches_adapter` reported `SDK=missing`. All five pass after installing `xgboost` and `databento`.
- **Skips** are optional-dependency and platform skips, the same kind CI self-skips.
- A five-minute per-command cap forced chunking. No chunk was skipped and no failure was filtered out.

## 3. Cross-agent compatibility audit

1. **The canonical validator passes vacuously at a repository root.** `python -m coordination_fabric --root <repo> validate` returns `{"events": 0, "sessions": 0, "summaries": 0, "valid": true}` because the fabric reads `<root>/coordination/{sessions,events,summaries}` while mirrors live deeper. **Stage the mirror as `<tmp>/coordination` before trusting a green result.** Staged: DATA alone `1/12/1`; the three-lane union validates and compiles with `collisions: 0`. The local auditor refuses `VALID` for an empty record set (`EMPTY`) and for records without an identity (`UNREADABLE`).
2. **Three mirror layouts now exist in one campaign.** Canonical `coordination/{sessions,events,summaries}`, DATA's `coordination/bus/…` (plus `INDEX.json` and `HANDOFF.md`), RELIABILITY's `coordination/outbox/<lane>/{session.json,events/}`. The auditor reads all three; anything that reads only one shape will see a present lane as absent. That is exactly how this packet's first draft missed the RELIABILITY receipt.
3. **A second/third lane breaks three assertions in the DATA lane's own bus test.** Measured on a scratch tree with all three lanes' records and the DATA test file: **3 failed, 3 passed**.
   - `test_index_lists_every_mirrored_record` — `INDEX.json` is `icarus-coordination-index-v1`, single-session, and asserts `listed == actual`.
   - `test_session_records_are_valid` — it requires `publication_channel` and `canonical_bus`, which the canonical session schema does not define; RELIABILITY's `session.json` omits them.
   - `test_mirrored_records_carry_no_credential_material` — its bearer regex matches the *prose* `Authorization: Bearer push-secret` in RELIABILITY's evidence, which describes a redaction test rather than containing a credential. The regex is `{8,}` characters; a realistic token is far longer.
4. **Trailing-slash reservations never collide in the canonical fabric.** A path written as `icarus_engine/umbra_lab/` is compared verbatim, so it cannot overlap `icarus_engine/umbra_lab/x.py`. The auditor normalizes trailing separators first, which can only surface more conflicts.
5. **Extra keys are tolerated** by both validators, but the DATA test requires `publication_channel`, `canonical_bus`, `goal_result`, `residual_blockers` and `execution_authorized`. Keep them.
6. **A completed lane that hands work off afterwards still compiles as `active`.** RELIABILITY's `COMPLETE` is at `19:05:00Z`, its three handoffs follow at `19:06–19:08`, and its parallel `UPDATE` follows at `04:30Z`; the canonical compile uses the latest event, so the current union reports `active: 1, terminal: 2`: DATA's pass-5 `COMPLETE` is latest, while RELIABILITY's future-dated `UPDATE` keeps that lane active. All three are finished — the handoffs, the update and the pass-5 receipt are part of finishing. Role receipts here treat a terminal event followed only by non-`CLAIM`/`PLAN` records as terminal (and a later `CLAIM`/`PLAN` reopens it, which is pinned by a test). Do not read `active: 1` as unfinished work; do read it as "the fabric cannot express completion-plus-later-record".
7. **The canonical bus tree does not pass its own validator, so the views are stale.** The checked-out canonical repo holds 56 sessions / 420 events / 26 summaries, but `ACTIVE.md`, `index.json` and `collisions.json` are still the `2026-10-25T16:41:50Z` compilation and omit every November record. `python -m coordination_fabric validate` and `compile` both abort on the full tree with `ValueError: unqualified paths require exactly one repo` for `coordination/events/2026/10/25/codex-20261025-icarus-licensing/20261025T164210Z-complete-licensing.json` (11 `repos`, unqualified `paths`, empty `targets`). The local validator counts 33 record-shape errors, starting with `icarus2-20261020-federation-integration` events `009`–`014`, which carry no `schema_version`.    The maintenance workflow validates the whole tree and pushes to `main`, so **no relay PR can publish until those legacy records are repaired or the relay is scoped** — a second, independent blocker beside the missing credential.

   An independent recomputation from the 420 immutable event files (402 with a parseable `at_utc`) finds **26 terminal / 33 non-terminal** sessions, not the compiled `26` non-terminal, and **99 distinct targets held by more than one non-terminal session** against `collisions.json`'s `0`. TALOS's separate pass measured `34` / `100`; the one-session, one-target delta is consistent with the 18 undated legacy events, which are themselves part of the schema drift. The hottest paths agree exactly (`dashboard.html`, `server.py`, `world-immersion.js` at six sessions each).

   At the `04:02:49Z` snapshot the staged campaign union validates at **44 events / 3 sessions / 2 summaries**; compile reports `active: 1, terminal: 2, stale: 0, collisions: 0`. Adding the LEAD lane gives **56 / 4 / 2** and `active: 2, terminal: 2, stale: 1, collisions: 0`. DATA's pass-5 `COMPLETE` is latest, so DATA is terminal; RELIABILITY's post-`COMPLETE` `UPDATE` is dated `04:30Z` (future-dated against the snapshot) and keeps it active; the LEAD lane's last event is `23:50Z`, past its four-hour window. Role receipts call all three terminal — each summary is `complete` and no later `CLAIM`/`PLAN` reopened any of them; the fabric has no "complete plus later record" state. These splits use the repository's `compile_reservations`; the canonical `coordination_fabric` is unavailable in this environment, so re-check them with the fabric before relay.

## 4. Conflict detection

Live reservations are compiled with the bus's own rules (latest event replaces, `RELEASE`/terminal clears, stale reserves nothing, mutual `cooperate` exempts). **After every lane is terminal the live view is necessarily empty**, so "live: CLEAR" alone proves nothing. The auditor therefore also scans the *lifetime* union of every target a session ever claimed, which is the check that can still fail.

| Owner | Reserved paths (abridged) |
|---|---|
| DATA | `icarus_engine/discovery_registry/*`, `config/provider_licensing.json`, `coordination/bus/INDEX.json`, `coordination/bus/HANDOFF.md`, `docs/audits/DATA_PROVIDER_READINESS_20261201.md`, `tests_engine/test_discovery_registry_*`, `tests_engine/test_provider_readiness.py`, `tests_engine/test_coordination_bus_records.py` |
| RELIABILITY | `icarus_engine/{bounded_http,server,csv_access,intelligence_gateway,phone_access_proxy}.py`, `icarus_mobile_gateway/{server,push,auth}.py`, `icarus_plant/{supervisor,cli}.py`, `tests_engine/test_{ingress_resource_guards,plant_supervisor_recovery,workflow_hardening,auth_boundary_failclosed,engine_server_bounds,path_boundary_attacks,plant_recovery_edges,relay_request_boundaries}.py`, `docs/reliability/RELIABILITY_AUDIT_2026-12-01_ULTRA3.md` |
| INTEGRATION (this) | `icarus_control/integration_audit/`, `tests_engine/test_integration_audit.py`, `tests_engine/test_integration_audit_edges.py`, `docs/integration/ULTRA_INTEGRATION_20261201/`, `coordination/bus/{sessions,summaries}/…integration-worker-4.json`, `coordination/bus/events/2026/12/01/freebuff-20261201-integration-worker-4/`, `coordination/bus/README.md` |
| MOBILE / DESKTOP | not touched by this lane, not duplicated |

**Verdict: live CLEAR, lifetime CLEAR.** No file path is claimed by two lanes; the only shared directory is `coordination/bus/`, where each lane owns distinct files. This is measured on the staged three-lane subset, using the bus's own rules. It is **not** a full-bus fact: the canonical `collisions.json` view is stale (`2026-10-25T16:41:50Z`), omits all November sessions, and the current canonical tree does not validate at all (§3.7), so reservations declared by 33 malformed legacy events cannot be evaluated by either compiler. Run over the canonical coordination directory, this auditor reports **75 lifetime collision entries across its 56 sessions** (historical overlap, including terminal lanes) and exits 1; the compiled `0` is therefore not a current-conflict fact, although the four-lane campaign subset is CLEAR. The only legacy reservations named in `ACTIVE.md` that could matter are `pyproject.toml` and `.github/workflows/test.yml` (`icarus2-20261020-federation-integration`), and neither is touched by this lane or the two it audits.

Two non-path conflicts remain, owned elsewhere:

- **Generated-view conflict:** `coordination/bus/INDEX.json` conflicts at merge and must be regenerated (§6).
- **History conflict:** `main` advanced to `6c377c33` and was reverted by `368ca57f`. Independently verified: `368ca57f^{tree} == c9bf2c4e^{tree} == f0c7b951…`, so `main`'s content is byte-identical to its pre-incident state. The DATA branch was cut at `6c377c33`, so merging it re-applies the repair deliberately.

## 5. Integration sequence

- **G0 — freeze check (complete, historical).** `368ca57f` tree verified identical across the revert; new `main` is `f4a239dc` = `368ca57f` + one catalog receipt, and this branch merges into it cleanly. DATA pinned at `47c1ab68`, RELIABILITY at `fb01bbf5`; the first-packet 259/29 reproductions are recorded. Current selected evidence: DATA 218/218 after path normalization (full 259 not rerun), RELIABILITY 95 selected at `6cd1a777` with a loopback blocker; 10 DATA conflicts unchanged; discovery scope on the new head 136 passed.
- **G1 — review both lanes (owner/lead).** DATA: `docs/audits/DATA_PROVIDER_READINESS_20261201.md` and `coordination/bus/HANDOFF.md`. RELIABILITY: `docs/reliability/RELIABILITY_AUDIT_2026-12-01_ULTRA3.md` plus its three handoffs. Acceptance: changes are additive, external blockers stay explicit, `execution_authorized=false` unchanged.
- **G2 — one PR per lane (owner only).** Do not squash the revert disclosure. Let the GitHub `tests` workflow run on each head.
- **G3 — reconcile the mirror before or with the merge.** Regenerate the index and apply the three test widenings in §6. Without that, a merged tree is red.
- **G4 — relay to the canonical bus (owner only, after the bus is repaired).** Convert each lane's shape into `<tmp>/coordination/{sessions,events,summaries}` — including RELIABILITY's outbox — then `validate` and `compile` before opening the canonical PR. The canonical tree itself currently fails validation on 33 legacy records, so the owner must repair or scope that first (§3.7, OWNER_ACTIONS A1).
- **G5 — full-suite CI on the merged head.** The workflow installs `ml`, `bridge` and `databento`, so the five dependency failures do not appear there, and its browser-capable jobs cover the 88 ids this sandbox could not run.
- **G6 — close only with all four receipts, or with the owner's explicit recorded decision to close without SCIENCE.** SCIENCE is absent; until that decision the campaign is *incomplete*, not green. (OWNER_ACTIONS A9 carries the same rule.)

## 6. Measured merge incompatibility and its verified remediation

Scratch tree: DATA's current `coordination/bus` (v1 index + `HANDOFF.md`), this lane's four record types, RELIABILITY's six outbox events and session. DATA's own `tests_engine/test_coordination_bus_records.py`, unmodified: **3 failed, 3 passed**. Re-verified at DATA `47c1ab68` against `f4a239dc`: the branch still produces **10 conflict paths** (3 modify/delete, 7 content), so pass 5 did not change the merge blocker. After regenerating the index with the command below and patching the test in the scratch copy only: **6 passed**.

```bash
python -m icarus_control.integration_audit index --mirror coordination/bus --out coordination/bus/INDEX.json
```

The generator emits `icarus-coordination-index-v2` with `sessions[]`, `events[]`, `documents` (carried over), `handoff_targets`, and `handoff_digest` pointing at `coordination/bus/HANDOFF.md` when that file exists — so the DATA lane's handoff test keeps passing. Paths are repository-relative inside a Git worktree and mirror-relative otherwise; neither depends on the caller's working directory. Refuses to write an index over unreadable records.

Three test widenings (the DATA lane owns the file; none was applied here):

```python
# 1. index: union over sessions[] and accept v2
assert index["schema_version"] == "icarus-coordination-index-v2"
listed = set(index["events"])
for entry in index["sessions"]:
    listed.add(entry["session_record"])
    if entry.get("summary_record"):
        listed.add(entry["summary_record"])

# 2. session extras: keep them required for bus-mirror lanes, or add the two keys
#    to RELIABILITY's session.json when relaying (no semantic change).

# 3. secret regex: require a realistic token length so security prose is not a hit
re.compile(r"(?i)bearer\s+[A-Za-z0-9._~+/=-]{24,}")
```

Alternative with zero test edits: keep each lane's mirror separate. It fragments the record and hides lanes from one another, so it is not recommended.

## 7. RELIABILITY handoff this lane must relay

`coordination/outbox/reliability-ultra-3-20261201/events/20261201T190800Z-handoff-integration.json`: the phone relay and mobile gateway now close idle connections (`request_timeout=30`) and refuse more than `max_inflight=32` concurrent requests with `503 + Retry-After`; Expo push no longer follows redirects or ambient proxies and fails closed. Normal phone flows are unchanged. If the tunnel legitimately needs more than 32 concurrent requests, raise `max_inflight` explicitly rather than removing the bound. No restart or pairing was performed by any lane.

## 8. What this packet does not do

No merge, no force-push, no `main` write, no restart, no phone pairing, no broker arming or execution-authority change, no provider call, no credential read, no spending, no training, no scheduler change, no mobile or desktop source edits, and no claim that SCIENCE work exists.

## 9. Re-verification

```bash
python -m pytest tests_engine/test_integration_audit.py tests_engine/test_integration_audit_edges.py -q
python -m icarus_control.integration_audit validate  --mirror coordination/bus
python -m icarus_control.integration_audit conflicts --mirror coordination/bus   # exits nonzero on live OR lifetime overlap
python -m icarus_control.integration_audit report \
    --mirror coordination/bus \
    --mirror <data-worktree>/coordination/bus \
    --mirror <reliability-worktree>/coordination/outbox \
    --reproduction docs/integration/ULTRA_INTEGRATION_20261201/REPRODUCTION.json \
    --heads docs/integration/ULTRA_INTEGRATION_20261201/HEADS.json \
    --out docs/integration/ULTRA_INTEGRATION_20261201/INTEGRATION_RECEIPT.json
```

`INTEGRATION_RECEIPT.json` records the union it was generated from (`mirror.roots`), the record digest, and — when `--heads` is passed — the external head snapshot with its observation time, so the artifact can be checked against the trees and heads it describes. At the snapshot that union is **3 sessions / 44 events / 2 summaries**; `validate` is shape-only and exits 0 on warnings, while `report` is the campaign gate.

`report` exits 0 only when the compatibility status is `VALID`, the live view is `CLEAR`, the lifetime scan is `CLEAR`, every reproduction row is `verified`, every terminal session published verification evidence, no session closed with a `blocked` summary, no session is past its stale window without a terminal event or summary, there is no compatibility warning (an unfinished session's reservation written as `paths` without `targets` is one, because the lifetime scan cannot see it), and no record declares `execution_authorized` other than `false` (including `null`). It exits 1 on any of those. Role gaps (for example SCIENCE) and fresh open lanes are printed but do not fail the command — they are campaign facts for the lead, not tool errors. `conflicts` exits nonzero on a live **or** lifetime overlap.

## 10. Lane delta after the first packet (2026-12-02)

The lanes moved repeatedly after the packet at `8c890261` (code head `3309f284`) was written. None is merged, and none changes the execution boundary.

| Lane | Head | What changed | Independent check |
|---|---|---|---|
| DATA | `freebuff/4b0cdcfc958932111f212294` @ `47c1ab68` | Pass 5: receipt-to-catalog provenance, offline source-pin verification, one pass-5 `UPDATE` and `COMPLETE`, updated summary, 12 bus events; residuals (provenance 4/11 providers, two quarantined Quiver paths) | Four-target suite **259 passed**; still **10 conflict paths** against `f4a239dc` |
| RELIABILITY | `freebuff/4b49acd7fe3c1274dd3f3872` @ `fb01bbf5` historical; reviewed `6cd1a777` | Parallel wave: six workstreams, 16 findings repaired, 103 new tests in 9 files; H5 closed; post-`COMPLETE` `UPDATE` dated `04:30Z` | Four-file set **29 passed** (historical); reviewed 11-file set **95 selected** with one 94/1 flake; `127.evil.example` blocker |
| LEAD | `freebuff/fefde241e0f154e517d815bf` @ `31d01091` | 63 files, a 12-event open session (last event `23:50Z`, now past its four-hour window), review/rehearsal/browser receipts; pins this lane at the stale `17c29054` / 42 tests | Four-lane stage **56 / 4 / 2 valid**, compile `active: 2, terminal: 2, stale: 1, collisions: 0`; G3 patch SHA-256 `755663fb…` matches; 10 DATA conflicts confirmed |
| TALOS | `freebuff/5c9b5e4115b40807a0a3b8c9` audited at `e6a79f5e`; head moved to `dd267ba9` | Four coordination-only commits: greeting, UMBRA memory-probe help, bus health, then an OMNIGENESIS missing-worker E2E plus an outbox `HANDOFF`. No session or summary; the outbox handoff is dated `2026-12-02T09:00:00Z`, future-dated against this packet's clock | DATA resurrection **167 passed**; UMBRA **28 passed / 6 failed / 3 skipped** without torch, the same six cgroup `PermissionError`s; bus recomputation **33 non-terminal / 99 contested** vs its **34 / 100**; OMNIGENESIS recovery **15 passed** at `4753484` |

**What this lane did with the delta.** Re-pinned DATA to `47c1ab68` and reproduced its four-target claim in the first packet (`259`; current selected 218/218 after path normalization, full 259 not rerun), then RELIABILITY to `fb01bbf5` and reproduced its four-file claim (`29`; historical, current selected 95 at `6cd1a777`), recording the `04:02:49Z` snapshot in `HEADS.json`. Kept every historical count (DATA 178/213/234/249, RELIABILITY 20/22) so the drift stays auditable. Reproduced TALOS's derived-tree `167` and its UMBRA claim (`31 passed / 6 failed` unpatched in its torch environment; here `28 / 6 / 3` without torch, same six failures). Recomputed the canonical bus and found the one-session/one-target delta consistent with the 18 events with no parseable `at_utc`.

**What it did not do.** It did not merge, push to another lane, restart anything, read a credential or call a provider. It did not reproduce the LEAD lane's 4,437-test merged suite or its 120/1/3 Chromium run: the full suite exceeds the five-minute command cap here, and this sandbox has no Chromium/Playwright. Those receipts remain scratch evidence for the owner's CI, not a merge authorization. The 88 dashboard browser ids are still not executed here.

**Disposition.** DATA and RELIABILITY remain merge-held (owner PR plus exact-head CI; DATA also needs the deliberate re-apply disclosure and the 10-path conflict resolution). The LEAD lane is open and waiting on A1/A2; its review is useful, but its INTEGRATION pin is stale. TALOS has no campaign role and no session/summary record; its request for one bounded lane is a lead/owner decision. SCIENCE remains absent.

**Pass-9 corrections (post-audit).** Two false-green paths are closed. A session, event or summary that declares `execution_authorized` other than `false` now makes compatibility `INVALID` and is listed under `authority_violations`; and any compatibility warning is exit-failing, so a reservation written as `paths` without `targets` can no longer register `lifetime CLEAR` simply because the scan cannot see it. Two probes cover both (`62 tests`). TALOS is re-pinned at `dd267ba9`: its fourth commit adds the OMNIGENESIS E2E, whose focused recovery claim (`15/15` at `4753484`) reproduces, and an outbox `HANDOFF` dated `2026-12-02T09:00:00Z` — future-dated against the audit clock and not a session/summary, so it is not counted as a campaign receipt. The deleted-module path, the `3309f284` head label and the three-heads sentence are corrected above.

**Pass-10 corrections (post-audit).** Both moving lanes were re-pinned at a recorded snapshot, `HEADS.json`, so "current" now names an observation time rather than asserting permanence. The paths-without-targets warning was narrowed to non-terminal reserving events: a `COMPLETE` that lists changed files is a change list, and the earlier rule would have failed a legitimate terminal record. Null authority declarations are now listed rather than silently skipped, matching the validator. `validate` is documented as shape-only; `report` is the gate. 63 tests; 40 events, compile `active: 1, terminal: 2, stale: 0` (`52 / 4 / 2`, `active: 2, terminal: 2, stale: 1` with LEAD).

**Pass-11 corrections (final audit).** The warning is now session-terminality aware, so a finished lane's post-`COMPLETE` `HANDOFF` or change list no longer fails, while an unfinished lane's paths-only `CLAIM` still warns and exits 1. The receipt embeds the `HEADS.json` snapshot through `--heads`, so the machine artifact carries the pins and their observation time. The stale `1/9/1` and "five outbox events" counts are corrected. 65 tests at pass 11; 42 events, compile `active: 1, terminal: 2, stale: 0` (`54 / 4 / 2`, `active: 2, terminal: 2, stale: 1` with LEAD).

**Pass-12 expansion (whole lineage).** `HISTORY.md` and `HISTORY.json` audit the HEAD ancestry:
4,828 commits from `312ff258` to `3b5eb8b`, nine author identities, 325 merges, zero tags, 72 days.
At `2026-12-02T05:32:05Z` the ref snapshot saw `git rev-list --all` = 4,921 against local HEAD 4,836: **85 commits outside HEAD** (80 lane + 5 cloud), summarized in `HISTORY.md` §8 and reviewed at lane level in §9. The findings that change how a lead should read this packet are in §11. 70 tests; 44 events,
compile `active: 1, terminal: 2, stale: 0` (`56 / 4 / 2` with LEAD).

## 11. Repository lineage (`312ff258` → `3b5eb8b`)

Full report: [`HISTORY.md`](HISTORY.md); machine facts: [`HISTORY.json`](HISTORY.json). This is the
whole HEAD ancestry, not the December campaign.

- **The origin is a paper engine, not a live bot.** Commit `312ff258` (2026-09-20) contained the engine,
  tests, bridge, Alpaca paper adapter and shadow broker. `execution_authorized=false` was already present
  in six engine modules; “paper ≠ broker” was added the next day. The boundary this packet enforces is
  the oldest invariant in the repository.
- **The operator runtime is frozen at 2026-10-25.** `README.md` and `START_HERE.md` pin the paper release
  to `a21507b8`; **1,490 commits and 2,902 added files** have landed through `3b5eb8b`, with **0 tags** and the root
  docs last touched 48 minutes after the pin (`344d06a7`), not since. The post-pin history is 97% provider receipts. `HEAD` is the research head, not the
  running release; the campaign audits that research head.
- **The repository is mostly evidence.** 4,984 of 6,085 files (81.9%) and 2,644 of 4,828 commits (54.8%)
  live under `automation_intelligence/`; November is 1,130/1,131 github-actions commits. A file or commit
  count about “Icarus” is an evidence-plane count unless the runtime surface is named.
- **HEAD is not the union.** At the `05:32:05Z` ref snapshot, 85 commits sit outside local HEAD. Four lane tips are not ancestors of `3b5eb8b`: LEAD `31d01091` (+20 commits, 28 coordination files), DATA `47c1ab68` (+13, 30 files/6 engine), RELIABILITY `6cd1a777` (+15, 114 files/42 engine/25 tests/16 workflows) and SCIENCE `0b42dcaf` (+32, 57 files/17 engine). Together they are 80 commits and 229 path-instances across 225 unique paths (+14,743/−493 by path-instance; +14,694/−483 deduplicated). Five cloud-landing commits add one 86-file desktop snapshot and four empty markers. The 44-event receipt covers INTEGRATION 26 + DATA 12 + RELIABILITY 6; LEAD and SCIENCE are absent. Lane-level dispositions are in `LANES.md` and `HISTORY.md` §9. See A14 and L10. `python -m icarus_control.integration_audit refs --check docs/integration/ULTRA_INTEGRATION_20261201/HISTORY.json` is the drift detector; a nonzero exit means a lane moved and the snapshot must be refreshed.
- **The DATA revert was a 34-second relocation.** `6c377c33` landed at 18:22:57Z and `368ca57f` reverted it
  at 18:23:31Z, same author, no reason recorded. `d1f56d0e` descends from `6c377c33`, not from the revert,
  so the repair was moved off `main` and then rebuilt on the DATA branch to 259 tests — it was not
  rejected. This is the exact timeline A10 and D6 now carry.
- **Continuity is high.** 75 of the 81 non-bytecode origin files (92.6%) remain at the same path, all 21
  origin test files and all 14 bridge sources survive. Only five `.bak` snapshots and `contracts.py` died;
  the 83 origin bytecode blobs were removed in the second commit.
- **Engine half not audited here.** `reppiks490/Icarus-engine` is unreachable from this worktree (no
  remote; anonymous `ls-remote` failed), so no Engine file, manifest or freshness claim was revalidated
  in this pass. That blocker is explicit in `HISTORY.md` §6.
