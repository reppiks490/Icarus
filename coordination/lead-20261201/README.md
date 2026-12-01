# Lead packet — ICARUS five-chat campaign, 2026-12-01

Status: **LEAD ACTIVE; 3/4 lanes terminal; SCIENCE absent; no merge authorized.**

Branch: `freebuff/fefde241e0f154e517d815bf`
Source head: `3db4db34a46c8e89b750326742b2a5fdb1422690` (86 files / 71 status entries)
Initial packet commit: `a96f4c969c3bd17ee568626985251b607fe7389c`; latest event:
`20261201T235000Z-update-browser-metadata-correction`; branch published on `origin`
Ownership holds: `.github/workflows/test.yml` and top-level `README.md` are under
active canonical reservations; see `OWNERSHIP_HANDOFF.md`.
Packet: this directory; bus records under `bus/`
Canonical bus: `reppiks490/icarus-owner-actions` @ `aacf4b4`
Publication: **LOCAL_MIRROR_ONLY** — the bus is not writable from this workspace.

## Contents

| File | Purpose |
|---|---|
| `TEAM_CHARTER.md` | Non-overlapping ownership, SCIENCE's new-only scope, boundaries |
| `REVIEW_2026-12-01.md` | Independent evidence review of DATA, RELIABILITY and INTEGRATION |
| `BRANCH_STATUS.json` | Canonical heads, counts, holds, path-collision result, bus blocker, authority flags |
| `PUBLICATION.json` | Branch/evidence commits, audit state and live `main` head |
| `OWNERSHIP_HANDOFF.md` | Active reservations on `test.yml` and top-level `README.md` |
| `HANDOFF_MATRIX.md` | Every worker handoff with an explicit disposition |
| `OWNER_ACTIONS.md` | Relay, merge, G3, CI, phone-bound and SCIENCE decisions |
| `INTEGRATION_REHEARSAL.md` | Scratch merge rehearsal: 10 DATA conflicts, G3 result and limits |
| `G3_TEST_WIDENING.patch` | Final v2 compatibility patch: index, event enum, session extras, 12+ bearer |
| `MERGED_SUITE_2026-12-01.md` | Full non-browser `tests_engine` suite: 4,437 passed, 27 skipped, 0 failed |
| `MERGED_SUITE.json` | Machine-readable per-group suite receipt |
| `BROWSER_VERIFICATION_2026-12-01.md` | Real-Chromium browser run: 120 passed, 1 skipped, 3 failed |
| `BROWSER_VERIFICATION.json` | Machine-readable browser failures and `main` baseline |
| `bus/` | Relayable v2 session + PLAN/UPDATE/WAITING/HANDOFF records |

## What was verified here

- DATA @ `7509fbe4`: **234 passed** (discovery registry, provider readiness, bus
  records, catalog ingest).
- RELIABILITY @ `05b5a4fd`: **22 passed** (ingress guards, push egress, workflow
  hardening, supervisor recovery).
- INTEGRATION @ `17c29054`: **42 passed** (integration audit).
- Three-lane mirror: **21 events, 3 sessions, 2 summaries**, both the integration
  auditor and the canonical `coordination_fabric` validator return valid with
  zero live or lifetime conflicts.
- Four-lane relay stage (workers + this packet): **33 events, 4 sessions, 2
  summaries**, valid; compile reports `active 2, terminal 2, stale 1, collisions
  0`.
- Scratch merged tree (INTEGRATION → RELIABILITY → DATA): INTEGRATION and
  RELIABILITY clean; DATA **10 conflict paths** because `main` reverted
  `6c377c33`; resolved DATA-side only in scratch. Before G3: **233 passed / 1
  failed** (DATA), **22** (RELIABILITY), **42** (INTEGRATION). After the v2 index
  and index-test union: **234 passed**; merged bus valid `2/13/2`; cross-lane
  smoke **96 passed, 1 skipped**.
- Full four-lane relay mirror: 27 events before the appended relay event, 28
  after; **3 failed / 3 passed** before widenings and **6 passed** after. The
  patch covers optional session extras, `PLAN`/`WAITING`, index union and order,
  and a 12+ bearer threshold. The canonical detailed record is
  `INTEGRATION_REHEARSAL.md`; `BRANCH_STATUS.integration_rehearsal` is the
  machine-readable copy.
- Full non-browser `tests_engine` suite on the scratch tree: **4,437 passed, 27
  skipped, 0 failed** of 4,464 selected; 124 browser tests excluded. Six bounded
  groups, 111 subtests, 580.47s. The combined 4b run was wrapper-cut at 64%;
  split 4b1/4b2 reruns completed. See `MERGED_SUITE_2026-12-01.md`.
- Browser harness on the scratch tree with real Chromium: **120 passed, 1
  skipped, 3 failed** of 124. Dashboard **87/88** (backtest failure reproduces
  on clean `main`); smaller files **33 passed, 1 skipped, 2 failed**, including
  order/timing start failure that also reproduces on clean `main`. Browser gate
  is **PARTIAL**, not green. See `BROWSER_VERIFICATION_2026-12-01.md`.
- Separate `tests/` tree: **107 passed**. This is a different scope from
  `tests_engine` and is not combined into an all-tests claim.
- The lead's 86 files (71 status entries) have **zero intersection** with the
  three published worker branches; the lead's new claim is only
  `coordination/lead-20261201/**`.
- SCIENCE: no branch or record; **WAITING**, never a pass.

## What was not done

No merge, force push, `main` write, bus write, restart, phone pairing, provider
call, credential read, spend, training, scheduler change or execution-authority
change. No worker branch was checked out or modified. Hosted CI was not run.
The **124 browser tests across seven files** were run with real Chromium but
are **not green** (120 passed, 1 skipped, 3 failed); the DATA branch still carries the
reverted `6c377c33`; any merge is a deliberate owner decision with CI and G3
reconciliation. The scratch rehearsals reconciled both the code-merge G3 and
the full four-lane relay-stage G3 (4 sessions/28 events, 6 passed), and the
non-browser merged engine suite (4,437 passed / 27 skipped / 0 failed), the
browser run (120/1/3), and the separate `tests/` tree (107/107). Exact-head CI,
the three browser failures, Windows, and a real merge remain owner decisions.
RELIABILITY H1–H5 and the phone-ingress bounds remain decisions.

## Relay

See `OWNER_ACTIONS.md` §A1 and `bus/README.md`. The worker lanes stage as
21/3/2; the measured four-lane total is **33 events / 4 sessions / 2
summaries**. Validate and compile on the staged root, then open a PR on the
canonical bus. Do not validate at a repository root.
