# Source verification: `icarus verify`

`icarus verify` answers one question with evidence: **is this commit verified, and what
exactly was verified?** It runs named chunks of work with their own deadlines and writes
a receipt that names the commit, the commands, the durations and the verdict.

It replaces "one job that either goes green or hangs". A hang now costs one chunk, and
the report names the chunk that failed.

## Commands

Run from the repository root:

```bash
python -m icarus_engine.verify                    # every chunk, sequentially, then assemble
python -m icarus_engine.verify --chunk apex       # one chunk, one receipt
python -m icarus_engine.verify --list-chunks      # the plan as JSON (what CI will run)
python -m icarus_engine.verify --coverage-audit   # routing must be exact
python -m icarus_engine.verify --verify-docs      # commit SHAs cited by handoffs exist
python -m icarus_engine.verify --assemble receipts --out verify-receipt.json
python -m icarus_engine.verify --main-tip --branch-sha "$(git rev-parse HEAD)" --runs-json runs.json
```

`icarus-verify` is the console-script alias; `icarus-engine verify ...` forwards to the
same parser.

Exit codes: `0` verified, `1` verification failed, `2` the plan or configuration is wrong.

## What a receipt contains

One JSON file per chunk, plus one assembled file:

- `receipt-<chunk>.json` — commit, ref, dirty flag, Python and platform, budget, the
  exact argv of every command, per-command exit code and duration, the last 60 lines of
  merged output and a SHA-256 of the output that was read (all of it unless a deadline
  killed the command mid-stream, which the receipt records as `timeout`).
- `verify-receipt.json` — the same commit, one row per chunk, the verdict, and the
  digest of every part receipt. `--assemble` re-computes each digest and refuses
  **missing, unknown, edited or failed** chunks, so a cancelled matrix cannot fold into
  "verified". On a workstation a run on an uncommitted tree is allowed and labelled
  "uncommitted tree" (commit unknown) in the assembled receipt and the summary; in CI
  (`GITHUB_ACTIONS=true`) any part with uncommitted changes or no commit is a problem.
  The digest proves a part was not changed after it was written; it is a
  consistency check, not a signature, and anyone who can write the file can recompute
  it. The trust comes from the artifact store and the run that produced it.

The receipt records `git rev-parse HEAD`, not `GITHUB_SHA`: a receipt says what ran, not
what the event claimed. `github_sha` is carried alongside for cross-checking. A
pull-request run checks out GitHub's merge result, so on a PR the receipt's `commit` is
the synthetic merge SHA whose second parent is the PR head; compare `github_sha` or the
PR head when you want the branch commit. The `dirty` flag is sampled when a chunk
starts, so it describes the tree the chunk inherited.

The assembled `dirty` field is tri-state: `true` when any expected chunk reports
uncommitted changes, `false` only when every expected chunk has a receipt that reports
cleanliness, and `null` when no chunk is known dirty but an expected receipt is missing
or a chunk could not observe cleanliness. CI rejects unknown cleanliness, and the
summary labels it `cleanliness unknown`.

## Chunks and timeouts

`CHUNKS` in `icarus_engine/verify.py` is the single plan. CI reads it with
`--list-chunks`, one matrix entry per chunk, and applies each chunk's `timeout_minutes`
to its step. The job deadline is deliberately larger, so a timed-out chunk still uploads
its receipt before the job is cancelled.

Routing is declared, not discovered:

- Every in-plan `tests_engine/test_*.py` and `tests/test_*.py` module belongs to one
  chunk; the **first matching pattern** wins.
- A pattern that matches no file fails `--coverage-audit`. A typo cannot silently shrink
  a chunk.
- The `browser` chunk runs the connections and runtime layout tests plus the
  subsystem connections, workspace dashboard, power and performance tests on
  Ubuntu. CI installs Python and
  Node Playwright, keeps npm dependencies in runner temp, and passes the Node
  Chromium executable to Python through `ICARUS_BROWSER_BINARY`. Local runs
  need both Playwright clients and the Chromium binary installed by Node.
- The `mffu` chunk owns the My Funded Futures integration, policy, journal and
  reconciliation tests on Ubuntu. The earlier `mffu-sdk` chunk owns
  `tests_engine/test_mffu_sdk_preflight.py` on Windows with PowerShell.
  Local runs need the corresponding platform for each chunk. A skipped-only
  module fails verification. Every passing pytest receipt must list its files.
  Only `core` may report an explicit empty list.
  UMBRA labs run with the research suite. The remaining
  fallback tests go to `core`, which has a declared 71-file routing budget.
- `EXCLUDED_TEST_FILES` names modules this plan does not run and the workflow that owns
  each. The audit prints this table. The real evidence catalog and gauges run
  in `engine-evidence-catalog-real.yml` and `engine-evidence-gauges-real.yml`
  against a pinned sibling Engine checkout. `external-nautilus-causal-audit.yml`
  runs the native causal audit using the NautilusTrader 1.221.0 wheel.
  These three workflows run on matching pull request paths or manual dispatch.
  A passing Verify receipt alone gives no result for these conditional checks.

Two chunks are time-boxed, and every optional chunk must carry a deadline:

- `integrity` skips while `icarus_engine/source_integrity.py` is absent (it lands with
  PR #525).
- `handoffs` skips when the clone cannot answer the commit question (no git, or a
  shallow clone).

Both skips **expire on 2026-12-31**: that date is the first red day, so 2026-12-30 is
the last day a skip is allowed. After it the same condition fails the chunk, because a
gate that disappears must not leave the required check green. A shallow clone after the
deadline is fixed with `git fetch --unshallow`, not by editing the deadline. To move a
deadline, change `optional_until` on the chunk and say why in the commit message; a test
refuses an optional chunk with no deadline at all.

To add a chunk: add a `Chunk(...)` entry and nothing else. CI picks it up on the next
push; do not hard-code job names in the workflow.

## The main-tip verifier

`.github/workflows/verify-main-tip.yml` answers the question the push workflow cannot:
**did the commit that is now on main ever pass verification?** It runs after every
`verify` completion on `main`, on a daily schedule, and on demand. It resolves
`commits/main` once and requests `verify.yml` runs for that SHA on `main`.

- **verified** — a completed `success` run exists on exactly the tip SHA;
- **pending** — a run on the tip is queued or in progress, which is not an alarm;
- **exempt** — every file the tip changed is under `data/`, `research/`, `corpus/`,
  `docs/`, `artifacts/` or `automation_intelligence/` **and** none of them is a code
  file by suffix. Both paths of a rename or copy must qualify. The affected path
  count is printed;
- **missing** — no run touches a code tip at all (for example a `[skip ci]` title) —
  fails;
- **failed** — runs exist but none succeeded, including a cancelled run — fails.

The exemption exists because this repository receives data and federation packet
commits every few minutes; an alarm that is always red is not an alarm. It fails
closed when the commit response names another SHA, the changed files are missing
or malformed, the list reaches the API's 300-file limit, or an affected path is
outside the allowed prefixes or has a code suffix. A failed workflow runs API
request fails the check so it cannot be mistaken for an empty run history.

The rule lives in `check_main_tip()` and is unit-tested against fixtures, so the alarm
does not depend on parsing `gh` output in YAML. The workflow fetches the tip commit's
changed files and passes them with `--commit-json`.

## Branch protection

`main` requires the single aggregate check `verify-receipt`. It is one check on purpose:
the chunks are evidence, the aggregate is the verdict. If a chunk fails, the aggregate
fails, and the receipt names the chunk.

Required-check state is repository administration, not code. To inspect or change it:

```bash
gh api repos/reppiks490/Icarus/branches/main/protection
```

`enforce_admins` is left `false` so the owner can always land an urgent repair; that is a
deliberate single-owner exception, not a gap. Required reviews are not enabled because a
solo owner cannot approve their own pull request.

### Rollout order

Merge the pull request that introduces `verify.yml` **before** other open pull requests.
A PR whose head does not contain the workflow cannot run its check, so a required check
that predates it can only be satisfied by the admin bypass. Once `verify.yml` is on
`main`, a push to an older PR (or a rebase onto `main`) gives it the check; the GitHub
UI shows the bypass button until then.

Until `test.yml` is narrowed, a pull request runs the engine suite twice: once there and
once in the verify chunks. That duplication is the price of switching gates without a
window where nothing verifies. Narrowing `test.yml` is a separate change; this runner
does not edit it.

## What it does not do

- No Windows chunk. The Windows matrix (including its restart path) stays in `test.yml`;
  adding the missing `timeout-minutes` there belongs to the PR that owns that file.
- No network, no provider calls, no live broker authority, no execution authorization.
- It does not prove the tests are *right*; it proves which ones ran, on which commit, and
  whether they passed.
