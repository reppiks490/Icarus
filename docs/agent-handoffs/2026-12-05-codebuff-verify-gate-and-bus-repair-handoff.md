# ICARUS handoff: chunked verify gate (Icarus #536) and coordination-bus repair (owner-actions #126-#130)

Author: Buffy (Codebuff), session 2026-12-05.
Written: 2026-12-05, ~17:45Z. All times UTC unless marked CT.
Audience: the next ChatGPT session resuming this work with no other context.

This document is the complete record of the conversation. It separates what was
VERIFIED from what was PROPOSED or ATTEMPTED, gives exact SHAs/run IDs, and ends
with copy-paste continuation instructions.

---

## 0. Status at a glance

| Workstream | Repo | Branch / PR | State | Evidence |
|---|---|---|---|---|
| Chunked verify runner + gate | `reppiks490/Icarus` | `codebuff/verify-runner-20261205`, PR **#536** | OPEN, MERGEABLE, CLEAN, head `b43c7f74`; 30 checks pass; **not merged** | hosted run `47510430039`; receipt digest `sha256:ea47f8c0...` |
| Branch protection on Icarus `main` | `reppiks490/Icarus` | `main` @ `fd9dd829` | ACTIVE: required context `verify-receipt`; strict false; admins false | `gh api .../branches/main/protection` |
| Bus claim for the verify work | `reppiks490/icarus-owner-actions` | PR **#126**, head `50a5d2d` | OPEN, MERGEABLE, CLEAN; contract 3.11/3.12/3.13 pass | run `47546484664` |
| Bus data repair (1 repaired; 2 proven valid) | `reppiks490/icarus-owner-actions` | PRs **#127**, **#128**, **#129** | MERGED | `4d46ec5d`, `8734fcf`, `897a6916` |
| Bus prune bug | `reppiks490/icarus-owner-actions` | PR **#130** | MERGED | `36475bcf` |
| Bus `main` health | `reppiks490/icarus-owner-actions` | `main` @ `36475bcf` | GREEN: validate 538 events / 81 sessions / 34 summaries; 36 tests | local + hosted |
| Icarus main PRs | `reppiks490/Icarus` | e.g. #523 | **BLOCKED** by the required `verify-receipt` check, which does not exist on `main` yet | PR #523 `mergeStateStatus: BLOCKED` |

**The single most urgent action: merge PR #536.** Until it lands, every other PR
to `reppiks490/Icarus` main is blocked on a required check that no workflow on
`main` produces (see section 8.1).

---

## 1. Mission and ultimate objective

### 1.1 Original mission (first turn)

Build and land a chunked verification runner for the Icarus repository, then make
it the single merge gate:

1. New `.github/workflows/verify.yml` with named chunks, each with its own
   deadline and its own receipt, and one aggregate verdict job `verify-receipt`
   that re-verifies every part digest and refuses missing, unknown,
   edited-after-writing or failed chunks. A cancelled matrix must not be able to
   fold into "verified".
2. Declared test routing: every test file is claimed by exactly one chunk, a
   pattern that matches nothing fails, and the catch-all chunk reports when it
   outgrows its budget so new tests are routed deliberately. The budget is a
   routing signal, not a pass/fail gate.
3. A second workflow, `.github/workflows/verify-main-tip.yml`, that alarms when a
   **code** tip of `main` has no successful verify run on exactly that SHA.
   Data-only bot packet tips are exempt and a running verify is not an alarm, so
   ordinary `[skip ci]` bot commits do not page anyone; the alarm exists because
   main receives commits that never run verification.
4. Wire branch protection to the single required check `verify-receipt`
   ("if the token allows it"), apply it, and verify it.
5. Open a PR, get it green, and report the remaining owner actions.
6. Do not touch `.github/workflows/test.yml` (owned by PR #523).

### 1.2 Follow-on mission (second turn)

The owner-actions bus PR #126 was red on records that were already invalid on
`main`: two 2026-10-16 events citing a missing session, and
`codex-20261204-mffu-owner-readiness` declaring two repos with unqualified paths.
Work out the right repair for each and make the check green **without weakening
the validator**.

### 1.3 This turn

Produce an exhaustive, self-contained handoff of the conversation as a
downloadable Markdown/TXT file.

---

## 2. Instructions, constraints and acceptance criteria

### 2.1 Federation / owner constraints (from `AGENTS.md` in both repos)

- `reppiks490/Icarus` and `reppiks490/Icarus-engine` are one source-qualified
  federation; coordination is by declared work and evidence, not by model.
- Before substantial work: read the bus (`coordination/START_HERE.md`,
  `ACTIVE.md`, `collisions.json`, applicable `directives/`), create/resume a
  unique session, and publish `PLAN` or `CLAIM` before modifying shared code,
  workflows, UI, data contracts or reserved paths. Publish `WAITING` while
  CI/review/provider work is pending, `UPDATE` on scope change, `HANDOFF` when
  another chat can take over, and `COMPLETE` only with fresh verification.
- **Live broker arming is disabled.** `execution_authorized=false`. No provider
  collection, no spend, no live execution, no reinterpretation of paper
  connectivity as live authority.
- GitHub Actions Secrets are the only credential authority. Never copy plaintext
  API keys between accounts, chats, repos, logs or artifacts. Never print tokens.
- A slow CI job is not a reason to go silent: record `WAITING` and continue
  non-conflicting work.
- Claude is inactive by owner direction; its work is reclaimable after a takeover
  note. No model-specific authorization is required.

### 2.2 Explicit task constraints from the user

- Do not modify `.github/workflows/test.yml` (PR #523 owns it).
- Do not commit or revert the uncommitted #516 work in the main worktree
  `C:\Users\tripl\.freebuff\worktrees\d7e77cac\1491c9d42fc1618e038950cf687d2b15dc96843cb2ac1f40`
  (branch `freebuff/complete-all-icarus-goals`). Work in a temp worktree.
- Do not run the full local `tests_engine` suite (it stalls on Windows). Use
  targeted test files/sets.
- Branch protection and the main-tip verifier only "if the token allows it"; say
  what still needs admin action.
- Bus repair must not weaken the validator.

### 2.3 Environment constraints (Windows + Git Bash)

- Shell is Git Bash on Windows, not cmd/PowerShell. Use POSIX syntax and forward
  slashes; `\` is an escape.
- `$TEMP` = `/tmp` = `C:\Users\tripl\AppData\Local\Temp`.
- **Windows Python cannot open a literal `/tmp/...` path.** Run Python with the
  repo as cwd, pass relative paths, or pass a `C:/...` path.
- Python needs `PYTHONPATH=.` and `PYTHONIOENCODING=utf-8`.
- `gh` needs `GH_PAGER=cat`; PR bodies should be ASCII and passed with
  `--body-file`.
- SYNC terminal calls here are cut at roughly 280 s. Poll long runs in loops
  under that, or use BACKGROUND with a log.
- Repo files are checked out CRLF (`core.autocrlf=true`). Patch scripts should
  read bytes and write `newline="\n"` or byte-exact replacements; git normalizes.
- `gh` token scopes on this host: `gist, read:org, repo, workflow` (admin enough
  for branch protection on these repos).

### 2.4 Acceptance criteria (criterion -> evidence -> status)

This is what "done" means for this line of work; it is not inferred from the
history below.

| # | Criterion | Evidence | Status |
|---|---|---|---|
| 1 | Exactly one aggregate check, `verify-receipt`, is the only required status context on Icarus `main` | protection API: `contexts ["verify-receipt"]`, `strict false`, `enforce_admins false` | MET |
| 2 | The aggregate refuses missing, unknown, edited-after-writing, failed or non-completed chunks; a receipt for a chunk name not in the plan is an error | 48 unit tests in `tests_engine/test_verify.py`; assembly code re-hashes every part | MET |
| 3 | Every test file is claimed by exactly one chunk, and no pattern matches nothing | `--coverage-audit`: 321 files, each once, 5 declared exclusions | MET |
| 4 | Catch-all growth is surfaced, not silent | `CATCH_ALL_BUDGET = 71`; `catch_all_note` prints above it without failing the plan; the files still run | MET (code + tests) |
| 5 | A code `main` tip without a successful verify run is flagged; data-only tips and pending runs are not | `.github/workflows/verify-main-tip.yml` + `check_main_tip` | BUILT, NOT YET RUN (needs #536 on main) |
| 6 | Bus `main` validates and the board compiles | `validate` 538/81/34; `compile` active 47, collisions 0 | MET |
| 7 | The repair does not weaken the validator | `.github/` diff 0 lines; `validate` semantics untouched; only prune grouping changed | MET |
| 8 | No session or branch is invented for the 2026-10-16 pair | pair untouched in every revision; summary records the decision | MET |
| 9 | Icarus PR #536 is merged | PR state `OPEN` | NOT MET |
| 10 | After merge: main push verified and the tip alarm green | - | PENDING (blocked on 9) |

---

## 3. Repositories, worktrees and branches

### 3.1 Repositories

| Repo | Remote | Role |
|---|---|---|
| `reppiks490/Icarus` | `https://github.com/reppiks490/Icarus.git` | main product repo; verify runner, branch protection |
| `reppiks490/icarus-owner-actions` | `https://github.com/reppiks490/icarus-owner-actions.git` | coordination bus (sessions, events, summaries, validator `coordination_fabric`) |
| `reppiks490/Icarus-engine` | (referenced by the federation) | Engine repo; not modified in this conversation |

### 3.2 Worktrees used (all under `C:\Users\tripl\AppData\Local\Temp`)

| Path | Branch / ref | Purpose |
|---|---|---|
| `C:\Users\tripl\.freebuff\worktrees\d7e77cac\...` | `freebuff/complete-all-icarus-goals` | owner's main worktree; has unrelated uncommitted #516/restart work. DO NOT COMMIT/REVERT. Current HEAD `0f5df19b`. |
| `/tmp/icarus-verify-20261205` | `codebuff/verify-runner-20261205` | verify runner branch (clean); PR #536 |
| `/tmp/owner-actions-repair` | detached / pr refs | full-history clone of the bus, used for archaeology |
| `/tmp/oa-fix` | `codebuff/repair-mffu-targets-20261205` | bus repair #127 branch |
| `/tmp/oa-main` | detached `origin/main` | clean bus main for validation |
| `/tmp/oa-prov` | `codebuff/repair-provenance-20261205` | provenance correction #128 branch |
| `/tmp/oa-time` | `codebuff/repair-timeline-20261205` | claim-time fix + summary #129 branch |
| `/tmp/oa-prune` | `codebuff/fix-prune-orphans-20261205` | prune bug fix #130 branch |
| `/tmp/oa-126` | PR #126 branch | claim + local merge simulation |
| `/tmp/oa-pr126` | PR #126 merge simulation | validate the merge ref locally |
| `/tmp/oa-prune-test`, `/tmp/oa-prune-real` | copies (no `.git`) | reproduce and verify the prune crash without deleting real events |

Worktrees can be removed with `git worktree remove <path>` from the owning clone;
none are needed for correctness, they are only evidence/reproduction.

### 3.3 Branch / PR map

Icarus:
- Branch `codebuff/verify-runner-20261205` -> PR #536 (head `b43c7f74`).
- Base `main` at `fd9dd829` (unchanged through this conversation).

owner-actions:
- PR #126 `coordination: claim verify-runner session on Icarus`
  head `50a5d2d`, merge ref `dd9353b` (base `ec62d34`), green.
- PR #127 `coordination: qualify the MFFU plan targets and unblock validate`
  merged `4d46ec5d`.
- PR #128 `coordination: correct the repair provenance strings`
  merged `8734fcfa`.
- PR #129 `coordination: correct the claim time and add the repair summary`
  merged `897a6916`.
- PR #130 `coordination: keep prune working with terminal orphans`
  merged `36475bcf`.

### 3.4 Tools, agents and integrations

| Item | Detail |
|---|---|
| Authoring agent | Buffy (Codebuff) in Freebuff Desktop on this Windows PC, via Git Bash; filesystem and shell tools act on the owner's computer |
| Auditor | `freebuff-auditor` (read-only, changes nothing), spawned alone per pass; used for the audit rounds of each workstream and of this handoff |
| VCS / CI | git with linked worktrees; GitHub Actions; `gh` CLI with token scopes `gist, read:org, repo, workflow` |
| Runtime | Python 3.11 locally (3.11.18 in the hosted verify run); pytest; unittest; PyYAML |
| Subagents | only the auditor; no code-writing subagents, no researcher-web, no browser automation |
| Integrations | none. GitHub only, through `gh`; no Gmail/Slack/Notion/Linear/etc., no MCP servers, no extra services or credentials |
| Files | all work in temp worktrees (section 3.2); the only file this conversation added to the owner's tree is this handoff (the tree also holds another session's `2026-12-04-restart-safety-hardening.md` and the unrelated #516 edits) |

---

## 4. Workstream A: the chunked verify runner (Icarus PR #536)

### 4.1 What it does

`icarus verify` is a CLI/runner that splits the repository's verification into 17
named chunks. Each chunk:

- runs a declared set of test files,
- has its own step deadline (`timeout_minutes`) and a larger job deadline
  (`job_timeout_minutes`) so a timed-out chunk still uploads its receipt,
- writes a receipt with a status, exit code, duration, file count and SHA-256
  digest of the part.

The aggregate job downloads every `verify-part-*` artifact, re-hashes each part,
and refuses to assemble unless every expected chunk is present exactly once with
a matching digest, a known name, and a passing/skipped status. The result is
`verify-receipt.json` with a top-level verdict and its own digest.

Exit codes: `0` = verified, `1` = verification failed, `2` = plan/config error.

Constants in `icarus_engine/verify.py`: `CATCH_ALL_BUDGET = 71`,
`COMMIT_FILE_LIMIT = 300`, `TAIL_LINES = 60`.

`optional_until="2026-12-31"` on two chunks (`integrity`, `handoffs`) uses
strictly-before semantics: the last day a skip is accepted is 2026-12-30; from
2026-12-31 the chunk is mandatory.

Dirty trees are allowed locally but the receipt records `dirty: true` and labels
parts as an "uncommitted tree". In CI (`GITHUB_ACTIONS=true`) a dirty tree or a
missing commit is a problem, not a label.

On `main`, pushes queue rather than cancel (`cancel-in-progress` only for PRs), so
an intermediate commit cannot escape verification.

The gate is additive, not a replacement: `.github/workflows/test.yml` (owned by
PR #523) keeps running its contract, engine, engine-windows, mobile and
pytorch-contract jobs, and `verify.yml` adds the 17 chunks plus the aggregate
`verify-receipt`.

`check_main_tip` (used by the second workflow) is strict in one direction and
forgiving in two. It returns `verified` only when a completed run on exactly the
tip SHA succeeded. A completed run on that SHA that failed, timed out or was
cancelled is always `failed`, regardless of what the commit touched. `pending`
(queued/in-progress runs only) and `exempt` exit 0 and do not page. `exempt`
applies only when the changed-file list is present, complete (under
`COMMIT_FILE_LIMIT`), every path is under `DATA_TIP_PREFIXES`, and none has a
`CODE_SUFFIXES` ending - a bot data/doc packet. A code tip with no run at all is
`missing`; a code tip with runs but no success is `failed`.

### 4.2 Chunks as shipped (verified from the artifact of run 47510430039)

17 chunks; the numbers below are the per-chunk receipt from the hosted run
(files = test files claimed, duration = recorded seconds, budget = step seconds).

| Chunk | Status | Files | Duration s | Budget s |
|---|---|---|---|---|
| integrity | skipped (optional until 2026-12-31) | 0 | 0.01 | 600 |
| handoffs | passed | 0 | 0.06 | 300 |
| contracts | passed | 0 | 0.61 | 900 |
| apex | passed | 32 | 9.69 | 1800 |
| ascendancy | passed | 16 | 14.54 | 1800 |
| omnivision | passed | 14 | 1.60 | 1200 |
| intelligence | passed | 21 | 7.26 | 1800 |
| workspace | passed | 26 | 282.81 | 2400 |
| discovery | passed | 9 | 0.72 | 900 |
| futures | passed | 5 | 3.98 | 1200 |
| world | passed | 4 | 3.29 | 900 |
| research | passed | 3 | 12.06 | 900 |
| omnigenesis | passed | 19 | 7.33 | 1800 |
| external | passed | 17 | 2.73 | 1800 |
| engine | passed | 38 | 46.01 | 2400 |
| runtime | passed | 46 | 140.63 | 2400 |
| core | passed | 71 | 81.14 | 2400 |

Note: `integrity` is skipped because PR #525 (whole-fabric source integrity) is
not merged; the chunk is optional until 2026-12-31 by design, not disabled.

Routing audit (`python -m icarus_engine.verify --coverage-audit`, re-run
2026-12-05):

```
routing: 321 test files, every one claimed exactly once
routing: excluded tests/test_catalog_registry_ingest.py (catalog-registry-refresh.yml)
routing: excluded tests/test_github_native_provider_credentials.py (provider-exhaustive-collection.yml)
routing: excluded tests/test_provider_archive.py (no CI owner; run by hand)
routing: excluded tests/test_provider_exhaustive_collection.py (provider-exhaustive-collection.yml)
routing: excluded tests/test_shadow_broker.py (no CI owner; run by hand)
```

### 4.3 Files changed (branch `codebuff/verify-runner-20261205`)

| Path | Size | Role |
|---|---|---|
| `icarus_engine/verify.py` | 53,128 B | runner: `CHUNKS`, `optional_today`, `test_commands`, `_preflight`, `run_chunk`, `assemble(today=, require_commit=)`, `read_receipt`, `check_main_tip`, `verify_docs`, `main` |
| `.github/workflows/verify.yml` | 4,004 B | jobs `plan`, `chunk` (matrix), `verify-receipt`; artifacts `verify-part-*` and `verify-receipt-json`, both `overwrite: true` |
| `.github/workflows/verify-main-tip.yml` | 1,648 B | `workflow_run` on `verify` + daily cron `17 7 * * *` + `workflow_dispatch`; job `main-tip` |
| `tests_engine/test_verify.py` | 23,369 B | 48 tests |
| `docs/ascendancy/SOURCE_VERIFICATION.md` | 8,037 B | contract doc: deadlines, dirty runs, merge-commit note, digest caveat |
| `icarus_engine/cli.py` | (edited) | `verify` forwarder inserted before argparse, plus epilog entry |
| `pyproject.toml` | (edited) | `icarus-verify = "icarus_engine.verify:main"` |
| `.gitignore` | (edited) | receipt/working files ignored |

Both workflow YAMLs parse and expose exactly the jobs above (verified with
`yaml.safe_load`: `verify.yml` -> `chunk`, `plan`, `verify-receipt`;
`verify-main-tip.yml` -> `main-tip`).

### 4.4 Fix commits made during the review/audit rounds

Four commits on top of the initial implementation, each from a concrete audit
finding:

| Commit | Fix |
|---|---|
| `721f806d` | optional-chunk expiry boundary + foreign receipt schema rejected |
| `1c73cb02` | dirty/commit truth in the receipt; zero-file chunks; handoff deadline; main concurrency queues |
| `9b93d466` | non-object receipt rejected; a chunk with no command cannot pass |
| `b43c7f74` | a green chunk requires a command that actually ran and passed |

Earlier audits in that workstream scored SPEC 7->8, DESIGN 5-6, CORRECTNESS 6->7,
QUALITY 6; every named defect was fixed and tested.

### 4.5 Hosted evidence (VERIFIED)

- Run **`47510430039`**, on head `b43c7f74` (PR #536): all 19 verify-workflow jobs
  green (plan + 17 chunks + `verify-receipt`); the run took 9m21s end to end
  (created 10:38:44Z, updated 10:48:05Z).
- `verify-receipt` job: SUCCESS.
- Artifact `verify-receipt-json` downloaded on 2026-12-05 and re-digested clean:

```json
{
  "schema": "icarus-verify/1",
  "generated_at": "2026-12-05T10:48:00Z",
  "commit": "e451dd26a773f01c34f194234e1c2647029a85a2",
  "dirty": false,
  "dirty_chunks": [],
  "platform": "Linux-7.0.0-1020-azure-x86_64-with-glibc2.43",
  "python": "3.11.18",
  "digest": "sha256:ea47f8c0af5d2b319a4f83cf91b43373ebd730b57fc1ba684f9d1203f86e6842",
  "verdict": {
    "failed_chunks": [],
    "passed": true,
    "problems": [],
    "skipped_chunks": ["integrity"]
  }
}
```

  `commit` `e451dd26` is the GitHub **merge commit** of `fd9dd829` (main) and
  `b43c7f74` (PR head); the merged tree is what was verified, not the branch tip.
  The PR body was synced to this run and states the merge commit explicitly.
- PR #536 currently reports **30 checks, all pass**: the 19 verify-workflow
  jobs plus 11 existing checks from contract (2), engine (2), engine-windows
  (2), engine-windows-python310-restart-setup (2), mobile (2) and
  pytorch-contract (1).
- Local targeted tests: `python -m pytest tests_engine/test_verify.py -q` ->
  48 collected, 48 dots, exit 0 (re-run 2026-12-05).
- Routing audit: 321 files each claimed once + 5 declared exclusions (re-run
  2026-12-05, output above).

### 4.6 Branch protection (APPLIED AND VERIFIED)

Applied with the GitHub API; the exact request body used was:

```json
{
  "required_status_checks": {"strict": false, "contexts": ["verify-receipt"]},
  "enforce_admins": false,
  "required_pull_request_reviews": null,
  "restrictions": null,
  "allow_force_pushes": false,
  "allow_deletions": false,
  "required_conversation_resolution": false,
  "required_linear_history": false
}
```

Current verified state (2026-12-05, `gh api
repos/reppiks490/Icarus/branches/main/protection`):

- `required_status_checks.contexts = ["verify-receipt"]`
- `strict = false` (branches need not be up to date)
- `enforce_admins = false` (admins may bypass required checks)
- force-push and deletion blocked
- `main` is `protected: true`, tip `fd9dd829b1245b6b87ebbe2e905fa4d6ecba8fcd`

### 4.7 Attempted vs verified

- VERIFIED: runner behavior, receipt assembly, hosted matrix, local tests,
  routing audit, protection state.
- NOT RUNNABLE YET: `.github/workflows/verify-main-tip.yml`. A `workflow_run`
  workflow must exist on the default branch before it can trigger, so only its
  logic was exercised locally (via `--main-tip` with synthetic runs JSON). It
  must be dispatched once after #536 merges.
- NOT DONE: merging PR #536; verifying a post-merge `main` push run.

---

## 5. Workstream B: coordination-bus repair (owner-actions PR #126-#130)

### 5.1 The failure

`python -m coordination_fabric validate` on `main` aborted with:

```
ValueError: unqualified paths require exactly one repo:
coordination/events/2026/12/04/codex-20261204-mffu-owner-readiness/20261204T163000Z-plan-mffu-owner-readiness.json
```

`validate_tree` fails fast on the first bad record, so only one error surfaced.
The record was added by direct commit `668e536` ("coordination: plan MFFU owner
readiness continuation", 2026-12-04T16:21:05Z) - not through a PR, so no PR check
could catch it.

Because `coordination-maintenance` validates before compiling, the compiled board
stopped advancing at its last publish, `2026-12-04T16:20:38Z`. The first failing
main run was maintenance run `47374942807` at `2026-12-04T16:21:05Z` (it resets
to `origin/main` inside its retry loop, so it saw the new record). Every push and
scheduled run after that failed until the repair merged.

PR #126's red `contract` matrix was this record, not the claim it adds.

### 5.2 The three reported records and the disposition of each

#### Record 1: `20261204T163000Z-plan-mffu-owner-readiness.json` (REAL FAILURE, REPAIRED)

It declared:

```json
"repos": ["reppiks490/Icarus", "reppiks490/icarus-owner-actions"],
"paths": ["integration/mffu-ninjatrader/", "icarus_engine/mffu_", "tests/"]
```

With two repos, the validator cannot infer which repo owns an unqualified path,
and the record had no `targets`. The right repair is not to delete `repos` or
guess: the session's own five sibling events answer it. All of them reserve only
Icarus paths:

- `icarus_engine/mffu_ninjatrader_bridge.py`
- `icarus_engine/connections-ui.js`
- `integration/mffu-ninjatrader/IcarusMffuBridge.cs`
- `integration/mffu-ninjatrader/README.md`
- `docs/integrations/MFFU.md`
- `tests_engine/test_mffu_ninjatrader_bridge.py`, `tests_engine/test_mffu_order_lifecycle.py`, `tests_engine/test_mffu_ninjatrader_mode.py`

So the three PLAN paths were qualified to `reppiks490/Icarus` by adding
`targets`; `repos` and `paths` were left unchanged (the bus entry is the
publication home). This is the same repair shape as the earlier precedent
`85d3f70` ("repair unqualified immutable event targets"). No validator rule was
touched. Merged as PR #127 / `4d46ec5d`.

Semantics: once `targets` exist they are authoritative; the later events'
targets override the PLAN's in the compiled projection (last event wins), and
the session is stale, so nothing is actively reserved. The repair is about record
validity, not about changing reservations.

#### Records 2 and 3: the 2026-10-16 `atlas-data-health-accuracy` pair (NO EDIT NEEDED)

Directory `coordination/events/2026/10/16/chatgpt-20261016-atlas-data-health-accuracy/`
contains exactly two records: a CLAIM (`at_utc` 2026-10-16T05:18:00Z) and a
COMPLETE (`at_utc` 2026-10-16T06:40:00Z). No session file for the id exists in ANY
revision (`git log --all` shows only the two event files).

They are accepted by the terminal-receipt orphan rule: `validate_tree` accepts an
orphan session only when its records include a COMPLETE receipt, and projects no
reservation. That rule was introduced by `58c37e2` ("Fix coordination compiler
freshness fallback", PR #22) at **2026-10-16T07:11:11Z**, i.e. 1h53m after the
claim and 31 minutes after the COMPLETE. The validator at `58c37e2^` has zero
occurrences of "orphan", so the pair was rejected ONLY in that window on
2026-10-16 and has been valid ever since.

Therefore: editing the two immutable events would add nothing, and creating a
session record now would invent a branch/actor that was never published. They
were left untouched. The "two events citing a missing session" report matches the
pre-rule window, not current `main`.

Proof: `git diff d258f85..origin/main -- coordination/events/2026/10/16/` is
empty, and `validate` passes with all 538 events.

### 5.3 The PR that made the claim green

PR #126 (`coordination: claim verify-runner session on Icarus`) adds:

- `coordination/sessions/codebuff-20261205-verify-runner.json`
- `coordination/events/2026/12/05/codebuff-20261205-verify-runner/20261205T080339Z-plan-verify-runner.json`

After the repair merged, an `UPDATE` event was pushed to the claim to rebuild its
merge ref against repaired main:

- `coordination/events/2026/12/05/codebuff-20261205-verify-runner/20261205T171158Z-update-merge-refresh.json`
- head `50a5d2d7b425ef45618532dc098696f226f6a8b7`
- merge ref `dd9353b` (parents `ec62d34`, `50a5d2d`)
- `contract (3.11)`, `(3.12)`, `(3.13)` PASS in run `47546484664`
- `mergeable: MERGEABLE`, `mergeStateStatus: CLEAN`
- NOT merged (the user asked for the check, not the merge).

### 5.4 Provenance corrections (#128, #129) - what was wrong and why

The first repair pass published four wrong claims. They were found by audits,
verified against full history, and corrected. The table is HISTORICAL: it records
claims that are no longer in the bus or in the PR bodies.

| Wrong claim (first pass) | Actual, verified | Evidence |
|---|---|---|
| The terminal-orphan rule came from bus PR #109 | It came from `58c37e2` (PR #22) at 2026-10-16T07:11:11Z | full-history `git log`; the pre-rule validator has zero occurrences of "orphan" |
| Failures began at `2026-12-04T20:51Z` | `16:21Z`, run `47374942807`; last board publish `16:20:38Z` | full `gh run list` window, not the oldest row of six |
| The orphan claim was at 05:17Z | `at_utc` 05:18:00Z; 05:17Z was only the commit time | the event JSON |
| Compile counts were active 48 / terminal 34 | pre-receipt 48/34 -> post-receipt 47/35 | receipts on runs `47545998384` and `47546104706` |

Root cause of the #109 misread: the clone was shallow, so
`git show b65acf9^1:coordination_fabric/__init__.py` failed and `grep -c` counted
the empty stream as 0. The clone is now full (`git rev-parse
--is-shallow-repository` -> false), which is how all later archaeology was done.

PR #128 (`8734fcf`) corrected the attribution and the window; PR #129
(`897a6916`) corrected the claim time and added a durable summary. Because events are documented as immutable
(`coordination/README.md:35`), the in-place edits are themselves recorded in a
summary so the bus, not only Git history, shows what changed:

`coordination/summaries/codebuff-20261205-bus-target-repair.json` contains the
verified timeline (05:18Z claim, 06:40Z complete, 07:11Z rule, 1h53m and 31m
windows), the merge SHAs, run IDs, the limitation notes (#126's green run is on
base `ec62d34`; #124/#125 are stale; the MFFU PLAN still says `tests/` rather
than `tests_engine/`), and the follow-ups.

Both merged PR bodies (#127, #128) were edited to the corrected facts; the only
remaining "05:17" in #128's body is the explanatory sentence saying it WAS the
commit time that got corrected.

### 5.5 Prune crash (#130) - a pre-existing defect found by the final audit

`prune_terminal_events` seeded its grouping from session records:

```python
by_session = {sid: [] for sid in tree["sessions"]}
for path, event in tree["events"]:
    by_session[event["session_id"]].append((path, event))
```

Because `validate_tree` also accepts terminal orphans (not in `tree["sessions"]`),
any tree containing one raised:

```
KeyError: 'chatgpt-20261016-atlas-data-health-accuracy'
```

The repository has that pair, so `python -m coordination_fabric prune --days N`
(the documented manual `workflow_dispatch` retention path) has been broken since
`58c37e2`. Push and schedule runs pass `RETENTION_DAYS=0` and skip prune, so CI
never exercised it.

Fix (PR #130, `36475bcf`): group from the events with `setdefault`. Orphan
sessions still cannot be pruned because the loop requires a durable summary, which
is the existing policy. Added
`test_prune_skips_terminal_orphans_without_a_session_record` (orphan COMPLETE
pair + summarized terminal session; prune removes only the summarized session's
old events, keeps the orphan, tree still validates).

Verified on a copy of the live tree (no real deletions):

- `prune --days 14` exits 0, removes 86 summarized events
- the 2026-10-16 pair (2 files) and the 2026-12-05 repair events (2 files) remain
- `validate` after prune: `452 events / 81 sessions / 34 summaries`, valid

### 5.6 Bus state after all merges (VERIFIED)

`main` = `36475bcf95...` ("Merge pull request #130").

```
$ PYTHONIOENCODING=utf-8 python -m coordination_fabric validate
{"events": 538, "sessions": 81, "summaries": 34, "valid": true}

$ python -m unittest discover -s tests -p 'test_coordination*.py'
Ran 36 tests ... OK

$ python -m unittest tests.test_mission_compiler
Ran 23 tests ... OK

$ python -m coordination_fabric compile
{"active": 47, "collisions": 0, "stale": 47, "terminal": 35}
```

Hosted lanes after the repair:

| Run | Workflow | Commit | Result |
|---|---|---|---|
| 47545998384 | coordination-fabric (PR #127) | f613f2d | 3.11/3.12/3.13 pass |
| 47546104706 | coordination-fabric (PR #127 final head) | 84330d5 | 3.11/3.12/3.13 pass |
| 47546178383 | coordination-fabric (main push) | 4d46ec5d | success |
| 47546178335 | coordination-maintenance (main push) | 4d46ec5d | success (published `ec62d34`) |
| 47547478919 | coordination-fabric (main push) | 8734fcfa | success |
| 47547478910 | coordination-maintenance (main push) | 8734fcfa | success |
| 47547431594 | coordination-fabric (PR #128) | 619cca7 | pass |
| 47547869034 | coordination-maintenance (schedule) | 26ff22e | success |
| 47548043247 | coordination-fabric (PR #129) | e1a8d0c | pass |
| 47548708232 | coordination-fabric (PR #130) | 3d4d63e | pass |
| 47546484664 | coordination-fabric (PR #126) | 50a5d2d | pass |

The bot published `ec62d348`, `26ff22e`, `14f5122`, `4192107` (among others)
after the merges (each with
`[skip ci]`), which proves the compiled board is advancing again.

### 5.7 Diff and scope discipline

`git diff d258f85..origin/main` (bus, pre-repair to now): 10 files, +322/-50.

- `coordination/events/2026/10/16/` (the pair): **0 changed lines**
- `.github/` (the validator workflow): **0 changed lines**
- `coordination_fabric/`: only the prune grouping hunk (8 lines) - `validate`
  semantics untouched
- `tests/`: only the new regression test (18 lines)
- the rest: the MFFU targets (+14), the repair PLAN/COMPLETE/summary, and the
  regenerated board views

### 5.8 Stale statuses (not breakage)

- Bus PR #124 (`codebuff/source-integrity-plan-20261204`) and #125
  (`codex/mffu-order-gateway-20261204`) still show the pre-repair failure on old
  merge refs. They are stale; a new push re-runs them against repaired main.
- The bus has 29 open PRs, mostly historical claim/plan records from October and
  December; they are not part of this work.

---

## 6. Validator and compiler behavior notes (hard-won)

- `coordination_fabric validate` fails fast; to enumerate all record problems you
  must iterate records yourself (a diagnostic script was used that calls
  `_normalize_event` + `_validate_event` per file and collects exceptions).
- Event acceptance: `schema_version` must be `icarus-coordination-event-v2`, the
  session must exist OR be an orphan terminal receipt (COMPLETE required), the
  type must be one of START/PLAN/CLAIM/HEARTBEAT/WAITING/UPDATE/BLOCKED/HANDOFF/
  RELEASE/COMPLETE/CANCELLED/NOTE, `at_utc` must carry a timezone, `phase` and
  `summary` must be non-empty.
- `paths` with more than one declared repo requires `targets`; `targets` must
  reference declared repos; once present, targets are authoritative.
- `coordination_mode: "cooperative"` is accepted and compiled to `cooperate`.
- `compile` writes `coordination/index.json`, `collisions.json`, `ACTIVE.md`; it
  is deterministic except `generated_at_utc`. It only changes when the projection
  changes, hence view-only timestamp diffs are noise.
- `coordination-maintenance.yml` triggers on push to main for changes under
  `coordination/sessions|events|summaries|owner_status.json|the workflow`, runs
  every 5 minutes (`2-57/5`), validates, optionally prunes, compiles, and pushes
  a `coordination: refresh compiled state retention=0d [skip ci]` commit. It
  resets to `origin/main` inside each retry, so a broken record blocks the whole
  lane for as long as it is on main.
- `coordination-fabric.yml` triggers on PR/push touching `coordination_fabric/**`,
  `coordination/**`, `tests/test_coordination*.py`, `AGENTS.md`, or itself and
  runs the 36 tests, the mission-compiler regression, validate, compile, and a
  collisions-shape assertion on Python 3.11, 3.12, 3.13.
- Path filters matter: the prune fix (#130) changed only
  `coordination_fabric/**` and `tests/**`, so maintenance did not run for it;
  fabric did.

---

## 7. Verification ledger (what was actually observed)

Sections 7.1 and 11 are the canonical records of the numbers; sections 0, 4, 5
and 14 summarize them.

### 7.1 Icarus verify runner

| Check | Command / source | Result |
|---|---|---|
| Hosted matrix | run 47510430039 on b43c7f74 | 19/19 verify jobs green, run 9m21s |
| PR checks today | `gh pr checks 536 -R reppiks490/Icarus` | 30 checks, all pass |
| Receipt verdict | artifact `verify-receipt-json` | passed true, problems [], failed [], skipped ["integrity"] |
| Receipt digest | same artifact | `sha256:ea47f8c0af5d2b319a4f83cf91b43373ebd730b57fc1ba684f9d1203f86e6842` |
| Receipt commit | same artifact | `e451dd26...` (merge commit) |
| Dirty flag | same artifact | false, dirty_chunks [] |
| Targeted tests | `pytest tests_engine/test_verify.py -q` | 48 collected, exit 0 |
| Routing | `python -m icarus_engine.verify --coverage-audit` | 321 files, each once, 5 exclusions |
| Workflow YAML | `yaml.safe_load` | jobs plan/chunk/verify-receipt; main-tip |
| Protection | `gh api .../branches/main/protection` | contexts ["verify-receipt"], strict false, admins false |

### 7.2 Bus repair

| Check | Command / source | Result |
|---|---|---|
| Main validate | `python -m coordination_fabric validate` in `/tmp/oa-main` | 538/81/34 valid |
| Bus tests | `python -m unittest discover -s tests -p 'test_coordination*.py'` | 36 OK |
| Mission compiler | `python -m unittest tests.test_mission_compiler` | 23 OK |
| Compile | `python -m coordination_fabric compile` | active 47, collisions 0, stale 47, terminal 35 |
| MFFU repair | `git diff d258f85..origin/main` | +14 lines, targets only |
| Pair untouched | diff on `coordination/events/2026/10/16/` | empty |
| Workflows untouched | diff on `.github/` | empty |
| PR #126 | `gh pr checks 126` | 3/3 pass; MERGEABLE/CLEAN |
| Prune on live copy | `python -m coordination_fabric prune --days 14` | exit 0, 86 removed, pair + today kept, validate 452 valid |

### 7.3 Things that were NOT verified

- A hosted `verify-main-tip` run (workflow is not on main yet).
- A post-merge verify run on Icarus main (main is still `fd9dd829`).
- Sign-in/browser/visual checks: none of this work touched UI.
- Python 3.10 for the verify runner: CI covers 3.11 for the verify workflow;
  the repo's own matrix covers other versions separately.
- The full `tests_engine` suite locally (deliberately not run; it stalls on
  Windows).

---

## 8. Open issues, blockers and risks

### 8.1 THE ROLLOUT HAZARD: protection is live while #536 is unmerged

`main` requires the context `verify-receipt`, but `.github/workflows/verify.yml`
does not exist on `main` (`gh api .../contents/.github/workflows/verify.yml` ->
404). Consequence: any PR that does not itself add the verify workflow waits
forever for a required check.

Evidence: PR #523 is `mergeStateStatus: BLOCKED` while `mergeable: MERGEABLE`,
with many passing checks and only a non-required Vercel failure (required
contexts are exactly `["verify-receipt"]`). PR #536 is CLEAN because its head
provides the check.

Because `enforce_admins: false`, the owner's admin account can still merge by
bypass. But bots/non-admins cannot. **Fix: merge #536 first.** After that, all PRs
gain the check from `main` and unblock. Do not delete the protection to work
around this unless the owner asks; merging #536 is the intended fix.

### 8.2 Merge order is load-bearing

1. #536 first (adds `verify.yml` to main).
2. Then the main-tip workflow can be dispatched.
3. Other PRs (#523, #525, etc.) then run against a main that provides
   `verify-receipt`.

### 8.3 `integrity` chunk is optional only until 2026-12-31

It is skipped because PR #525 (whole-fabric source integrity) is unmerged. On
2026-12-31 the optional window closes (2026-12-30 is the last accepted skip day);
if #525 is still unmerged, the verify matrix will fail by design.

### 8.4 Bus PR #126 is green but unmerged

Its merge ref `dd9353b` is based on `ec62d34`, six first-parent commits (nine
commits in total) behind current `36475bcf`: three merges plus three board
refreshes on the first-parent line (`8734fcf`, `26ff22e`, `14f5122`, `897a691`,
`4192107`, `36475bc`). A local merge of its head into current main validates 540
events and
compiles, and the branch is MERGEABLE/CLEAN, so merging is safe. It was left open
because the user asked for the check, not the merge.

### 8.5 Bus PRs #124 and #125 show stale red checks

Their merge refs predate the repair. Not broken; re-push or re-run after the next
commit.

### 8.6 The owner's main Icarus worktree is dirty by design

`freebuff/complete-all-icarus-goals` has modified/untracked #516/restart files
(see section 3.2). Never commit, stash, revert or clean them. All work in this
conversation used temp worktrees.

### 8.7 Verify runner known caveat

The receipt records the GitHub **merge commit** (`e451dd26`), not the PR head, on
`pull_request` runs. That is intended and documented in
`docs/ascendancy/SOURCE_VERIFICATION.md`, but any future check that compares the
receipt `commit` to the PR head must allow the merge commit's two parents.

---

## 9. Active workstreams

At the time of writing: **none running**. No CI jobs are pending, no background
processes are required, and no branch is half-pushed. The next actions are all
owner-gated (merge #536) or optional (#126).

Ordered next actions:

1. Merge Icarus PR #536 (owner decision; see 8.1). This is the only blocking item.
2. After merge: wait for the `verify` push run on main, then dispatch
   `verify-main-tip.yml` once and confirm green.
3. Optionally merge bus PR #126.
4. Optionally refresh bus PR #124/#125.
5. Remove temp worktrees when done (optional).

---

## 10. Exact continuation instructions

All commands assume Git Bash on Windows and this environment:

```bash
export GH_PAGER=cat
export PYTHONPATH=.
export PYTHONIOENCODING=utf-8
```

### 10.1 Merge the verify gate (the blocking action)

```bash
# Confirm the current state first
gh pr view 536 --repo reppiks490/Icarus \
  --json number,state,mergeable,mergeStateStatus,headRefOid
gh pr checks 536 --repo reppiks490/Icarus | awk -F'\t' '{print $2}' | sort | uniq -c

# Merge (require owner authorization before doing this)
gh pr merge 536 --repo reppiks490/Icarus --merge

# Verify main moved and the push run started
gh api repos/reppiks490/Icarus/branches/main --jq .commit.sha
gh run list --repo reppiks490/Icarus --workflow verify.yml --branch main --limit 3 \
  --json databaseId,status,conclusion,headSha
```

### 10.2 Run and verify the main-tip alarm (only after #536 is on main)

```bash
gh workflow run verify-main-tip.yml --repo reppiks490/Icarus
sleep 20
gh run list --repo reppiks490/Icarus --workflow verify-main-tip.yml --limit 3 \
  --json databaseId,status,conclusion,event

# Read the tip run's log
gh run view <databaseId> --repo reppiks490/Icarus --log
```

Expected: exit 0 with "is verified by a successful verify run" when a completed
run on exactly main's tip SHA succeeded; exit 0 with "needs no code
verification" for a data-only bot tip, or "has a verify run in progress" for a
pending run; exit 1 with a message when a code tip has no run at all, or only
failed/cancelled runs, on that SHA.

### 10.3 Confirm a main receipt end to end

```bash
gh run list --repo reppiks490/Icarus --workflow verify.yml --branch main --limit 1 \
  --json databaseId,conclusion
gh run download <databaseId> -R reppiks490/Icarus -n verify-receipt-json -D /tmp/receipt-main
# cd first: Windows Python cannot open a literal /tmp/... path
cd /tmp/receipt-main
python - <<'EOF'
import json
d = json.load(open("verify-receipt.json"))
print(d["verdict"], d["dirty"], d["commit"], d["digest"])
EOF
```

The `cd` matters: `/tmp` works in the Git Bash shell but not as a Windows-Python
literal. Alternatively use a `C:/Users/tripl/AppData/Local/Temp/...` path.

### 10.4 Refresh a stale Icarus PR after #536 merges

```bash
# For any PR that predates #536, push an empty commit or rebase onto the new main
# so its merge ref picks up verify.yml, then watch the new check:
gh pr view <n> --repo reppiks490/Icarus --json mergeStateStatus,mergeable
gh pr checks <n> --repo reppiks490/Icarus
```

### 10.5 Bus: merge #126 (optional) or refresh a stale PR

```bash
gh pr view 126 --repo reppiks490/icarus-owner-actions \
  --json state,mergeable,mergeStateStatus,headRefOid
gh pr merge 126 --repo reppiks490/icarus-owner-actions --merge
```

For #124/#125, push any new commit (for example the next `UPDATE` event for the
session) and the `pull_request` trigger rebuilds the merge ref against repaired
main.

### 10.6 Re-run the local checks (from a clean worktree)

If the temp worktrees were cleared, recreate them first. Note that BOTH repos
have a branch named `codebuff/verify-runner-20261205`: in owner-actions it is the
bus claim (PR #126, head `50a5d2d`); the runner is in Icarus (PR #536, head
`b43c7f74`). Do not fetch the runner from the bus clone.

```bash
# Bus
git clone https://github.com/reppiks490/icarus-owner-actions.git /tmp/oa-main
cd /tmp/oa-main && git checkout main

# Icarus (separate clone; the runner branch is NOT in owner-actions)
git clone https://github.com/reppiks490/Icarus.git /tmp/icarus-clone
cd /tmp/icarus-clone
git worktree add /tmp/icarus-verify-20261205 origin/codebuff/verify-runner-20261205
cd /tmp/icarus-verify-20261205 && git log --oneline -1   # must print b43c7f74
```

```bash
# Bus
cd /tmp/oa-main   # or a fresh worktree off origin/main
git fetch origin && git reset --hard origin/main
python -m coordination_fabric validate
python -m coordination_fabric compile
python -m unittest discover -s tests -p 'test_coordination*.py'
python -m unittest tests.test_mission_compiler

# Icarus verify runner
cd /tmp/icarus-verify-20261205
python -m pytest tests_engine/test_verify.py -q
python -m icarus_engine.verify --coverage-audit
python -m icarus_engine.verify --list-chunks
```

### 10.7 If you need to enumerate all invalid bus records

`validate` fails fast. Use a scratch script that mirrors `validate_tree` but
collects per-file exceptions (load sessions with `_validate_session`, normalize
each event with `_normalize_event`, call `_validate_event` with the session set,
and handle orphans separately). This is how the single real failure was isolated
from the two tolerated orphans.

---

## 11. Evidence index (IDs you can look up)

### Icarus

- PR #536, head `b43c7f748e7fc4a554b43eaca607d45797c92e14`
- Verify run `47510430039`; `verify-receipt` job SUCCESS; 19/19 verify jobs
- Receipt digest `sha256:ea47f8c0af5d2b319a4f83cf91b43373ebd730b57fc1ba684f9d1203f86e6842`
- Receipt commit `e451dd26a773f01c34f194234e1c2647029a85a2` (parents `fd9dd829`, `b43c7f74`)
- Main `fd9dd829b1245b6b87ebbe2e905fa4d6ecba8fcd`
- Commits: `721f806d`, `1c73cb02`, `9b93d466`, `b43c7f74`
- Branch: `codebuff/verify-runner-20261205`

### owner-actions

- Main `36475bcf950d283e832f618fe060ff6c16a22fe9`
- Merges: `4d46ec5d99d17366696b6301c8dd7a5068aa3031` (#127),
  `8734fcfa64ddde78c4b8cfc5f4dde09f9ef03a94` (#128),
  `897a6916ecc4020aa39c81f033da3322daf5551b` (#129),
  `36475bcf...` (#130)
- PR #126 head `50a5d2d7b425ef45618532dc098696f226f6a8b7`; merge ref
  `dd9353b672bce99c975f1d28ae1fb57947d6be16` (parents `ec62d34`, `50a5d2d`)
- Runs: `47545998384`, `47546104706`, `47546178383`, `47546178335`,
  `47547431594`, `47547478919`, `47547478910`, `47547869034` (schedule),
  `47548043247`, `47548708232`, `47546484664`
- Bot publishes: `ec62d348`, `26ff22e`, `4192107`
- Bad record commit: `668e536` (2026-12-04T16:21:05Z); first failing run
  `47374942807` (16:21:05Z); last board publish `2026-12-04T16:20:38Z`
- Orphan rule: `58c37e2` (PR #22, 2026-10-16T07:11:11Z)
- Orphan pair: CLAIM `at_utc` 2026-10-16T05:18:00Z, COMPLETE 06:40:00Z, no session
  file in any revision

### Repo paths written or read

Icarus (branch):
```
.github/workflows/verify.yml
.github/workflows/verify-main-tip.yml
icarus_engine/verify.py
icarus_engine/cli.py
pyproject.toml
tests_engine/test_verify.py
docs/ascendancy/SOURCE_VERIFICATION.md
.gitignore
```

Bus (merged):
```
coordination/events/2026/12/04/codex-20261204-mffu-owner-readiness/20261204T163000Z-plan-mffu-owner-readiness.json   (targets added)
coordination/sessions/codebuff-20261205-bus-target-repair.json
coordination/events/2026/12/05/codebuff-20261205-bus-target-repair/20261205T170550Z-plan-bus-target-repair.json
coordination/events/2026/12/05/codebuff-20261205-bus-target-repair/20261205T170820Z-complete-bus-target-repair.json
coordination/summaries/codebuff-20261205-bus-target-repair.json
coordination_fabric/__init__.py                    (prune grouping only)
tests/test_coordination_fabric.py                  (one regression test)
coordination/ACTIVE.md, index.json, collisions.json (regenerated by the bot)
```

PR #126 adds:
```
coordination/sessions/codebuff-20261205-verify-runner.json
coordination/events/2026/12/05/codebuff-20261205-verify-runner/20261205T080339Z-plan-verify-runner.json
coordination/events/2026/12/05/codebuff-20261205-verify-runner/20261205T171158Z-update-merge-refresh.json
```

### This handoff

`docs/agent-handoffs/2026-12-05-codebuff-verify-gate-and-bus-repair-handoff.md`
(uncommitted, in the owner's main worktree).

---

## 12. Pitfalls, gotchas and do-not-do

1. **Do not "fix" the blocked-PR problem by weakening protection.** Merge #536.
   The required context is intentional; the missing workflow is the bug.
2. **Do not touch `.github/workflows/test.yml`.** PR #523 owns it.
3. **Do not commit, stash, revert or clean the owner's main worktree.** Its
   modified/untracked files are another session's #516/restart work.
4. **Do not run the full local `tests_engine` suite.** It stalls on Windows; use
   targeted files.
5. **Do not run `coordination_fabric prune --days N` on a real working tree** to
   test it; it deletes events. Use a copy, as was done here.
6. **Do not rewrite immutable bus events without a trail.** In-place corrections
   were used only for same-day records authored in this conversation, and the
   fact is recorded in the summary plus the commit message. Prefer a correction
   event for anything older.
7. **Do not invent session records or branch names** to silence an orphan warning.
   The terminal-receipt rule exists precisely for pruned/omitted identities.
8. **Do not use `/tmp/...` as a path inside Windows Python.** Use cwd-relative
   paths or `C:/Users/tripl/AppData/Local/Temp/...`.
9. **Do not paste or log tokens.** GitHub Actions Secrets are the only authority.
10. **Do not arm live broker execution or collect provider data.** Execution
    authorization is false for this whole line of work.
11. **Do not push to another session's branch.** Bus claims are per-session; this
    conversation touched only `codebuff/*` branches plus PR #126's own branch,
    which it owns.
12. `gh pr checks` can print "UNKNOWN" transiently after a base move; the REST
    `pulls/<n>` `mergeable`/`mergeable_state` fields are authoritative.
13. The `head_sha` API filter needs the full 40-character SHA; a short SHA returns
    an empty run list with no error. This bit during the first turn.
14. The verify gate is **additive**. `.github/workflows/test.yml` (owned by PR
    #523) still runs its contract/engine/mobile jobs; #536 adds the 17 chunks and
    `verify-receipt`, it does not replace the existing checks.

---

## 13. Short glossary

- **chunk**: one named slice of verification with its own test list, step
  deadline, job deadline and receipt.
- **receipt**: JSON evidence for a chunk or the aggregate; carries status, exit
  code, duration, file count, digest.
- **verify-receipt**: the single aggregate job/check and the artifact name; the
  only required status context on Icarus main.
- **digest-checked assembly**: the aggregate recomputes each part's SHA-256 and
  refuses missing, unknown, edited-after-writing or failed parts.
- **optional_until**: a chunk may record a skip before the date (strictly before);
  from the date it is mandatory.
- **catch-all budget**: `CATCH_ALL_BUDGET = 71`, the reported budget for files
  no chunk claims; exceeding it prints a routing note but does not fail the plan,
  and the files in the bucket still run.
- **tip alarm**: `verify-main-tip`, which checks whether main's code tip has a
  successful verify run on exactly that SHA; data-only tips are exempt and
  pending runs are not alarms, while a failed run always is.
- **terminal receipt / orphan**: an event whose session record is absent; accepted
  only when a COMPLETE receipt exists, and it projects no reservation.
- **reservation / target**: `targets` are `{repo, path}` pairs; they are
  authoritative when present, and later events override earlier ones.
- **collision**: two live sessions reserving overlapping paths in the same repo;
  the compiler reports them in `collisions.json`.
- **maintenance bot**: `coordination-maintenance.yml`, validates -> optionally
  prunes -> compiles -> commits the board with `[skip ci]`.

---

## 14. One-paragraph resume summary

The Icarus chunked verify gate is built, hosted-green (PR #536, 30 checks, receipt
`sha256:ea47f8c0...`, 17 chunks, 321 routed test files, 48 unit tests), and Icarus
main is protected by the single required check `verify-receipt`; the gate is not
merged yet, so other PRs are blocked until it is. The coordination bus was red on
a 2026-12-04 MFFU PLAN with two declared repos and unqualified paths; it now has
evidence-backed Icarus targets (#127), and main validates 538 events with the
maintenance lane publishing again. Two 2026-10-16 events were proven to be valid
terminal orphans (rule `58c37e2`, 2026-10-16T07:11Z) and were deliberately left
untouched; a pre-existing `prune` KeyError on orphans was fixed with a regression
test (#130). The immediate next step is to merge #536, then dispatch
`verify-main-tip`; the bus claim PR #126 is green and awaiting an optional merge.

---

## 15. Postscript at publication (2026-12-11): the gate is live

This section was added when the handoff was published. It records what changed
after the text above was written; sections 0, 2.4, 8.1, 8.2, 9 and 14 describe
the pre-merge state and must be read together with this section.

| Item | State on 2026-12-11 | Evidence |
|---|---|---|
| Icarus PR #536 | **MERGED** 2026-12-06T17:42:41Z; merge commit `ba0027742d4b2cc8d60f1e7ab4fdbe4a5efaa2d5` | https://github.com/reppiks490/Icarus/pull/536 |
| `verify.yml` on main | present | blob `748504b3823b71fb6b53d42904a65c52e8ccc6ba` |
| `verify-main-tip.yml` on main | present | blob `395103d1e69b73029fee02895d72e457092ac406` |
| Protection | unchanged: contexts `["verify-receipt"]`, strict false, admins false | protection API |
| Later main-push verify run (after the merge) | run **48868753993**, success, tip `53fae4c8`, 20:26:08Z -> 20:32:13Z | https://github.com/reppiks490/Icarus/actions/runs/48868753993 |
| Tip alarm | run **48869837739**, success, same tip `53fae4c8`, 20:32:15Z -> 20:32:31Z, job `main-tip` | https://github.com/reppiks490/Icarus/actions/runs/48869837739 |

So acceptance criteria 9 and 10 are now MET: the gate is on main, a main push
verified end to end, and the tip alarm passed on exactly main's tip SHA. The
rollout hazard in section 8.1 is closed. Bus PR #126 remains open (green,
`MERGEABLE`); #127-#130 remain merged.
