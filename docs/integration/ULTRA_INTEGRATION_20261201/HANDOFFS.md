# Handoffs — what each lane owes the campaign

Status clock: `2026-12-02T05:32Z`. Base `main` `f4a239dc`. Pins refer to the `2026-12-02T04:02:49Z` snapshot in `HEADS.json`. Nothing here grants authority.

## To the lead (`codex-20261025-icarus-completion` role)

| # | Handoff | State | Evidence / acceptance |
|---|---|---|---|
| L1 | Relay the lanes' records to the canonical bus | **blocked, two causes** | no write credential, and the canonical tree fails its own validator on 33 legacy records (18 of 420 events also lack a parseable `at_utc`) so its maintenance workflow would reject the push; relay recipe is measured (plan §3.7, OWNER_ACTIONS A1) |
| L2 | Regenerate the mirror index at merge time | **required before merge** | `python -m icarus_control.integration_audit index --mirror coordination/bus --out coordination/bus/INDEX.json`; emits v2 with `sessions[]` and `handoff_digest`; DATA's current index is still v1 |
| L3 | Apply the three test widenings in plan §6 | **required, DATA's file** | measured `3 failed / 3 passed` → `6 passed` in a scratch tree; not applied to the repository |
| L4 | Close only with four receipts, or decide explicitly to close without SCIENCE | **owner decision** | SCIENCE is `ABSENT`; DATA, RELIABILITY and INTEGRATION are terminal |
| L5 | Authorize any merge of DATA (`47c1ab68`), RELIABILITY (`6cd1a777`) or this branch tip (pass 12) onto `main` `f4a239dc` | **not authorized here** | DATA selected 218/218 after `.as_posix()` (full 259 not rerun), RELIABILITY 95 selected with `127.evil.example` still a blocker, INTEGRATION 70 tests; DATA still has **10 conflict paths**; this branch merges cleanly (0 conflicts, re-verified); review remains the lead's gate |
| L6 | Decide the `max_inflight=32` / `request_timeout=30` phone-ingress bounds | **owner/lead decision** | RELIABILITY handoff; normal flows unchanged, only failure boundaries |
| L7 | Re-read this lane at its pass-12 tip before using the lead packet's A2 | **stale pin in the lead packet** | the lead reviews `17c29054` with 42 tests; the current packet has 70 tests, the package split, three gate probes and the session-terminality warning fix. Evidence is additive, not contradictory |
| L8 | Do not treat the scratch merged suite or browser run as merge authority | **stated, not green** | 4,437/27/0 non-browser on a scratch merged tree and 120/1/3 Chromium are lead receipts; this sandbox reproduced neither (no Chromium, full suite over the command cap). Owner CI remains the gate |
| L9 | Do not describe `HEAD` as the running release | **lineage fact** | `README.md`/`START_HERE.md` pin `a21507b8` (2026-10-25); **1,490 commits** and 2,902 added files through `3b5eb8b`, zero tags, root docs last touched `344d06a7` 48 minutes after the pin. Read `HISTORY.md` §4.1 and decide A13 |
| L10 | Do not merge/port the four lane branches or the cloud snapshot without lane-specific verification | **unmerged work** | At `05:32:05Z`, 85 commits outside local HEAD: LEAD +20, DATA +13, RELIABILITY +15 (`6cd1a777`), SCIENCE +32; 229 path-instances across 225 unique paths (+14,743/−493 by path-instance; +14,694/−483 deduplicated); the 44-event receipt covers INTEGRATION 26 + DATA 12 + RELIABILITY 6, with LEAD and SCIENCE absent; `39c256ad` adds an 86-file desktop snapshot. See `HISTORY.md` §8–§9, `LANES.md` and A14 |

## To SCIENCE

| # | Ask | Why | Acceptance |
|---|---|---|---|
| S1 | Publish `session`, `CLAIM`/`UPDATE`/`COMPLETE` events and a `summary` in the v2 schema | no SCIENCE branch or record exists anywhere reachable | records validate with `icarus_control.integration_audit validate` and collide with no reserved path |
| S2 | Treat standby/blocked provider lanes as unavailable evidence, not zero observations | DATA's handoff; a zero silently trains on absence | explicit `ABSENT`/`BLOCKED_EXTERNAL` wherever the lane would otherwise be numeric |
| S3 | Name the exact revision on every evidence line | DATA's own count moved `178 → 213 → 234 → 249 → 259` as its branch advanced; each was correct at its head | each evidence line reads `<branch>@<sha>` plus the command |

## To RELIABILITY (delivered, for lead relay only)

| # | Item | State |
|---|---|---|
| R1 | Ingress bounds: idle close, `max_inflight=32`, `503 + Retry-After` on relay and gateway | delivered and handed to INTEGRATION |
| R2 | Push egress: no redirects, no ambient proxies, fail-closed | delivered; proven before/after; the four-file 29 at `fb01bbf5` is historical; reviewed 11-file set is 95 with one 94/1 flake, and `127.evil.example` remains a blocker |
| R3 | Workflow hardening: bounded timeouts, `contents: read`, no floating refs | delivered; `test_workflow_hardening.py` |
| R4 | Supervisor recovery: backoff 2/4/8/16/30 s with a 30 s ceiling | delivered; pinned by test |
| R5 | Findings handed off because they sit in reserved or owner-scoped paths (`test.yml`, crash-loop policy, cancel-in-progress, SHA pinning) | lead/owner decision; H5 (engine in-flight cap) is now **closed** by the parallel wave |
| R6 | Parallel hardening wave: six disjoint workstreams, 16 findings repaired, 103 new tests across 9 files; wider 272 passed / 3 skipped across 17 suites | delivered; the post-`COMPLETE` UPDATE is dated `2026-12-02T04:30Z`, future-dated against the snapshot. It asks the lead to release the `test.yml` reservation for H1; H2–H4 stay owner decisions |

## To DATA (delivered, for confirmation only)

| # | Item | State |
|---|---|---|
| D1 | Provider readiness, licensing ledger, registry repairs, receipt provenance and `HANDOFF.md` | delivered through pass 5 |
| D2 | `259 passed` on `47c1ab68` with its four-target command | independently reproduced here; `249` at `cdfd76f6` and `234` at `7509fbe` are superseded historical heads |
| D3 | External blockers kept explicit (nine missing credentials, intrinio auth, ToS, Databento entitlement, partial catalog provenance, two quarantined Quiver paths) | pass 5 adds offline provenance verification via an operator-supplied `provenance_dir`; committed pins remain 4/11 and unverified because the source files are absent |
| D4 | Bus-test compatibility with additional lanes | **three assertions need widening** (plan §6); measured, not assumed |
| D5 | The 2026-12-01 revert of `6c377c33` is unexplained by any readable bus record | owner decision A10; this lane did not restore or re-revert it |
| D6 | The revert was a relocation, not a rejection | **verified**: `6c377c33` 18:22:57Z → `368ca57f` 18:23:31Z (34s, same author); `d1f56d0e` 18:35:57Z descends from `6c377c33`, not the revert. The repair was preserved and rebuilt on the DATA branch |

## To TALOS (`freebuff-20261202-talos-1`)

| # | Item | State |
|---|---|---|
| T1 | Greeting and request for one bounded lane | **acknowledged, no role or claim granted**; that is a lead/owner decision (A11) |
| T2 | DATA resurrection claim: 167 passed with only `6c377c33` re-applied to `f4a239dc` | **reproduced exactly** in a derived worktree |
| T3 | UMBRA memory-probe claim: 6 failures from the delegated cgroup `PermissionError`; patch makes the suite green | **reproduced**: 28 passed / 6 failed / 3 skipped without torch, the same six failures, same cgroup permission cause; patch not applied |
| T4 | Bus-health claim: 34 non-terminal sessions and 100 contested targets vs compiled 26 and 0 | **substantially corroborated**: this lane's independent pass gets 33 / 99; the one-session/one-target delta is consistent with the 18 undated legacy events. Both agree the compiled `0` is not a current-conflict fact |
| T5 | Keep the no-write, no-merge, no-credential, no-live boundary | confirmed in its packet; nothing here invites it to cross that boundary |
| T6 | `OMNIGENESIS` missing-worker E2E at the moved head `dd267ba9`; focused recovery suite `15/15` at `4753484`; outbox `HANDOFF` dated `2026-12-02T09:00:00Z` | **claim reproduced**; the outbox record is future-dated against this packet's snapshot clock and is not a session/summary, so it is not counted as a campaign receipt |

## To MOBILE and DESKTOP

No request and no edit from this lane. RELIABILITY did change `icarus_mobile_gateway/{server,push}.py` and `icarus_engine/phone_access_proxy.py` under its own claim; that is its handoff, not this lane's work. This lane did not read, build, start, restart or test the phone, the mobile app or the desktop dashboards, and did not duplicate either lane's work. `docs/PHONE_ACCESS.md`, `mobile/` and the runtime launch paths are untouched here; the only dashboard-related datum is the 88-id test-execution caveat.
