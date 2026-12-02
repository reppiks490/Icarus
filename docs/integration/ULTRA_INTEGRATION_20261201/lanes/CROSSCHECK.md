# Lane cross-check

Observed in the worktree at `2026-12-02T05:32:05Z`, HEAD `b62ed3f0`, against base
`3b5eb8b`, with RELIABILITY refreshed to `6cd1a777`. This is read-only
recomputation from Git and the local receipt mirror; it does not merge, checkout,
test or modify a lane branch.

## Recomputed table

`Files` counts changed paths from `git diff --name-only 3b5eb8b...<tip>`; `A/M/D`
counts the first character of `git diff --name-status`; `Behind` is
`git rev-list --count <tip>..3b5eb8b`; `Commits` is ahead of `3b5eb8b`.

| Lane | Tip | Commits | Behind | Files | A / M / D | Insertions / deletions | Authors | Top-level areas |
|---|---|---:|---:|---:|---:|---:|---|---|
| LEAD | `31d01091` | 20 | 26 | 28 | 28 / 0 / 0 | +2,522 / 0 | Buffy (Freebuff) 20 | coordination 28 |
| DATA | `47c1ab68` | 13 | 14 | 30 | 16 / 14 / 0 | +3,062 / −75 | Buffy (Freebuff) 13 | config 1, coordination 13, docs 2, `icarus_engine` 6, tests 1, `tests_engine` 7 |
| RELIABILITY | `6cd1a777` | 15 | 15 | 114 | 37 / 77 / 0 | +5,619 / −278 | Buffy (Codebuff) 8, reppiks490 7 | `.github` 16, coordination 10, docs 3, `icarus_bridge` 7, `icarus_engine` 42, `icarus_mobile_gateway` 4, `icarus_plant` 3, studies 2, `tests_engine` 25, tools 2 |
| SCIENCE | `0b42dcaf` | 32 | 15 | 57 | 30 / 27 / 0 | +3,540 / −140 | Freebuff SCIENCE 32 | docs 30, `icarus_engine` 17, `tests_engine` 10 |
| **Lane total** | | **80** | | **229 path-instances** | **111 / 118 / 0** | **+14,743 / −493** | | |
| Cloud | `39c256ad` | 1 | parent `31d01091` | 86 | 40 / 46 / 0 | +13,033 / −295 | not lane work | 4 binary files |

The 229 path-instances are **225 unique paths**: four paths occur in two lanes,
and no path occurs in three. The four duplicates account for the 229−225
difference. The cloud commit is separate from the 229 lane changes and is not
included in the lane totals.

## Overlaps

The four overlapping paths are real, but none is a three-lane edit and none
conflicts at the current tips. I compared each lane blob with the `3b5eb8b` blob
and ran `git merge-tree --write-tree` for the relevant lane pairs; the
RELIABILITY/SCIENCE and DATA/RELIABILITY merges at `6cd1a777` both exited 0 with
no conflict messages.

| Path | Lanes that actually changed it | Lanes still at base | Pair checked |
|---|---|---|---|
| `icarus_engine/audit/run.py` | RELIABILITY, SCIENCE | LEAD, DATA | REL/SCI clean |
| `icarus_engine/discovery_registry/store.py` | DATA, RELIABILITY | LEAD, SCIENCE | DATA/REL clean |
| `icarus_engine/events/calendar.py` | RELIABILITY, SCIENCE | LEAD, DATA | REL/SCI clean |
| `icarus_engine/trainers/run.py` | RELIABILITY, SCIENCE | LEAD, DATA | REL/SCI clean |

`git merge-tree` tested the current tips only. A clean textual merge is not proof
that the two lanes' behavioral changes are compatible; the REL/SCI changes to
`audit/run.py`, `calendar.py` and `trainers/run.py` still need a combined test run
before a port. No LEAD path overlaps a lane path.

## Changes at `6cd1a777`

`6cd1a777` is the fifteenth RELIABILITY commit, authored by `reppiks490` at
2026-12-02T05:29:45Z. It changes 19 paths, of which 14 are new to the branch
(seven added, seven modified) and five further modify paths already in the
branch. It adds:

- bridge ingress hardening: default host `127.0.0.1` instead of `0.0.0.0`,
  no tunnel by default, refusal to expose default `change-me` secrets, strict
  single-bearer parsing with `hmac.compare_digest`, bounded 64 KiB bodies,
  forwarding-header spoof resistance, and payload/secret redaction from parse
  errors;
- bounded ZIP extraction, Schwab symbol-path containment, removal of a redundant
  correlation call, and contract tests for previously unmeasured orchestration
  and logit paths;
- five new test files: `test_bridge_ingress.py`,
  `test_intelligence_orchestration_contracts.py`, `test_schwab_poll.py`,
  `test_trainers_logit.py`, `test_unzip_batches.py`.

The commit message says “21 tests”; the five files are present and their test
functions are statically visible, but no lane test was executed in this
cross-check. It adds no broker arming, execution authority, live restart,
provider collection or merge. `.env.example` still contains the historical
placeholder secrets, but the code now refuses to expose them on a non-loopback
bind or through a tunnel; no real credential value is added.

## Boundary scan

I scanned every added line in all four lane diffs for authority, live-order,
credential and destructive patterns, then inspected each hit.

- **Authority:** no production addition sets `execution_authorized` or
  `production_decision_authorized` true. DATA's `config/provider_licensing.json`
  sets both false with `authority: RESEARCH_METADATA_ONLY`; the readiness and
  licensing code emits false values. The only true literal is a negative test
  mutation in `tests_engine/test_discovery_registry_licensing.py` (the test
  requires the mutation to be rejected); LEAD's review document quotes it. No
  live broker arming or order-submission path is added, and no broker adapter is
  modified. The new bridge code hardens ingress around the existing shadow/paper
  path; it does not arm it.
- **Secrets:** no changed file is named `.env`, a secret, a credential, a token,
  a key, `.pem`, `.p12` or `.pfx`. The secret-like matches are scanner regexes,
  test fixtures (`pairing-secret`, `push-secret`), test assertions and
  `.env.example` placeholder names. No production credential value is added.
  The new bridge test explicitly proves parse errors redact the secret and that
  default secrets are refused on exposed binds.
- **Workflows:** 16 workflow files change, but the added lines are only
  `persist-credentials: false` (16 checkouts), `permissions: contents: read`
  (2 workflows), bounded timeouts, `fail-fast: false`, and an empty-staging
  guard. No new `contents: write`, `actions: write`, `id-token: write`,
  `pull_request_target`, or secret expression is added. Two pre-existing
  write-capable provider workflows remain: `provider-exhaustive-collection.yml`
  still combines `contents: write` with provider secret env and only gains the
  empty-staging guard; `catalog-registry-refresh.yml` still declares
  `contents: write`. Splitting those scopes is a pre-existing owner/DATA
  decision, not a new escalation in this lane.
- **Destructive steps:** no production SQL migration, truncate, delete-all,
  `rm -rf`, or `shutil.rmtree` is added. The production `os.remove` hits are
  `icarus_plant/supervisor.py` removing a PID file and its identity sidecar after
  the ownership check, not user/data files. The other hits are temporary-file
  cleanup in tests and hostile SQL strings used to test identifier quoting. A
  truncated JSON fixture in tests is not a data migration.

## Cloud snapshot

`39c256ad` is a child of LEAD `31d01091` and changes 86 files: 40 added, 46
modified, 0 deleted, +13,033/−295. Four files are binary: the desktop ZIP, its
two icon PNGs and one mobile icon PNG. The ZIP is 153,235,912 bytes (146.1 MiB);
its recorded SHA-256 file is
`21772b4299955bdb66c4b9fd1ba6cd2fc0a686e5588c7210c8f2ad26ed2f5b60`, and a
recomputation of the Git blob matches it exactly.

The archive has 74 entries under `locales/` and `resources/`; none of the entry
names contains `.env`, `secret`, `token`, `credential`, `__pycache__`, `.pyc`,
`node_modules`, `.pem` or `.key`. The changed-file list also contains no cache or
dependency directory. The snapshot is still a transport artifact, not source:
it adds a large built desktop ZIP, package files and alternate root docs. The
name/content scan makes credential leakage unlikely but does not decompile the
binary; the snapshot should not be merged as source and the archive should be
treated as an opaque build artifact.

## Receipt coverage

The receipt reports 44 events, 3 sessions and 2 summaries, and the local mirror
reproduces those counts exactly: **26 INTEGRATION + 12 DATA + 6 RELIABILITY
events** (26+12+6=44); sessions are DATA, INTEGRATION and RELIABILITY; summaries
are DATA and INTEGRATION. The role table is:

| Role | Status | Events | Session branch in receipt |
|---|---|---:|---|
| DATA | TERMINAL | 12 | `freebuff/4b0cdcfc958932111f212294` |
| INTEGRATION | TERMINAL | 26 | `freebuff/ec5684fd0f1022bdd8ab016d` |
| RELIABILITY | TERMINAL | 6 | `freebuff/4b49acd7fe3c1274dd3f3872` |
| SCIENCE | ABSENT | 0 | — |

So “the receipt covers DATA/RELIABILITY only” is **shorthand, not literal**: it
covers DATA, RELIABILITY and INTEGRATION, while LEAD and SCIENCE are absent.
SCIENCE has no session, summary or evidence in this receipt; LEAD has no role
row. The receipt records `execution_authorized: false`, no authority violations,
no blocked/incomplete/unevidenced sessions, and `role_gaps: ["SCIENCE"]`.

There is a provenance limit in the receipt itself. The DATA and RELIABILITY
session branches above are **not present as refs in this worktree**, so their
branch ancestry cannot be independently verified here; they are records from
the `/tmp` mirrors. The current lane tips are different branches (`47c1ab68`
and `6cd1a777`). The receipt now exposes both axes for RELIABILITY:
`session_status: active` (latest `UPDATE` at `2026-12-02T04:30:00Z`) and
`terminality.terminal: true` with the basis “terminal event/summary not reopened
by a later CLAIM or PLAN”, while the role table remains `TERMINAL`. That is a
deliberate two-axis view, not a hidden contradiction, and it does not change the
event counts.

## Discrepancies

1. **Receipt wording.** “44-event receipt covers DATA/REL only” is false if
   “only” is literal: 26 of the 44 events are INTEGRATION. The correct summary
   is DATA 12 + RELIABILITY 6 + INTEGRATION 26, with SCIENCE and LEAD absent.
2. **Receipt branch provenance.** The DATA and RELIABILITY session branch names
   are absent from this worktree and differ from the current lane tips. The
   receipt proves the mirrored events exist; it does not prove those sessions
   correspond to the current 13/15-commit lane branches.
3. **RELIABILITY terminality.** Its session view is `active`/`UPDATE` while its
   role view is `TERMINAL`; the receipt now records both `session_status` and the
   `terminality` basis, so the difference is explicit rather than unexplained.
4. **Path count wording.** “215 branch-file changes” was the sum of per-lane
   path changes at the previous snapshot; at this snapshot the sum is **229
   path-instances / 225 unique paths**. Both statements are compatible once
   “path-instances” is made explicit.
5. **Snapshot refresh completed.** At cross-check time `HISTORY.md` §8 still
   recorded the 05:18:20Z snapshot (84 outside, 79 lane, 215 path-instances);
   it has since been refreshed to the 05:32:05Z view (85 outside, 80 lane, 229
   path-instances) and includes `6cd1a777`.
6. **Lane report lag documented, not hidden.** `lanes/RELIABILITY.md` reviews
   `360e9e78` (100 files); `lanes/RELIABILITY_DELTA.md` covers `6cd1a777` (114
   files), and the aggregate/LANES table uses the newer tip. Do not quote the
   older report as the current tip.
7. **No numeric discrepancy found** in commits, ahead/behind, files, line
   counts, authors, areas, overlap membership, cloud size or the 44/3/2 receipt
   counts. The four overlaps are pair-only and Git-clean at these tips. The
   packet's earlier aggregate deletion figure was corrected from `−443` to the
   per-lane path-instance sum `−493`; the deduplicated figure is `−483`.

VERDICT: **COUNTS AND BOUNDARY CLAIMS CONFIRMED AT `6cd1a777`; RECEIPT COVERAGE
IS CORRECTED IN THE PACKET (INTEGRATION 26 + DATA 12 + RELIABILITY 6), THE LANE
BRANCH PROVENANCE REMAINS MIRROR-ONLY, AND THE PACKET IS REFRESHED TO
85/80/229/225.** The new bridge-ingress commit is security-positive and
non-authorizing; no lane introduces live authority, credential material or a
destructive data migration. Before a port, treat the two absent receipt branches
as mirror-only provenance, resolve the REL active/terminal mismatch, and run a
combined REL/SCI test set rather than relying on the clean merge-tree result.
