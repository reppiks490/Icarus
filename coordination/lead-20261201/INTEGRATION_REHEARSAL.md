# Integration rehearsal — 2026-12-01

Status: **SCRATCH ONLY — no worker branch was checked out, modified, merged or
pushed; `main` was not written.** This rehearsal tests whether the three
published code lanes can be combined and whether G3 can be closed at merge time.
It is evidence for an owner-authorized PR, not a merge authorization.

## Method

The workspace worktree is owned by another Linux user and Git refuses a direct
fetch from it. Global Git config was not changed. A read-only bundle was created
from this repository's remote-tracking refs and fetched into `/tmp`:

```bash
git bundle create /tmp/icarus-rehearsal.bundle \
  refs/remotes/origin/main \
  refs/remotes/origin/freebuff/4b0cdcfc958932111f212294 \
  refs/remotes/origin/freebuff/4b49acd7fe3c1274dd3f3872 \
  refs/remotes/origin/freebuff/ec5684fd0f1022bdd8ab016d
```

Scratch base: `main` `368ca57f` (tree `f0c7b951…`). Merge order and result:

| Step | Input | Scratch commit | Result |
|---|---|---|---|
| 1 | INTEGRATION `17c29054` | `37931ec3` | clean |
| 2 | RELIABILITY `05b5a4fd` | `e39ef7cd` | clean |
| 3 | DATA `7509fbe4` | `236f09f2` | **10 conflict paths**, resolved in DATA's favor in scratch |
| 4 | G3 index + test union | `13730904` | scratch-only reconciliation |

The DATA conflicts are the expected consequence of `main` reverting
`6c377c33` while DATA builds on it. They are not a surprise worker collision,
but they are material and must be disclosed in any merge PR.

Conflict paths (all resolved by taking DATA's side in scratch, because that is
the deliberate re-apply of the reverted repair):

```
coordination/bus/sessions/freebuff-20261201-data-worker-1.json
coordination/bus/summaries/freebuff-20261201-data-worker-1.json
docs/audits/DATA_PROVIDER_READINESS_20261201.md
docs/icarus/CAPABILITY_DATA_DISCOVERY_REGISTRY.md
icarus_engine/discovery_registry/contracts.py
icarus_engine/discovery_registry/federation.py
icarus_engine/discovery_registry/policy.py
tests_engine/test_discovery_registry_contracts.py
tests_engine/test_discovery_registry_federation.py
tests_engine/test_discovery_registry_policy.py
```

## Test results

Before G3, on the merged scratch tree:

| Suite | Result |
|---|---|
| DATA/discovery/readiness/bus/catalog | **233 passed, 1 failed** |
| RELIABILITY four suites | **22 passed** |
| INTEGRATION audit | **42 passed** |

The sole failure was
`tests_engine/test_coordination_bus_records.py::test_index_lists_every_mirrored_record`:
the DATA `INDEX.json` is v1/single-session while the merged mirror has two
sessions and thirteen events. There were no code or runtime failures.

G3 was then applied **in scratch only**:

1. Regenerated the index:
   `python -m icarus_control.integration_audit index --mirror coordination/bus --out coordination/bus/INDEX.json`
   → `2 sessions, 13 events`; `integration_audit validate` → valid, 2
   sessions / 13 events / 2 summaries.
2. Widened the index assertion to union `sessions[].session_record`,
   `sessions[].summary_record` and `events[]`; the exact diff is
   `G3_TEST_WIDENING.patch`.

After G3:

| Check | Result |
|---|---|
| Merged DATA/discovery/readiness/bus/catalog | **234 passed** |
| Merged RELIABILITY four suites | **22 passed** |
| Merged INTEGRATION audit | **42 passed** |
| Cross-lane runtime/plant/data-contract smoke | **96 passed, 1 skipped** |
| Merged `coordination/bus` validate | **valid: 2 sessions, 13 events, 2 summaries** |

## What this proves, and what it does not

**Proves:** the three published code lanes can be merged in this order without
code conflicts after the DATA resolution; the only merge-time test failure is
G3; the v2 index plus the index-test union makes the merged discovery suite
green; the merged bus mirror validates.

**Does not prove or authorize:** a real merge, exact-head CI, the full 4,000+
test suite, the hosted 88 dashboard-browser ids, Windows, provider calls, phone
pairing, or a live restart. The scratch conflict resolution is not a substitute
for the owner's merge decision. The relay-stage widenings (RELIABILITY session
extras and the bearer-token regex) are **not exercised by this code merge**:
RELIABILITY's records live in `coordination/outbox/`, not `coordination/bus/`.
Those remain relay-time checks in `OWNER_ACTIONS.md` §A3.

No force push, no automatic merge, no write to `main`, and no worker branch was
modified. `execution_authorized=false` and
`production_decision_authorized=false` remain unchanged.
