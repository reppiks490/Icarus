# verify-receipt producer: what the repository actually does (2026-12-07)

Branch: `freebuff/verify-receipt-producer`
Base: `efc30f7e` (fetched remote `main`)
Execution boundary: unchanged. `execution_authorized=false` in
`config/chat_automation_inventory.yaml`; no merge, no push to main, no branch
protection change, no credentials read, no live arming, no provider calls.

## The claim, checked against the repository

The work order that produced this branch said `main` requires a `verify-receipt`
check and that no workflow on `main` produces it, so PR #536 must merge first.
That was true before #536 landed. It is not true of the current tip:

| Claim | Verified state at `efc30f7e` |
| --- | --- |
| Required check name | `verify-receipt` (`.github/workflows/verify.yml`, job id and `name:` both `verify-receipt`) |
| Producer on `main` | Yes. A fresh `git fetch origin main` returns exactly `efc30f7e`, and `.github/workflows/verify.yml` is present in that commit |
| #536 | Already merged. `ba002774` ("feat: add the chunked icarus verify runner, its gate and a main-tip alarm (#536)") is an ancestor of remote `main` |
| Where the check runs | `pull_request` (all branches), `push` to `main`, `workflow_dispatch` |
| Evidence artifact | Per chunk: `verify-part-<chunk>` from `receipts/`. Aggregate: `verify-receipt-json` from `verify-receipt.json`, retained 90 days |
| Verdict owner | The `verify-receipt` job only. It downloads `verify-part-*` with `merge-multiple: true` and runs `python -m icarus_engine.verify --assemble receipts --out verify-receipt.json` |
| Fail-closed behavior | `--assemble` refuses missing, unknown, edited, failed or expired-skip chunks, so a cancelled matrix cannot fold into `verified` |

So there is no missing producer to write, and writing a second pipeline would
create two owners for one verdict. The gap that remains is not a workflow: it is
that nothing in the test suite pinned the producer, so a rename of the job (or of
its `name:`) would silently retire a required check. That is what this branch
adds.

## What this branch changes

- `tests_engine/test_verify.py`: two tests with no YAML dependency.
  - `test_branch_protections_required_check_has_exactly_one_producer` scans every
    `.github/workflows/*.yml` for a job publishing the name `verify-receipt` and
    requires exactly one: `verify.yml`. A renamed job fails this test instead of
    quietly removing the required check.
  - `test_the_verify_workflow_plans_chunks_and_assembles_their_receipts` pins the
    wiring branch protection depends on: triggers (`pull_request`,
    `push` to `main`), the plan job's `--github-matrix` output consumed by the
    chunk matrix, the `verify-part-<chunk>` upload path, and the aggregate job's
    `needs`, `if: always()`, download pattern, assemble invocation and artifact
    name.
- This handoff and the owner checklist below.

It does not add a workflow, a job, a script, a dependency, a secret, or a change
to any existing workflow. It does not touch `config/chat_automation_inventory.yaml`.

## Local evidence (commands actually run)

```bash
python -m icarus_engine.verify --coverage-audit
# routing: 330 test files, every one claimed exactly once
# routing: chunk 'core' holds 75 files, above its 71-file budget ... (not a gate)
# routing: excluded tests/... (5 entries, each printed with its owning workflow)
# exit 0

python -m icarus_engine.verify --github-matrix
# chunks={"include":[{"name":"integrity",...},{"name":"handoffs",...}, ... 17 chunks ]}
# exit 0

python -m pytest tests_engine/test_verify.py tests_engine/test_verify_evidence.py
# 60 passed
```

The workflow file itself was read line by line and its contract asserted by the
new tests. `--coverage-audit` and `--github-matrix` are the exact commands the
`plan` job runs, and they exit 0 here.

The new producer test was also falsified once, so it is not vacuous: renaming the
aggregate job's `name:` to `verify-receipt-renamed` makes it fail with
`assert [] == [('verify.yml', 'verify-receipt')]`, and restoring the file makes it
pass again. A rename can therefore no longer retire the required check silently.

### What the local run cannot prove, and one local red

In a clone holding only `main`'s history, `python -m icarus_engine.verify --chunk
handoffs` exits 1:

```text
docs/agent-handoffs/2026-12-04-restart-safety-hardening.md:145 cites 5eed0659..., which is not an object in this repository
== handoffs: failed - 0.3s
```

That is a clone artifact, not a main-branch failure. The doc cites PR #485's
draft head, which is the tip of the live branch
`codex/icarus-cloud-readiness-20261026`. After fetching that branch here,
`python -m icarus_engine.verify --verify-docs` exits 0 with "11 commit claim(s)
checked in 1 path(s)", and the same holds for the two `codebuff/*` branches cited
by the other handoff. CI checks out with `fetch-depth: 0`, which fetches
`+refs/heads/*` and tags, so a CI checkout contains the same refs.

Consequence for the owner, not fixed here because those handoffs belong to other
workstreams: **a handoff that cites a commit reachable only from a branch keeps
the `handoffs` chunk green only while that branch exists.** If
`codex/icarus-cloud-readiness-20261026` (or another cited branch) is deleted
while #485 stays unmerged and the doc keeps the citation, `verify-receipt` goes
red on every pull request. The owner-side fix is either to merge #485, retire the
citation, or mark the claim with the `<!-- verify-docs: historical -->` marker;
none of those belong to this branch.

The check going green in Actions cannot be proven from a workstation. That
requires a real `verify` run on this head: plan, all 17 chunk jobs, and the
aggregate.

## Owner checklist

1. **Merge order.** There is nothing to merge first: #536 is already on `main`
   (`ba002774`) and this branch is based on fetched remote `main` at `efc30f7e`.
   The old "merge #536 before everything else" order is satisfied. Merge this
   branch whenever convenient; it touches no workflow.
2. **Watch in CI.** One run named `verify` appears on the PR. Confirm:
   - `plan` passes and its `chunks` output is non-empty;
   - all 17 `chunk / <name>` jobs upload `verify-part-<name>`;
   - `verify-receipt` completes; a failure there names the chunk in the receipt
     artifact `verify-receipt-json`;
   - the `handoffs` chunk resolving citations assumes the branch above still
     exists (see the risk above);
   - the two new tests run inside their existing chunk; they add no chunk or
     workflow.
3. **Do not** treat a green run of `test.yml` alone as the required check: the
   required check is `verify-receipt`, and the receipt is the evidence.
4. **Deadline to remember.** The `integrity` and `handoffs` chunks are optional
   only until 2026-12-31; after that a skip fails the aggregate. That date is
   unchanged by this branch.

## What remains unproven

- That GitHub Actions executes these two workflows successfully on this head.
  The YAML was read and its contract asserted, but no Actions run exists for this
  branch yet.
- The state of branch protection. It is repository administration, not code; it
  was not read (no credentials) and not modified. The check name is asserted
  against `verify.yml`, not against the live protection object.
- That the `handoffs` chunk passes in CI. With the cited branch fetched it passes
  locally, but that the CI checkout fetches every head is an inference from
  `fetch-depth: 0`, not an observation of a run.
