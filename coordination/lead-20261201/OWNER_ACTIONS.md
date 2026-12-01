# Owner actions — five-chat campaign closeout

Nothing in this packet was authorized by the workers or performed as a merge,
restart, provider call or live-authority change. This chat is the lead for the
campaign, not the owner of the repository or the bus.

## A1. Relay the records to the canonical bus — required

The bus is readable here but not writable: `GITHUB_TOKEN`, `GH_TOKEN` and
`GITHUB_PAT` are unset, and `git push --dry-run` fails with
`could not read Username for 'https://github.com'`.

Stage the three worker lanes and this lead packet, then validate and compile:

```bash
mkdir -p /tmp/icarus-bus-stage/coordination/{sessions,summaries,events/2026/12/01}
# DATA
cp <data-worktree>/coordination/bus/sessions/*.json      /tmp/icarus-bus-stage/coordination/sessions/
cp <data-worktree>/coordination/bus/summaries/*.json     /tmp/icarus-bus-stage/coordination/summaries/
cp <data-worktree>/coordination/bus/events/2026/12/*.json /tmp/icarus-bus-stage/coordination/events/2026/12/01/
# RELIABILITY
cp <reliability-worktree>/coordination/outbox/reliability-ultra-3-20261201/session.json \
   /tmp/icarus-bus-stage/coordination/sessions/freebuff-20261201-reliability-ultra3.json
mkdir -p /tmp/icarus-bus-stage/coordination/events/2026/12/01/freebuff-20261201-reliability-ultra3
cp <reliability-worktree>/coordination/outbox/reliability-ultra-3-20261201/events/*.json \
   /tmp/icarus-bus-stage/coordination/events/2026/12/01/freebuff-20261201-reliability-ultra3/
# INTEGRATION
cp <integration-worktree>/coordination/bus/sessions/*.json  /tmp/icarus-bus-stage/coordination/sessions/
cp <integration-worktree>/coordination/bus/summaries/*.json /tmp/icarus-bus-stage/coordination/summaries/
cp -r <integration-worktree>/coordination/bus/events/2026/12/01/freebuff-20261201-integration-worker-4 \
   /tmp/icarus-bus-stage/coordination/events/2026/12/01/
# LEAD (this packet)
cp coordination/lead-20261201/bus/sessions/*.json  /tmp/icarus-bus-stage/coordination/sessions/
cp -r coordination/lead-20261201/bus/events/2026/12/01/freebuff-20261201-lead-1 \
   /tmp/icarus-bus-stage/coordination/events/2026/12/01/
cd <path-to-icarus-owner-actions-checkout>
python -m coordination_fabric --root /tmp/icarus-bus-stage validate
python -m coordination_fabric --root /tmp/icarus-bus-stage compile
```

The module lives in the bus checkout, so run it from there with `--root`, or set
`PYTHONPATH=<bus-checkout>`; `cd` into the stage alone gives
`No module named coordination_fabric`.

Measured on the four-lane relay stage after the appended updates:
**33 events, 4 sessions, 2 summaries, valid**; compile reports
`active: 2, terminal: 2, stale: 1, collisions: 0`. The three worker lanes alone
measure 21/3/2; this lead packet contributes twelve events (the initial four,
the ownership correction, the merged-rehearsal update, the full-relay update,
the bearer correction, the merged-suite update, its correction, the browser
verification update, and its metadata correction). The
`stale: 1` is RELIABILITY's pre-terminal session clock, not unfinished work. Do
**not** run `validate` at a repository root: it reports `0 events / 0 sessions /
valid: true` and proves nothing.

Then copy the staged `coordination/{sessions,summaries,events}` into
`reppiks490/icarus-owner-actions` on a branch and open its PR. No force push.

## A2. Authorize any merge — owner-only

- **DATA** `freebuff/4b0cdcfc958932111f212294` @ `7509fbe4`: 234 tests reproduced
  by this lead. The branch contains the reverted `6c377c33` as an ancestor;
  `main`'s tree is byte-identical to its pre-incident state, so a merge
  deliberately re-applies the repair. The scratch merge produced **10 conflict
  paths** (three modify/delete records and seven content conflicts), resolved
  DATA-side only in scratch. Owner PR + exact-head CI + explicit conflict and
  re-apply disclosure required.
- **RELIABILITY** `freebuff/4b49acd7fe3c1274dd3f3872` @ `05b5a4fd`: 22 tests
  reproduced. No reserved path edited. H1–H5 below remain decisions.
- **INTEGRATION** `freebuff/ec5684fd0f1022bdd8ab016d` @ `17c29054`: 42 tests
  reproduced; three-lane mirror validates. The combined scratch merge is not
  clean: it has the same 10 DATA conflict paths; the G3 code patch is ready (A3
  and `INTEGRATION_REHEARSAL.md`). Merge only after owner review of that conflict
  resolution, exact-head CI, and the widened test patch.

No automatic merge, no force push, no write to `main` from this chat. The lead
claims only `coordination/lead-20261201/**`; the pre-existing `test.yml` and
`README.md` edits are not part of that claim.

## A3. Reconcile the mirror before a combined merge — code and full relay-stage proven

Handoff dispositions are in `HANDOFF_MATRIX.md`. The current DATA `INDEX.json`
is single-session and its test asserts `listed == actual`; adding another lane
fails the index assertion. The scratch merged tree measured **233 passed / 1
failed** before G3; the only failure was
`test_index_lists_every_mirrored_record`. After the v2 index and index-test
union it measured **234 passed**. The full four-lane mirror (4 sessions, 27 events
before the appended relay event, 28 after) measured **3 failed / 3 passed**
before the relay widenings and **6 passed** after. The exact diff is `G3_TEST_WIDENING.patch`, generated from
`236f09f2..7add9c8e` (SHA-256 `755663fb…`).

1. Regenerate the index as v2:
   `python -m icarus_control.integration_audit index --mirror coordination/bus --out coordination/bus/INDEX.json`
   (scratch: 2 sessions, 13 events).
2. Widen the index assertion to union `sessions[].session_record`,
   `sessions[].summary_record` and `events[]`, and compare events in the index's
   timestamp order; this preserves order rather than weakening it to a set.
3. The full mirror found the remaining relay-only gaps: RELIABILITY's session
   omits the optional `publication_channel`/`canonical_bus` extras, the enum
   omits valid `PLAN`/`WAITING`, and `Bearer push-secret` is prose rather than a
   credential. The patch accepts optional session extras, includes both types,
   and uses a 12+ character bearer threshold; the full mirror then passes 6/6
   (4 sessions, 28 events).
   Apply the patch with the merge and rerun the suite on the relay tree.

The DATA lane owns `tests_engine/test_coordination_bus_records.py`; this lead did
not edit another lane's branch. Land the reconciliation with the merge PR and
keep the scratch conflict resolution out of any automatic merge.

## A4. Run the hosted exact-head CI — required for closure

This sandbox executed DATA/RELIABILITY/INTEGRATION focused suites, the scratch
merged-tree rehearsal, the non-browser merged engine suite (4,437 passed,
27 skipped, 0 failed), and a real-Chromium browser run (120 passed, 1 skipped,
3 failed of 124). The browser gate is **partial, not green**: dashboard 87/88
with a pre-existing failure that reproduces on clean `main`, plus order/timing
power failures that also reproduce on `main`. The GitHub `tests` workflow with
the browser job remains the closure authority; a local partial result is not a
substitute.

## A5. Decide H1 and the phone-ingress bounds — owner/lead

- H1: `.github/workflows/test.yml` has no workflow-level `permissions` and no
  timeout on `engine`/`engine-windows`; its Windows list also omits the four new
  reliability test files. RELIABILITY measured 45 minutes for `engine` and 40 for
  `engine-windows` as the bounds. The file is under an **active**
  `icarus2-20261020-federation-integration` reservation in `ACTIVE.md`; it is
  not paused. This lead did not edit it. Publish a `RELEASE` or mutual
  `coordination_mode: cooperate` before applying H1. Top-level `README.md` is
  likewise actively reserved by `codex-20261025-icarus-licensing`; the lead's
  pre-existing local edits to both files are withheld from this packet. See
  `OWNERSHIP_HANDOFF.md`.
- Phone bounds: the relay/gateway now close idle headers at 30s and cap in-flight
  requests at 32 with `503 + Retry-After`; Expo push fails closed on redirects
  and ambient proxies. If a legitimate tunnel needs more than 32 concurrent
  requests, raise `max_inflight` explicitly; do not remove the bound. No restart
  or pairing was performed.

H2–H5 remain owner decisions: bounded crash-loop policy, cancel-in-progress on
acceptance persistence, action SHA pinning, and an in-flight cap for the engine
server.

## A6. Keep external provider blockers external

Nine provider lanes have no credential in the Actions plane; `intrinio` presents
a credential and still fails authentication; vendor ToS review is outstanding;
Databento entitlement is `UNVERIFIED`. No key was sought or read, and no provider
was qualified by this campaign. A licence or credential decision is the owner's,
not a repository edit.

## A7. Do not read this as a restart or phone-pairing step

`coordination/START_HERE.md` still holds the phone-pairing stopping point and the
held full restart. No process was started, restarted or paired. The PC and phone
state is exactly as the owner left it.

## A8. Close only with four receipts — or decide explicitly

DATA, RELIABILITY and INTEGRATION are terminal; SCIENCE is absent. The campaign
is **3/4**, not green. Either SCIENCE publishes a valid v2 receipt, or the owner
decides explicitly to close without it. Silence is not completion.

## A9. Keep execution disabled — standing constraint

`execution_authorized=false`; `production_decision_authorized=false`; live broker
arming remains disabled. No strategy threshold, broker route, sizing rule,
Pine behaviour, execution gate or provider credential changed in this campaign.
