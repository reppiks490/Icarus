# Icarus lineage — `312ff258` to `3b5eb8b`

Scope: the **HEAD ancestry** of `reppiks490/Icarus` in this worktree, measured at `3b5eb8b`,
2026-09-20T07:54:55Z to 2026-12-02T04:41:04Z — **4,828 commits across 72 days 20 hours**. This is
not `git rev-list --all`: at **2026-12-02T05:32:05Z** that saw **4,921**. At that snapshot, local
HEAD was **4,836**; §8 snapshots the **85** commits outside that HEAD
(80 lane + 5 cloud). The lineage counts remain measured at `3b5eb8b`; the ref snapshot is a separate
clock. This is a quantitative and commit-level lineage, not a line-by-line review of 4.8k commits and
not an audit of the Engine repository. Every structural count below is reproduced by §7; era and provider splits are recorded, not
independently regenerated, in `HISTORY.json`.

`reppiks490/Icarus-engine` is **not reachable from this worktree** (no remote configured; anonymous
`git ls-remote` failed), and the canonical coordination-bus clone is no longer present. Engine-side
and full-bus claims in the integration packet therefore remain as previously recorded, not re-read here.

## 1. The origin: 2026-09-20

`312ff258` — **“Astra: Icarus engine, tests, bridge”**, author `david smith`, 07:54:55Z:

- **164 files, 29,899 insertions.** 83 of the files were committed `__pycache__` bytecode; the second
  commit (`df89e8ba`, “hygiene”) removed all 83 and added the first `README.md`, CI and data notes.
- **81 non-bytecode files**: 46 engine, 21 test and 14 bridge files. The other 83 tracked files were
  bytecode blobs (35 engine, 35 test, 13 bridge). There was no `README.md`, no `AGENTS.md`, no
  federation, no coordination bus, no mobile, no Plant and no `automation_intelligence`.
- It was already two things: a **paper/research engine** (`activation`, `advisory`, `backtest`,
  `emulator`, `research`, `parity`, Pine emulation, a dashboard) and a **TradingView-alert bridge** to
  Alpaca paper plus an internal shadow broker (`icarus_bridge/brokers/{alpaca,shadow}.py`), with a
  webhook, journal, preview, MCP server and dashboard.
- **The execution boundary is original, not a later retrofit.** `execution_authorized: false` appears in
  six engine modules in the first commit (`activation`, `advisory`, `market_sources`, `research`,
  `research_service`, `server`), with tests asserting it. The next day added the “Go-live integrity panel
  (paper ≠ broker)” (`d522a9f9`, PR #13); “Live execution is disabled” appears in operator docs from
  `6f64a07f` (2026-10-18). Nothing in the lineage weakens that boundary.
- The second commit’s README fixed the identity in one line: **“Two brains. They do not share a tape.”**
  It documented that a TradingView CME subscription does not stream into the Python engine, that the
  Alpaca QQQ mapping is an equity proxy rather than a futures fill, and that scraping or inventing ticks
  is out of scope. That legal/data distinction is the ancestor of the federation rules.

**Survival:** 75 of the 81 non-bytecode origin files (92.6%) still exist at the same path, including
**all 14 bridge source files** and **every origin test file**. The six origin paths that died are five
`.bak` snapshots (`cli_v1.py.bak`, two dashboards, two runtimes) and `icarus_engine/contracts.py`; all
83 bytecode blobs are gone.

## 2. Eras

Counts are commits by author date; file counts are the tree at the end of each era.

| Era | Dates | Commits | Files at end | Dominant author(s) | Defining births |
|---|---|---:|---:|---|---|
| **E1. Paper plant** | Sep 20–23 | 74 | 195 | owner 73/74 | engine, bridge, shadow broker, Plant, GOAL/SPEC freeze |
| **E2. Research corpus** | Sep 24–30 | 289 | 435 | owner 289 | `icarus_control`, `coordination/`, `docs/icarus/`, `integration/`, first PR merge `5aa114f9` (#29) |
| **E3. APEX & automation** | Oct 1–14 | 1,850 | 1,593 | owner 1,491; bot 343 | `automation_intelligence` (`566316bc`), APEX Omega (`1281942d`), `icarus_futures` (`7f78a54c`), first bot federation receipt `d3895221` (Oct 3) |
| **E4. Federation & recovery** | Oct 15–24 | 1,022 | 3,252 | bot 648; David 165 | mandatory `AGENTS.md` (`64a1448e`), `GITHUB_NATIVE_DATA_FEDERATION.md` (`a832656a`), live-disabled firm policy (`6f64a07f`), `docs/recovery` (`bf582b8e`) |
| **E5. Release freeze** | Oct 25–31 | 436 | 3,830 | bot 368; David 45 | mobile observer `a21507b8` (#481), operator docs last touched `344d06a7`, last merge `5a6adddd` |
| **E6. Automated winter** | Nov 1–30 | 1,131 | 6,017 | github-actions **1,130/1,131** | provider collection and MCP receipts only; one human commit `7b7d3749` (Market Nocturne checkpoint) |
| **E7. Integration campaign** | Dec 1–2 | 26 | 6,085 | Buffy 14; bot 11; owner 1 | DATA repair/revert, five-lane audit, twelve-pass integration packet |

October 1 alone contains **775 commits (16.1% of all history)**, all by the owner identity: the day APEX,
PARALLAX/DREAMSTATE and the learning-credibility work landed, and `automation_intelligence` was born.
October is **3,308 of 4,828 commits (68.5%)**; September 363; November 1,131; December 26.

## 3. The repository became an evidence warehouse

`automation_intelligence/` is **4,984 of 6,085 files (81.9%)**, **2,644 of 4,828 commits (54.8%)** touch
it, and it occupies 5.8 MB of the 22.4 MB tracked tree. Its four areas are:

- `mcp_interface/` — 2,519 files of MCP events and contracts
- `provider_collection_v1/` — 2,415 files of cycle receipts and checkpoints
- `catalog_registry_v1/` — 49 files
- `federation/` — 1 file

This dominance is a historical fact with an audit consequence: file-count or commit-count statements
about “Icarus” mean the evidence plane unless the runtime surface is named explicitly. The executable
and operator surface is roughly 1,100 files: 306 `icarus_engine`, 284 `tests_engine`, 15 `icarus_bridge`,
plus mobile, Plant, gateway, control, docs and workflows.

## 4. Three lineage breaks

### 4.1 The operator runtime stopped at 2026-10-25

`README.md` and `START_HERE.md` still pin the paper release to
`a21507b8b9bb46ec418a0a9b89fae448fb3eae96` (mobile observer, PR #481, 2026-10-25T19:07:33Z). Since that
pin:

- **1,490 commits** have landed — 30.9% of all history.
- The tree grew **3,183 → 6,085 files**: 2,902 added, 31 modified, **0 deleted**.
- **1,444 of those commits are provider research/refresh receipts**; only 46 are anything else.
- `README.md` and `START_HERE.md` were last touched 48 minutes after the pin (`344d06a7`, 19:55Z),
  but before the final merge.
- `GOAL.md` and `SPEC.md` have been unchanged since 2026-09-22; `AGENTS.md` since 2026-10-15.

There are **no tags** in 4,828 commits. The release is identified only by a SHA written into prose, so
“HEAD” and “the running release” are different objects with no machine-readable marker between them. Any
claim that the current research head is the operator’s running code is unsupported by this lineage.

### 4.2 Merge-based integration ended with the release

All **325 merges** are dated on or before 2026-10-25; the last is `5a6adddd` (PR #484,
21:48:38Z). The mobile release `a21507b8` was followed by two more merges later that day, `5a84c752`
(#483) and `5a6adddd` (#484). September has 37 merges, October 288, November and December none.
After the last merge the repository moved by direct commits, overwhelmingly automation receipts. The December integration
campaign is therefore operating on a **post-PR, direct-commit mainline**, which is one reason its
conflict and provenance checks matter more than a normal PR review.

### 4.3 The DATA revert was a 34-second relocation, not a rejection

The previous packet recorded “`main` advanced to `6c377c33` and was reverted the same day” with no
explanation. The exact lineage is sharper:

| Time (2026-12-01Z) | Commit | Event |
|---|---|---|
| 18:18:20 | — | DATA `CLAIM` for provider readiness/taxonomy is written |
| 18:22:57 | `6c377c33` | repair committed to `main`: 13 files, 549 insertions, including a `COMPLETE` stamped **18:27:00** (four minutes after its own commit) |
| 18:23:31 | `368ca57f` | same author (Buffy) reverts it **34 seconds later**, body only the standard revert line |
| 18:35:57 | `d1f56d0e` | DATA branch continues; it descends from `6c377c33`, **not** from the revert |

`git merge-base 6c377c33 d1f56d0e` is `6c377c33`; the branch chain is `6c377c33 → 4bcb062b → 38340a4e →
d1f56d0e`. So the revert removed an unauthorized mainline commit while **preserving the repair on the
lane**, which then rebuilt it through five passes to 259 tests. The correct reading is “moved off
`main`”, not “the repair was wrong”. The future-dated `COMPLETE` in the reverted commit is another
instance of the timestamp hygiene problem the integration audit already flags for TALOS and RELIABILITY.

## 5. What the current packet inherits

- **The execution boundary** is the oldest invariant in the repository: false at commit one, “paper ≠
  broker” on day two, “live execution is disabled” in the October release docs. The integration packet’s
  `execution_authorized=false` gate is enforcing a seven-week-old rule, not inventing one.
- **The data federation** is an October 15 retrofit, not an origin feature. `AGENTS.md` and
  `GITHUB_NATIVE_DATA_FEDERATION.md` are one day apart from the credential/evidence split and three weeks
  newer than the engine.
- **The runtime/release split** predates the campaign. `a21507b8` is the release the operator docs pin,
  but it was not the last merge: `5a84c752` (#483) and `5a6adddd` (#484) landed later that day, and the
  README was last touched at 19:55Z by `344d06a7`. Everything after the last merge is research and
  automation. The campaign’s DATA/RELIABILITY branches are research branches and cannot certify the
  pinned PC runtime.
- **No tags and a prose pin** are the structural reason this drift is possible. A release tag or
  generated `RELEASES.json` would make the distinction machine-checkable; this packet does not add one.
- **The integration package itself is young**: `icarus_control` was born 2026-09-24 (`fba31a8d`), the
  integration-audit package on 2026-12-02 (`ff8475d3`), and all 14 Buffy commits through `3b5eb8b` are December 1–2. It is
  the newest layer in the lineage, not a long-standing control plane.

## 6. Limits

- I did not review 4,828 diffs line by line; the report is commit-level and quantitative.
- Scope is HEAD ancestry only. At `2026-12-02T05:32:05Z`, `git rev-list --all` saw 4,921 while local
  HEAD was 4,836: 85 commits outside HEAD (80 lane + 5 cloud) on four lane branches and Freebuff
  landing refs. §8 snapshots them by ref and §9 reviews their commits/files at lane level; their
  diffs are not reviewed line by line, and lane work reaches the packet only through the bus mirrors.
- The authenticated push transport was unavailable when this report was committed at `3b5eb8b`; the
  remote tip remained `aeca2879`. This is a local delivery until the branch is pushed.
- The pass-12 bus records carry `corrected_at_utc: 2026-12-02T04:50:00Z`, because their lineage content
  was corrected after `3b5eb8b`; the original `at_utc` is retained. The receipt is generated at
  `06:08:00Z`, after that correction and after the ref snapshot. The pass-12 summary carries
  `corrected_at_utc: 2026-12-02T05:38:00Z`, so its `04:37Z` completion label is not read as a
  claim that the ref snapshot existed then.
- `Icarus-engine` is unreachable here, so no Engine-side file, manifest, provider receipt or freshness
  claim is made or revalidated in this pass.
- The canonical bus clone is gone from this environment; its 56-session/420-event figures are the ones
  already recorded in the packet, not recomputed here.
- No browser/Chromium, no runtime restart, no provider call, no credential read, no merge, and no
  push: the commit is local. `execution_authorized=false` throughout.

## 7. Reproduction

Run with `REV=3b5eb8b`; the correction commits that carry this text (index code/test, docs and bus
records) add no new paths, so the file count is unchanged, but the index path contract is newer than
the measured tree.

```bash
REV=3b5eb8b
git rev-list --count "$REV"
git rev-list --all --count  # live; §8 records its own 05:32:05Z snapshot
git log --reverse --format='%h|%ad|%an|%s' --date=iso-strict "$REV" | head -1
git log -1 --format='%H|%ad|%s' --date=iso-strict "$REV"
git log --format=%ad --date=short "$REV" | cut -c1-7 | sort | uniq -c
git shortlog -sne "$REV"
git rev-list --merges --count "$REV"
git log --merges -1 --format='%h %ad %s' --date=iso-strict "$REV"
git rev-list --count a21507b8.."$REV"
git ls-tree -r --name-only "$REV" | wc -l
git ls-tree -r --name-only a21507b8 | wc -l
git diff --name-status a21507b8 "$REV" | awk '{print substr($1,1,1)}' | sort | uniq -c
git ls-tree -r --name-only 312ff258 | wc -l
git ls-tree -r --name-only 312ff258 | grep -c __pycache__
git show --shortstat --oneline 312ff258
git grep -l 'execution_authorized' 312ff258 -- 'icarus_engine/*.py'
comm -12 <(git ls-tree -r --name-only 312ff258 | sort) <(git ls-tree -r --name-only "$REV" | sort) | wc -l
git log -1 --format='%h %aI' -- README.md
git show -s --format='%h author=%aI committer=%cI %s' 6c377c33 368ca57f
git merge-base 6c377c33 d1f56d0e
git ls-tree -r --name-only "$REV" automation_intelligence | wc -l
git ls-tree -r --name-only "$REV" | wc -l
```

`HISTORY.json` carries the same facts in machine-readable form; `INTEGRATION_PLAN.md` §11 links here.

## 8. The 85 commits outside HEAD

At **2026-12-02T05:32:05Z**, `git rev-list --all` saw **4,921** while local HEAD was **4,836**, so
**85** commits were outside HEAD. None of the four lane tips is an ancestor. The 85 split into
**80 lane commits** and **5 cloud-landing commits**. Ahead/behind is measured against the lineage head
`3b5eb8b`; the refs themselves are observed at the timestamp above.

| Ref | Tip | Ahead / behind `3b5eb8b` | Files vs merge-base | Insertions / deletions | Main areas | What it contains |
|---|---|---:|---:|---:|---|---|
| LEAD `freebuff/complete-all-icarus-goals` | `31d01091` | +20 / −26 | 28 | +2,522 / 0 | coordination 28 | five-chat lead charter, relay and browser receipts, G3 reconciliation |
| DATA `freebuff/icarus-data-readiness-audit` | `47c1ab68` | +13 / −14 | 30 | +3,062 / −75 | engine 6, tests 8, coordination 13, docs 2, config 1 | provider readiness, licensing/ToS evidence, catalog provenance |
| RELIABILITY `freebuff/icarus-reliability-audit-and-claim` | `6cd1a777` | +15 / −15 | 114 | +5,619 / −278 | engine 42, tests 25, workflows 16, coordination 10, bridge 7, other 14 | ingress/egress, CI guards, relay aborts, bridge ingress, archive/poller bounds |
| SCIENCE `freebuff/icarus-science-worker-audit-guidelines` | `0b42dcaf` | +32 / −15 | 57 | +3,540 / −140 | docs 30, engine 17, tests 10 | model replay, gate classification, significance clustering, evidence scope |

The four branches make **229 path-instances across 225 unique paths** (+14,743 / −493 by path-instance; +14,694 / −483 deduplicated), with four
paths overlapping between DATA/RELIABILITY or RELIABILITY/SCIENCE and none overlapping LEAD. They are
lane work, not history: the 44-event receipt covers **26 INTEGRATION + 12 DATA + 6 RELIABILITY**;
LEAD and SCIENCE are absent, and SCIENCE never published a summary. HEAD’s 70-test integration packet
(66 pass-12 tests plus 4 `refs` tests, including the lane-aggregate guard) does not exercise their code.

The five cloud-landing commits are `39c256ad` plus four empty markers (`e2f1d9cd`, `15deb042`,
`31411056`, `13d3a473`). `39c256ad` is a child of the LEAD tip and adds 86 files (+13,033 / −295),
including `artifacts/ICARUS-desktop-0.1.0-win-x64.zip` and alternate root docs. It is a transport
snapshot, not lane work; do not merge it as source. The merge/port/archive decision is owner action
A14 and handoff L10. The receipt role now exposes the RELIABILITY session's `status: active`
alongside `terminality.terminal: true` (basis: a `COMPLETE` not reopened by a later `CLAIM`/`PLAN`),
so the separate session label is visible rather than silently rewritten.

Run `python -m icarus_control.integration_audit refs --check docs/integration/ULTRA_INTEGRATION_20261201/HISTORY.json`
before using this table. It exits 0 while the refs match this snapshot and names the branch and field
that moved otherwise; re-snapshot rather than copying a stale row forward.

**The refs are active after this snapshot.** Later lane commits and unrelated refs have appeared;
the exact count is not copied here because it changes during the review. This table and §9 are the
`05:32:05Z` snapshot, not a claim about the present. Run `refs --check` for the current delta; a
nonzero result is the detector working, and any lane that moved needs a new review before a port.
The later `a5d64e26` body-cap fix is outside this snapshot; the `127.*` loopback prefix remains.

## 9. Lane-level review

The 85 out-of-HEAD commits now have a file/commit review, not only a ref inventory. The aggregate is
[`LANES.md`](LANES.md), with machine facts in [`LANES.json`](LANES.json) and detailed reports under
`lanes/`: LEAD, DATA, RELIABILITY, a RELIABILITY delta for `6cd1a777`, SCIENCE, and an independent
cross-check.

- **LEAD** is 28 coordination-only files. It records a 12-event open session, a 4,437/27/0 merged
  suite and a partial 120/1/3 browser receipt, but the scratch tree/logs are absent and several
  acceptance clocks are later than the commits that contain them. It is an evidence packet, not a
  merge authorization.
- **DATA** is a fail-closed discovery-registry/readiness/licensing hardening unit (6 engine, 8 test
  files). Readiness is not authentication or rights; all 11 licence entries remain outstanding; the
  10/10 receipt-to-catalog counts are accounting evidence, not vendor source pins. The initial
  218-test run's one failure was a Windows path-separator assertion; after `.as_posix()` the group
  is **218 passed**. The test fix is not applied to the lane.
- **RELIABILITY** is the security/boundary core (42 engine, 25 test files, 16 workflows) plus the
  `6cd1a777` bridge-ingress delta. No live authority is added, but `_is_loopback()` accepts any
  `127.*` hostname and the 64 KiB body cap is post-read; both are material before treating the public
  bind guard as reliable. Two selected 11-file runs passed 95 tests; a third produced 94/1 at
  `test_engine_server_bounds.py` (ConnectionAbortedError; isolated 3/3, second full 95). The probe
  confirmed `127.evil.example` is treated as loopback.
- **SCIENCE** is a plausible, test-defined qualification/replay hardening unit (17 engine, 10 test
  files). Its initial selected run produced 273 passed and one fail-open: `paired_test` returned p=0
  for a constant difference. An exact-constant branch was verified in a scratch copy; the full
  selected set became **274 passed, 2 skipped**. Its 262/304-test claims have no canonical summary
  and SCI-C2, SCI-S4 and SCI-R2 remain open.

All four lane tips are non-ancestors. The four overlaps are pair-only and Git-merge-clean at these
tips, but no combined REL/SCI test run exists. Selected lane groups were executed separately:
RELIABILITY 95/95, DATA 218/218 after test normalization, SCIENCE 274/276 after the exact-constant
fix; evidence and proposed fixes are in `lanes/TEST_RESULTS.md` and `lanes/REMEDIATION.md`. No lane adds live broker arming, true execution
authority, a real credential value or a destructive data migration. The cloud snapshot `39c256ad`
is a 86-file transport artifact with a 146.1 MiB ZIP and must not be merged as source. Nothing in
this section authorizes a merge, restart or live execution.
