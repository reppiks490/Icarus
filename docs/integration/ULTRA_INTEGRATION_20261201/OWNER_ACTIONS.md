# Owner actions — nothing here is authorized by this packet

Each item needs the owner (or an explicitly authorized lead). This worker performed none of them. Rationale and evidence are in `INTEGRATION_PLAN.md`.

## A1. Relay the lanes' records to the canonical bus — required

Two independent blockers, both verified:

1. **No write credential.** Anonymous push to `reppiks490/icarus-owner-actions` is refused from every workspace in this campaign. DATA and INTEGRATION mirror under `coordination/bus/`; RELIABILITY stages under `coordination/outbox/reliability-ultra-3-20261201/`; LEAD mirrors under `coordination/lead-20261201/bus/`.
2. **The canonical tree does not validate, so its maintenance workflow will reject any relay push.** The checked-out bus has 56 sessions / 420 events / 26 summaries, but `ACTIVE.md`, `index.json` and `collisions.json` are still the `2026-10-25T16:41:50Z` compilation. `validate` and `compile` abort on `coordination/events/2026/10/25/codex-20261025-icarus-licensing/20261025T164210Z-complete-licensing.json` — 11 `repos`, unqualified `paths`, empty `targets` — and 33 other legacy records lack required shape (events `009`–`014` of `icarus2-20261020-federation-integration` have no `schema_version`). Of the 420 event files, 402 carry a parseable `at_utc`; 18 do not. Recomputed from the immutable events, **33 sessions are non-terminal** (the compiled view says 26) and **99 distinct targets are held by more than one non-terminal session** (the compiled view says 0). TALOS's independent pass measured 34 / 100; the gap is consistent with the 18 undated legacy events. The workflow validates the whole tree before `git push origin HEAD:main`, so the tree must be repaired or the relay scoped and validated against only the affected paths.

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
cp coordination/lead-20261201/bus/sessions/*.json /tmp/bus-stage/coordination/sessions/
mkdir -p /tmp/bus-stage/coordination/events/2026/12/01/freebuff-20261201-lead-1
cp coordination/lead-20261201/bus/events/2026/12/01/freebuff-20261201-lead-1/*.json \
   /tmp/bus-stage/coordination/events/2026/12/01/freebuff-20261201-lead-1/
cd /tmp/bus-stage && python -m coordination_fabric validate && python -m coordination_fabric compile
```

Measured at the `2026-12-02T04:02:49Z` snapshot: **44 events, 3 sessions, 2 summaries, valid**; compile `active: 1, terminal: 2, stale: 0, collisions: 0`. Adding the LEAD lane gives **56 / 4 / 2**, `active: 2, terminal: 2, stale: 1, collisions: 0` (the LEAD lane's last event is `2026-12-01T23:50Z`, past its four-hour window). DATA's pass-5 `COMPLETE` is latest, so DATA is terminal; RELIABILITY's post-`COMPLETE` `UPDATE` is dated `04:30Z` (future-dated against the snapshot) and keeps it active in the fabric, while role receipts call it terminal because no `CLAIM`/`PLAN` reopened it. The fabric has no "complete plus later record" state.

**Do not run `validate` at a repository root** — it returns `0 events / 0 sessions / valid: true` and proves nothing (plan §3.1). Run it from the bus checkout with `--root` and `PYTHONPATH` set, or from the stage with the module available.

Then copy the staged tree into the canonical repository on a branch and open its PR. No force push.

## A2. Decide on merging the DATA and RELIABILITY branches — required

- **DATA** `freebuff/4b0cdcfc958932111f212294` @ `47c1ab68` ("Reconcile collection receipts with catalog provenance"): **selected 218/218 reproduced after the Windows path assertion is normalized**; the full 259-test lane set was not rerun. **10 conflict paths** against `f4a239dc` re-verified (3 modify/delete, 7 content). The branch contains the reverted `6c377c33` as an ancestor; `main`'s tree is byte-identical to its pre-incident state, so a merge deliberately re-applies the repair. Owner PR + exact-head CI + explicit conflict and re-apply disclosure required.
- **RELIABILITY** `freebuff/4b49acd7fe3c1274dd3f3872` @ `6cd1a777`: **95 selected tests passed** on the 11-file set, with one documented 94/1 `ConnectionAbortedError` flake (isolated 3/3, second full 95). The earlier four-file 29 at `fb01bbf5` is historical. **Do not merge until the `127.*` loopback guard is fixed**: `127.evil.example` and `127.0.0.999` are still accepted. The parallel wave reports 16 findings repaired and 103 new tests; only the selected set was run here. No reserved path edited. H1–H4 remain decisions; H5 is closed.
- **INTEGRATION** this branch tip after the pass-12 lineage and gate fixes plus the refs tests: **70 tests reproduced** (66 pass-12, plus 4 `refs` tests including the lane-aggregate guard; 63 at `28281d90`, 62 at `6dacaeef`, code head `3309f284`); three-lane mirror validates; report exits 0. The lead's packet pins this lane at `17c29054` with 42 tests, which is stale; re-read the current head before any combined merge.

No automatic merge, no force push, no write to `main` from this chat. The DATA lane owns `tests_engine/test_coordination_bus_records.py`; the INTEGRATION lane owns `icarus_control/integration_audit/` and its two test files.

## A3. Reconcile the mirror before or with the merge — required, two commands

```bash
python -m icarus_control.integration_audit index --mirror coordination/bus --out coordination/bus/INDEX.json
```

Then apply the three widenings in plan §6. Measured on a scratch tree with all three lanes: **3 failed, 3 passed** before; **6 passed** after the v2 index, the union assertion, the two session keys, and a realistic bearer-token length. Without them the merged tree is red even though every record is valid. DATA's `INDEX.json` is still `icarus-coordination-index-v1` (12 events); the generator emits v2 with `sessions[]`, `summary_record` and `handoff_digest`.

## A4. Run the full suite where the browser ids can execute — required for closure

This sandbox executed 4,359 of 4,447 collected ids (`4,298 passed, 61 skipped, 0 failed, 111 subtests`). The other 88 are `tests_engine/test_workspace_dashboard_browser.py`, which needs Chromium/Playwright and stalls a capped run. The LEAD lane reports a scratch non-browser merged suite of **4,437 passed / 27 skipped / 0 failed of 4,464** and a partial real-Chromium run of **120 passed / 1 skipped / 3 failed of 124**; neither was reproduced here. The GitHub `tests` workflow with its browser job remains the closure authority. Close the gap in CI, not with a skipped substitute.

## A5. Decide the phone-ingress bounds — owner/lead decision

RELIABILITY's handoff: the phone relay and mobile gateway now close idle connections at 30 s and refuse more than 32 in-flight requests with `503 + Retry-After`; Expo push no longer follows redirects or ambient proxies. Normal flows are unchanged. If the tunnel legitimately needs more than 32 concurrent requests, raise `max_inflight` explicitly rather than removing the bound; if an environment needs an outbound proxy for push, configure it deliberately because the client now fails closed. The lane's parallel wave closes H5 (engine in-flight cap) and asks the lead to release the `test.yml` reservation for H1; H2–H4 (crash-loop policy, cancel-in-progress, SHA pinning) remain decisions.

## A6. Keep the external provider blockers external — no action beyond a decision

Unchanged: nine provider lanes have no credential in the Actions plane, `intrinio` presents a credential and still fails authentication, vendor terms-of-service review is outstanding, and Databento entitlement remains `UNVERIFIED`. DATA's pass 5 adds two narrower residuals: catalog provenance is partial (4 of 11 providers, and the declared source files are not committed, so `provenance_verified` is empty; an operator-supplied `provenance_dir` can verify them offline) and two malformed Quiver catalog operations are quarantined. No key was sought or read.

## A7. Keep execution disabled — standing constraint

`execution_authorized=false`. Live broker arming remains disabled. No strategy threshold, broker route, sizing rule, Pine behaviour, execution gate or provider credential changed.

## A8. Do not read this packet as a restart or phone-pairing step

`coordination/START_HERE.md` holds the phone-pairing stopping point and the held full restart. No lane in this campaign restarted a process or paired a phone; RELIABILITY changed ingress code and tested it without launching the runtime. The PC/phone state is exactly as the owner left it.

## A9. Close the campaign only when the receipts exist

SCIENCE has no branch and no record. DATA, RELIABILITY and INTEGRATION are terminal. Either SCIENCE publishes, or the owner explicitly decides to close without it — absence is not completion.

## A10. Decide the 2026-12-01 DATA revert — owner decision

`main` advanced to `6c377c33` (the DATA repair) and was reverted **34 seconds later** by `368ca57f`, by the same author, with no reason recorded. The DATA branch `d1f56d0e` descends from `6c377c33`, not from the revert, and continued the work at 18:35:57Z — so this moved the repair off `main` rather than rejecting it. Independently measured: `368ca57f^{tree} == c9bf2c4e^{tree}` (content byte-identical to the pre-repair state apart from a CI catalog receipt), and re-applying only the reverted hunks to `f4a239dc` passes **167/167**. The DATA branch at `47c1ab68` is now the fuller path at **259/259**, but it merges into `f4a239dc` with **10 conflict paths**. The owner must either merge DATA deliberately (with the re-apply and conflict disclosure) or explicitly keep the revert. This packet does neither.

## A11. Two lanes appeared after the campaign started — read, then decide


- **LEAD** `freebuff/fefde241e0f154e517d815bf` @ `31d01091`: a 63-file review/rehearsal packet and a 12-event open session, waiting on A1/A2. Its INTEGRATION pin (`17c29054`, 42 tests) is stale; the current packet has 70 tests. Its merged-suite and browser receipts are scratch evidence, not merge authority.
- **TALOS** `freebuff/5c9b5e4115b40807a0a3b8c9` audited at `e6a79f5e`; head moved to `dd267ba9` during the pass. Four coordination-only commits (greeting, UMBRA help, bus health, OMNIGENESIS E2E), no session or summary, and one outbox `HANDOFF` dated `2026-12-02T09:00:00Z` — future-dated against this packet's clock, so it is not a terminal record. Its claims were independently verified: DATA resurrection 167, UMBRA 28/6/3 without torch, bus recomputation 33/99, OMNIGENESIS recovery 15/15 at `4753484`. It asks for one bounded lane; that is a lead/owner decision, and nothing here grants it.

## A12. Treat the pins as a snapshot, not a promise

`HEADS.json` records the external heads and the exact `04:02:49Z` observation they came from. DATA moved five times and RELIABILITY twice during this campaign; every count was true at its own head. Re-run `git ls-remote` and compare before acting on A2, and re-check any merge SHA rather than copying one from this packet. The record also flags the two future-dated lane events: TALOS's `09:00Z` handoff and RELIABILITY's `04:30Z` update.

## A13. Decide whether the operator runtime advances beyond `a21507b8` — owner decision

`README.md` and `START_HERE.md` still pin the paper release to `a21507b8` (2026-10-25). Through `3b5eb8b`, **1,490 commits** and **2,902 added files** have landed; 1,444 of those commits are provider receipts, the root docs were last touched 48 minutes after the pin (`344d06a7`) and not since, and the repository has **zero tags**. Two choices are defensible: keep `a21507b8` as the operator runtime and treat `HEAD` as research, or cut a new paper release from a tested SHA and tag it. Until this is decided, do not describe `HEAD` as the running release or use a research-head test as evidence that the owner's PC was updated. If future releases are intended, annotated tags would remove the prose-SHA ambiguity that made this drift invisible; `HISTORY.md` §4.1 records the gap.

## A14. Decide whether to merge, port or archive the four unmerged lanes — owner decision

At the `05:32:05Z` ref snapshot, 85 commits are outside local HEAD. The four lane tips are not ancestors: LEAD `31d01091` (+20 commits, 28 coordination files), DATA `47c1ab68` (+13, 30 files/6 engine), RELIABILITY `6cd1a777` (+15, 114 files/42 engine/25 tests/16 workflows) and SCIENCE `0b42dcaf` (+32, 57 files/17 engine). Together the lanes carry **80 commits and 229 path-instances across 225 unique paths (+14,743/−493 by path-instance; +14,694/−483 deduplicated)**. The 44-event receipt covers INTEGRATION 26 + DATA 12 + RELIABILITY 6; LEAD and SCIENCE are absent, and SCIENCE never published a summary, so HEAD's 70-test packet does not exercise most of this work. Lane-level dispositions are in `LANES.md` and `HISTORY.md` §9. Five cloud-landing commits add one 86-file desktop snapshot (`39c256ad`, including a desktop ZIP and alternate docs) and four empty markers; do not merge the snapshot as source. Decide per lane: merge/port with its own verification, or archive it explicitly. Do not describe HEAD as the union of project work. `HISTORY.md` §8 and handoff L10 carry the detail.
