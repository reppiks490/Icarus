# Owner actions — nothing here is authorized by this packet

Each item needs the owner (or an explicitly authorized lead). This worker performed none of them. Rationale and evidence are in `INTEGRATION_PLAN.md`.

## A1. Relay the three lanes' records to the canonical bus — required

Two independent blockers, both verified:

1. **No write credential.** Anonymous push to `reppiks490/icarus-owner-actions` is refused from every workspace in this campaign. DATA and INTEGRATION mirror under `coordination/bus/`; RELIABILITY stages under `coordination/outbox/reliability-ultra-3-20261201/`.
2. **The canonical tree does not validate, so its maintenance workflow will reject any relay push.** The checked-out bus has 56 sessions / 420 events / 26 summaries, but `ACTIVE.md`, `index.json` and `collisions.json` are still the `2026-10-25T16:41:50Z` compilation. `validate` and `compile` abort on `coordination/events/2026/10/25/codex-20261025-icarus-licensing/20261025T164210Z-complete-licensing.json` — 11 `repos`, unqualified `paths`, empty `targets` — and 33 other legacy records lack required shape (events `009`–`014` of `icarus2-20261020-federation-integration` have no `schema_version`). The workflow validates the whole tree before `git push origin HEAD:main`, so the tree must be repaired or the relay scoped and validated against only the affected paths.

The relay commands below are measured and correct; the blocker is above them, not in them.

```bash
mkdir -p /tmp/bus-stage/coordination/{sessions,summaries,events/2026/12/01}
cp coordination/bus/sessions/*.json            /tmp/bus-stage/coordination/sessions/
cp coordination/bus/summaries/*.json           /tmp/bus-stage/coordination/summaries/
cp -r coordination/bus/events/2026/12/01/*     /tmp/bus-stage/coordination/events/2026/12/01/
cp <data-worktree>/coordination/bus/sessions/*.json   /tmp/bus-stage/coordination/sessions/
cp <data-worktree>/coordination/bus/summaries/*.json  /tmp/bus-stage/coordination/summaries/
cp <data-worktree>/coordination/bus/events/2026/12/*.json /tmp/bus-stage/coordination/events/2026/12/
cp <reliability-worktree>/coordination/outbox/reliability-ultra-3-20261201/session.json \
   /tmp/bus-stage/coordination/sessions/freebuff-20261201-reliability-ultra3.json
mkdir -p /tmp/bus-stage/coordination/events/2026/12/01/freebuff-20261201-reliability-ultra3
cp <reliability-worktree>/coordination/outbox/reliability-ultra-3-20261201/events/*.json \
   /tmp/bus-stage/coordination/events/2026/12/01/freebuff-20261201-reliability-ultra3/
cd /tmp/bus-stage && python -m coordination_fabric validate && python -m coordination_fabric compile
```

Measured result for exactly this staging: `{"events": 29, "sessions": 3, "summaries": 2, "valid": true}` and `active: 1, terminal: 2, collisions: 0`. The `active: 1` is RELIABILITY's post-`COMPLETE` handoffs, not unfinished work. The staging above is 29 events once this lane's pass-2 through pass-7 records are included.

**Do not run `validate` at a repository root** — it returns `0 events / 0 sessions / valid: true` and proves nothing (plan §3.1).

Then copy the staged tree into the canonical repository on a branch and open its PR.

## A2. Decide on merging the DATA and RELIABILITY branches — required

- DATA: `freebuff/4b0cdcfc958932111f212294` @ `7509fbe` ("Record licensing as a stance and scope the ledger"), four-plus passes on top of the reverted `6c377c33`.
- RELIABILITY: `freebuff/4b49acd7fe3c1274dd3f3872` @ `05b5a4fd`, including phone relay/gateway ingress bounds and push egress hardening.

Remote `main` is now `f4a239dc` = `368ca57f` + one catalog receipt; this branch merges into it cleanly (scratch worktree, zero conflicts), and neither lane's content is in it yet. `368ca57f`'s content is byte-identical to its pre-incident state (`f0c7b951…`), so merging DATA re-applies the repair deliberately. This worker reproduced DATA's 234 tests and RELIABILITY's records but did not review either as a merger. Let the GitHub `tests` workflow run on each PR head.

## A3. Reconcile the mirror before or with the merge — required, two commands

```bash
python -m icarus_control.integration_audit index --mirror coordination/bus --out coordination/bus/INDEX.json
```

Then apply the three widenings in plan §6. Measured on a scratch tree with all three lanes: **3 failed, 3 passed** before; **6 passed** after the v2 index, the union assertion, the two session keys, and a realistic bearer-token length. Without them the merged tree is red even though every record is valid. The test file belongs to the DATA lane and was not edited here.

## A4. Run the full suite where the browser ids can execute — required for closure

This sandbox executed 4,359 of 4,447 collected ids (`4,298 passed, 61 skipped, 0 failed, 111 subtests`). The other 88 are `tests_engine/test_workspace_dashboard_browser.py`, which needs Chromium/Playwright and stalls a capped run. Close that gap in CI, not with a skipped substitute.

## A5. Decide the phone-ingress bounds — owner/lead decision

RELIABILITY's handoff: the phone relay and mobile gateway now close idle connections at 30 s and refuse more than 32 in-flight requests with `503 + Retry-After`; Expo push no longer follows redirects or ambient proxies. Normal flows are unchanged. If the tunnel legitimately needs more than 32 concurrent requests, raise `max_inflight` explicitly rather than removing the bound; if an environment needs an outbound proxy for push, configure it deliberately because the client now fails closed.

## A6. Keep the external provider blockers external — no action beyond a decision

Unchanged: nine provider lanes have no credential in the Actions plane, `intrinio` presents a credential and still fails authentication, vendor terms-of-service review is outstanding, and Databento entitlement remains `UNVERIFIED`. No key was sought or read.

## A7. Keep execution disabled — standing constraint

`execution_authorized=false`. Live broker arming remains disabled. No strategy threshold, broker route, sizing rule, Pine behaviour, execution gate or provider credential changed.

## A8. Do not read this packet as a restart or phone-pairing step

`coordination/START_HERE.md` holds the phone-pairing stopping point and the held full restart. No lane in this campaign restarted a process or paired a phone; RELIABILITY changed ingress code and tested it without launching the runtime. The PC/phone state is exactly as the owner left it.

## A9. Close the campaign only when the receipts exist

SCIENCE has no branch and no record. DATA, RELIABILITY and INTEGRATION are terminal. Either SCIENCE publishes, or the owner explicitly decides to close without it — absence is not completion.
