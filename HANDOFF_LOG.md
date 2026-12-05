# Handoff log

## 2026-09-22 19:47Z — Grok (xAI)
Read-only Schwab poller in icarus_plant/schwab.py. POST /orders forbidden.
Owner logs in locally every ~7 days. Astra/Opus do not get the token.

## 2026-09-24 — GPT-5.6 Sol

Externalized ICARUS subsystem-rotation and control-plane work to:
- `docs/icarus-control-plane/README.md`
- `docs/icarus-control-plane/SUBSYSTEM_ROTATION_FINDINGS.md`
- `docs/icarus-control-plane/UNIFIED_CYCLE_RUNBOOK.md`
- `docs/icarus-control-plane/HANDOFF_STATE.json`
- `docs/superpowers/plans/2026-09-24-icarus-control-plane-handoff.md`

No engine/strategy/execution code changed. Findings remain revision-pinned and must be reproduced before implementation. The old disconnected scheduled S1-S5 orchestration was diagnosed as lacking durable same-cycle handoff state; the replacement design is one unified sequential control cycle. `execution_authorized=false`.


## 2026-09-24 — GPT-5.6 Sol control-plane runtime

Implemented on `chatgpt/icarus-control-plane-runtime-20260924`:
- dependency-free `icarus_control` canonicalizer/validator/CLI
- versioned `icarus-control-v1` and `icarus-pipeline-v1` contracts
- adversarial receipt/chain tests
- separate evidence-branch storage rule to prevent self-induced snapshot drift
- CI command repair for global `icarus-plant --root` option ordering

Verification status at this log entry: implementation committed, fresh branch CI still required. No strategy/Pulse/broker/trainer logic changed. `execution_authorized=false`.


### Fresh verification evidence

GitHub Actions run `36064742770` on PR #18 completed green on Linux and Windows after the Windows UTF-8 console repair:
- Linux: full `tests_engine`, `icarus-control --help`, plant setup, engine doctor
- Windows: focused plant/bars/doctor tests and plant setup

A later AEGIS matrix/documentation commit means final technical acceptance still requires CI on the final branch head. No merge/deploy/trade authority is implied.


### Authority-graph hardening after first green CI

Before final acceptance, the verifier was extended so:
- claim states are explicit and stage maturity ceilings remain enforced,
- missing/broken/rejected prerequisites and dependency cycles block promotion,
- material OPEN conflicts block promotion,
- RESOLVED/SUPERSEDED conflicts require an explicit reason,
- evidence IDs are collapsed across stages only when content-identical,
- missing lineage parents, lineage cycles, and duplicate-inflated independent origins fail closed,
- structural prerequisites cannot override an S5-reported semantic blocker.

Fresh CI is required again on this expanded head.
## 2026-09-24 — ChatGPT ICARUS empirical/architecture loop
Created a structured research-loop integration corpus on branch
`icarus-loop-integration-2026-09-24`, anchored to main revision
`007e70189945b8e112904cf92b2b1a12e43792d6`.

Canonical entry point: `ICARUS_LOOP_INDEX.md`.

This handoff contains S3 empirical-edge status, attempt accounting, direct repo audits,
provider capability state, S4 point-in-time curve architecture, the implementation plan,
architectural rulings, and the inbox protocol for the remaining loops.

No strategy/runtime code was changed by this handoff.
`execution_authorized=false`.

## 2026-09-27 — Opus: trainer event features as-of the bar (P0 causal repair)
Branch `opus/causal-event-asof`, based on main `f71acde`.

`attach_labels` built `fomc`/`any_macro` from `event_features`, whose window reaches 20h past the
bar, so training rows saw FOMC prints before they happened (SPEC.md: `ts_event <= ts_bar` only).
Trainer rows now use `event_features_asof` (`ts - 6h <= e.ts <= ts`); `attach_labels` takes an
injectable `events=` list. The broad window stays for post-hoc audit/candidate/loser notes only.
`train_file` skip exits now carry `execution_authorized: False`.

Tests: `tests_engine` 531 passed, 2 deselected. The deselected `test_bars.py` ingest tests fail
on main and write into the real checkout's `history/NQ_1m.csv` (the CLI ignores the test's chdir).
Before Slot 2: `audit/run.py::score_pair` `macro_agree` still uses the 20h-ahead window.
`execution_authorized=false`.

## 2026-09-27 — Opus: XGB Slot 1 (frozen spec), holdout ledger, fail-closed qualification
Branch `opus/xgb-slot1` (on top of `opus/causal-event-asof`).

- `trainers/xgb_slot.py`: spec params 1:1, validation-only early stopping, booster sliced to best+1,
  terminal holdout scored once raw vs Slot 0 logit and a null base rate on the same rows
  (`incremental_value_status` PASS only if both are beaten). Isotonic (PAVA, `trainers/calibrate.py`)
  fitted afterwards on the holdout, stored `PENDING_FORWARD`, no holdout metric claimed for it.
- `trainers/ledger.py`: SQLite holdout ledger (`run/trainers/holdout_ledger.sqlite3`). Claim before
  scoring; a different study on an overlapping interval is blocked before training; unreadable = fail closed.
- `trainers/qualify.py`: `VALID_RAW_CHALLENGER` only if the execution rows replay the artifact (reloaded
  booster, re-scored holdout, recomputed baselines, ledger-confirmed claim). The audit's `swap_recommend`
  no longer trusts a file that merely exists.
- CLI: `python -m icarus_engine.trainers --slot xgb`, `python -m icarus_engine.audit --family`.
- No real data was trained: running it consumes that file's holdout in the ledger by design.
`execution_authorized=false`.

## 2026-09-27 — Opus: fixes from the final review of PRs #30-#36
Branch `opus/review-fixes`. Blockers: (1) TradingView range/renko/tick exports stamp bars at the minute floor
plus a millisecond counter; the strict-lead audit read such a bar as closed when its successor's stamp passed,
which let a bar still forming inside the predicted execution minute count as a lead (NQ range vs NQ 1m: 0.627
spurious agreement). Floored stamps are now inferred (or declared: audit `--cand-family range`) and a bar counts
as closed only after its successor's whole stamped minute. (2) Validators trusted whichever ledger an artifact
named and the default ledger was cwd-relative; the canonical ledger is now `$ICARUS_LEDGER`, else
`~/.icarus/holdout_ledger.sqlite3`, and validators trust only it (the study's 23 claims were copied there).
Also: the DATA gate drops every export's last row (may still be forming); VALID states need one-sided
significance at 0.05 against both baselines (Newey-West); empty/refused inputs block with a nonzero exit; every
early POST rejection drains the body; +HHMM offsets parse on Python 3.10; shared artifact/metrics modules.
`execution_authorized=false`.

## 2026-12-03 — Codebuff: integration audit + parallel bridge/feed/workspace hardening

Branch `freebuff/icarus-integration-cross-agent-handoff`, campaign evidence `b3d9c5e9` (code through
`171d4edd`; first documentation commit `3bff493a`). Read the complete Codex-facing record:
[docs/agent-handoffs/CODEBUFF_TO_CODEX_20261203.md](docs/agent-handoffs/CODEBUFF_TO_CODEX_20261203.md)
and machine-readable [coordination/CODEX_HANDOFF_20261203.json](coordination/CODEX_HANDOFF_20261203.json).

**Gap-expansion continuation (2026-12-03):** closed the direct-construction branch of ICARUS-RISK-001 in the
dispatcher, closed the phone relay's encoded-path ambiguity while preserving safe encoded IDs, and replaced a
test-only power isolation workaround with a bounded retry of the exact pre-admission workspace-busy 409. The
new browser regression refuses the first power request and verifies the retry; a second proves a
revision-changed 409 is not retried and five busy receipts stop with the error visible. Focused evidence:
bridge execution safety 38 passed, phone 51 passed, power unit 39 passed, power browser 2 passed, target plus
preceding workspace test 2 passed, brain inventory selection 18 passed. A no-`maxfail` pre-change baseline completed with 4434 passed, 157
skipped, 12 failed, 113 subtests in 6445.18s; it started before these fixes and concurrent full-suite runs, so it
is not a green claim. Power tests now pass in the order that previously failed. A clean post-change full run at
`0c452653` with the installed `tzdata` completed **4461 passed, 157 skipped, 2 failed, 113 subtests** in
4107.92s: the native blocked-receipt test failed under load but passes 1/1 alone, and the Windows symlink test
cannot create its fixture (`WinError 1314`). `execution_authorized=false`; no push, merge, live arming, provider
call, credential read, or runtime restart. Verified gap-expansion commit: `2d51b1b0`.

Delivered the read-only integration audit package and campaign packet, bridge stop/bracket protection
hardening, session-aware feeds and event/trainer evidence replay, and scoped workspace admission retry.
Focused verification: 70 audit/refs tests, 155 bridge/feed/event/client tests, 225 combined, and 196
trainer/audit tests pass. The maxfail-limited full suite at `49a9e34f` reported **4292 passed, 157 skipped,
5 failed, 113 subtests** before stopping; later tests were unexecuted. The stale Yahoo fixture was fixed
afterward and passes, while two Python 3.10 timezone failures and two order-dependent power-browser
failures remain. The local integration `report` exits 0 after matching same-owner cooperation updates
(32 events, lifetime CLEAR); `validate` alone is not the gate. Historical (superseded): the full suite was not rerun at the final head at that time; see the 2026-12-04 full-suite verification entry below. Canonical coordination
and Engine repositories were unreachable, so records are `LOCAL_MIRROR_ONLY`. No push, merge, live arming,
credential read, provider call, or runtime restart. `execution_authorized=false`.

## 2026-12-03 10:11Z — Codebuff: connection restored and native test stabilized

Freebuff reached `NQMoney_Machine`; the owner engine at `127.0.0.1:8791` (PID `14132`) was healthy and warm
with 35 assets, and the mobile gateway at `127.0.0.1:8792` (PID `18740`) returned `ok=true`,
`upstream_ok=true`, API v1, with `execution_mutations=false`. GitHub CLI was authenticated as `reppiks490`.
The canonical bus at `7dae9411` validated
(452 events / 68 sessions / 32 summaries), Engine `23c62067` was readable (55 manifest sources; health 34 OK /
37 FAILING / 6 BLOCKED / 3 DEGRADED / 6 STALE at 08:26Z; `execution_authorized=false`), and `origin/main` was
fetched at `fce20348`. This branch is 47 ahead / 317 behind; nothing was rebased, merged, or pushed.
`coordination/owner_status.json` records live arming off; `coordination/START_HERE.md` records
`WAITING_OWNER_PC_MOBILE_PAIRING` and `FULL_RESTART_HELD`. Another Freebuff session's
10:00Z canonical `COMPLETE` (`d7498c23`) belongs to a separate branch.

The initial stabilization pinned only the blocked-receipt starvation test to the validator's public 5-second
maximum; the separate timeout contract was unchanged. `test_native_validation.py` passed 17/17 in 53.89s,
and the repaired case passed 3/3 isolated runs (6.04s, 4.73s, 6.74s). The prior complete-suite record
(4461 passed / 157 skipped / 2 failed) remains not green, and the Windows symlink fixture remains unproven on
this host. No full-suite rerun, provider call, credential read, live arming, or restart.

## 2026-12-04 — Codebuff: native helper hardened and evidence revalidated

A fresh re-read found the same load sensitivity in other real-worker cases: one full-file run failed two
default-window tests (2 failed, 15 passed in 111.79s), while the failed pair passed together in 7.23s. The
shared test helper now sets `worker_timeout=5` for every real-worker case; the separate timeout test still
overrides to `.00001`, and the production default remains 2.0. Three consecutive full-file runs after the
helper change passed 17/17 (46.46s, 46.15s, 45.34s).

Revalidated at the same uncommitted diff: handoff JSON parses, `git diff --check` is clean, canonical ACTIVE
at `7dae9411` is 3 current / 33 stale / 36 non-terminal / 0 collisions, canonical validation is 452 events /
68 sessions / 32 summaries / `valid=true`, and Engine `23c62067` has 55 manifest sources with health 34 OK /
37 FAILING / 6 BLOCKED / 3 DEGRADED / 6 STALE and `execution_authorized=false`. The 10:11Z runtime
observations remain historical; the engine listener was down on re-read and is not claimed current. No push,
merge, provider call, credential read, live arming, or restart.

## 2026-12-04 — Codebuff: whole-system resilience and census pass

The load/tz failures that blocked whole-suite certification were repaired at their causes, and the offline
doctor now certifies the canonical fabric:

- `icarus_engine/ascendancy/native_validation.py` bounds the git source check separately (3s) and starts
  the worker's full `worker_timeout` after it; `close()` joins the combined window and the synchronous
  admin request processes one candidate, so a bounded control client cannot outlive a four-candidate
  batch. The server passes the contract maximum (5s); the worker alone measured 1.81–1.98s, so the old
  shared 2.0s window turned valid contracts inconclusive under load.
- `tests_engine/test_workspace_jobs.py` uses shared 10s settle / 30s hold windows for the independence
  proofs instead of 0.5s/2s/3s sub-second budgets.
- `tests_engine/test_restart_defaults.py` gives the deliberate `-S` Python 3.10 rehearsal the installed
  `tzdata` path; both actions pass on the actual 3.10 interpreter.
- `icarus-engine doctor` gains an offline census of the 52-subsystem / 5-agent registry, a stable
  SHA-256 over both, and the 7 shipped package surfaces.

Focused verification: native validator file 19 passed in 68.93s at this diff; the repaired server native
case also passed three repeated isolated runs (6.04s, 4.73s, 6.74s); workspace jobs file 45 passed;
restart rehearsal 2 passed; doctor 10 passed. Under peak host contention a separate 177s native full-file run of the earlier 18-test file
produced 16/18, with two worker-timeout tests recording INCONCLUSIVE at the public 5s ceiling; the pair
passed immediately on retry (9.66s) and the file then passed 18/18. The validator now derives a fresh
attempt identity only for a transient worker timeout with a valid local source, and the background
lifecycle and blocked-receipt recovery tests retry one load-induced INCONCLUSIVE and assert eventual PASS;
a deterministic regression forces one timeout, restores a full worker window, and asserts a second run
reaches SMOKE_NULLS. The separate timeout-contract test still owns the timeout behavior. The tail slice
from `test_workspace_intelligence_panels.py` onward then ran 293 passed / 1 skipped / 2 failed in
19:48; the sampler failure used that process's pre-fix three-second window (now 60s), and the remaining
failure is the known Windows symlink-privilege fixture (`WinError 1314`), which is unverified, not
passing. The earlier no-maxfail full run was killed externally at 93% before pytest printed a summary,
so its 48 unsummarized FAILED/ERROR lines are not counted as code failures. No merge, provider call,
credential read, live arming, restart, or `execution_authorized` change; the owner later authorized
committing and pushing this branch.

Follow-up (2026-12-04, owner-authorized): commit `6f2607ea` was pushed non-force to
`origin/freebuff/icarus-integration-cross-agent-handoff` (`e5ef4b9f..6f2607ea`), and the remote ref
matched local HEAD at that push. The canonical bus is not writable from this workspace, so a `LOCAL_MIRROR_ONLY`
`COMPLETE` record is published under `coordination/bus/`. The mirror report lists DATA, SCIENCE, and
RELIABILITY as ABSENT; absence is not completion. No merge to `main`, provider call, credential
read, live arming, restart, or `execution_authorized` change.

Attempt-identity follow-up (2026-12-04): the first retry implementation was dead because the
deterministic `run_id` made `_claim` refuse the second attempt. `_next_attempt` now adds the prior run
count only when the latest receipt is a `TimeoutExpired`/`OSError` with both local source flags true;
deterministic source/observation inconclusives keep the original identity and are not retried. The fix
was pushed as `7e1dae47` (`97f8e9ab..7e1dae47`); the metadata commit publishing this record followed,
so resolve the current branch tip with `git rev-parse HEAD`. The forced-timeout regression covers the
second run, and the native file passes
19/19. No authority change.

Codex handoff (2026-12-04): [docs/agent-handoffs/CODEBUFF_TO_CODEX_20261204.md](docs/agent-handoffs/CODEBUFF_TO_CODEX_20261204.md)
and machine-readable [coordination/CODEX_HANDOFF_20261204.json](coordination/CODEX_HANDOFF_20261204.json)
record the whole-system pass, the attempt-identity fix, exact verification, limits, and the stopping point.

Full-suite verification (2026-12-04): at the then-pushed documentation head `f15b8d7f`, the repository suite ran
end-to-end without `--maxfail`:
`TZ=UTC python -m pytest tests_engine tests -q -o addopts="" -p no:cacheprovider -rEf --durations=20 --continue-on-collection-errors`.
Result: **4,559 passed / 170 skipped / 113 subtests passed / 3 failed** in 7,420.20s (2:03:40), exit 1.
Failures: an intermittent/timing-sensitive dashboard browser deadline timeout (4/4 isolated passes
here; independent 1/5 failures; later audit pass in 83.24s), the environment-only Windows symlink
fixture (`WinError 1314`), and an unresolved Yahoo pacing failure (4/10 isolated failures,
15ms/0.0ms minimum gaps; later audit 5/5 passes). A 2,227s `test_workspace_api.py`
teardown is a test-isolation outlier. None of the failure files changed between `bc667676` and `HEAD`.
Environment: Python 3.11.9 (CI primary), pytest 9.2.0, Node 26.13.0, `TZ=UTC`, Chromium; not the
Python 3.10 restart target, and mobile/npm CI was not run. The handoff Markdown/JSON and local summary
now carry the receipt. The pushed tip at the final audit, `4834e50f`, differs from `f15b8d7f` only in
documentation/metadata (this log, the two coordination JSON files, and the handoff Markdown), so the
tested code and test tree is unchanged. `execution_authorized=false`; no merge.

Pacing and deadline determinism (2026-12-05): closed the two non-environmental failures recorded above
without weakening either assertion. `icarus_engine/feeds/yahoo.py` now enters `urlopen` under the shared
client's request lock and times the next slot from the previous call's return, a provable lower bound on
the actual start; the unchanged acceptance test passed 30/30 unloaded and 40/40 under eight CPU hogs,
against a pre-fix 1/20 failure at a 15ms gap and a 1/19 failure at 16ms for the discarded pre-call-stamp
revision. A new regression requires two response bodies to be in flight at once, proving the pace lock
ends when `urlopen` returns. `tests_engine/test_workspace_dashboard_browser.py` now runs with periodic
work paused (the page's own 8s `refreshCharts()` pass could supersede the held request, so the deadline
message could be rendered by a request the test did not start), re-arms status polling at 1s, starts the
held NQ chart directly, and bounds the observed issuance-to-message latency to 15s around the real 10s
client deadline instead of waiting 14s from a batch: measured 10.06s unloaded and 10.14-10.20s under
eight hogs, with 4/4 unloaded and 3/3 loaded passes and the original assertions intact. Focused: 11 Yahoo
tests, 48 adjacent history/market tests, `py_compile` clean, local bus VALID with conflicts CLEAR.
`execution_authorized=false`; no merge, no push to `main`, no live arming, gate bypass, provider call,
credential read, or restart. This entry supersedes the earlier unresolved classification of both failures.

Addendum (2026-12-05T10:47Z): the final revision unifies the paced and bypassed `urlopen` paths behind
one nullcontext-guarded call site, documents the stall cost of holding the pacing lock, and adds a
zero-interval bypass regression; the pacing file then passed 20/20 unloaded and 20/20 under eight CPU
hogs (12 Yahoo tests total). The COMPLETE record and summary were corrected to the shipped design, file
list, counts and timestamps.
