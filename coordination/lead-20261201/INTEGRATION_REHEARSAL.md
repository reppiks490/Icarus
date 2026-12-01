# Integration rehearsal — 2026-12-01

Status: **SCRATCH ONLY — no worker branch was checked out, modified, merged or
pushed; `main` was not written.** This rehearsal tests whether the three
published code lanes can be combined and whether G3 can be closed at merge time.
It is evidence for an owner-authorized PR, not a merge authorization.

## Method

Reproducibility: a read-only bundle of the remote-tracking refs was fetched
into `/tmp` so the source worktree's Git config was not changed. Scratch base:
`main` `368ca57f` (tree `f0c7b951…`). Merge order and result:

| Step | Input | Scratch commit | Result |
|---|---|---|---|
| 1 | INTEGRATION `17c29054` | `37931ec3` | clean |
| 2 | RELIABILITY `05b5a4fd` | `e39ef7cd` | clean |
| 3 | DATA `7509fbe4` | `236f09f2` | **10 conflict paths**, resolved in DATA's favor in scratch |
| 4 | G3 index + initial union | `13730904` | scratch-only reconciliation |
| 5 | G3 order-preserving test | `5e657c67` | order-preserving index test |
| 6 | G3 full relay-stage widenings | `0fd5f946` | relay compatibility |
| 7 | G3 bearer correction | `7add9c8e` | final patch commit |

The `214500` bus event names `13730904` as the initial G3 union; `215500`
records the first relay proof; `220500` records the 12+ bearer correction. The
shipped `G3_TEST_WIDENING.patch` is generated from `236f09f2..7add9c8e`.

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
   `sessions[].summary_record` and `events[]`, and compared events in the
   index's timestamp order (not an unordered set); the exact diff is
   `G3_TEST_WIDENING.patch`.

After G3:

| Check | Result |
|---|---|
| Merged DATA/discovery/readiness/bus/catalog | **234 passed** |
| Merged RELIABILITY four suites | **22 passed** |
| Merged INTEGRATION audit | **42 passed** |
| Cross-lane runtime/plant/data-contract smoke | **96 passed, 1 skipped** |
| Merged `coordination/bus` validate | **valid: 2 sessions, 13 events, 2 summaries** |

## Full four-lane relay stage

A second scratch mirror combined all four lanes in the repository mirror layout
`coordination/bus/{sessions,summaries,events}` (not the canonical bus root):
**4 sessions, 27 events, 2 summaries** before the appended relay event (28 after),
with the v2 index regenerated. The DATA compatibility suite measured **3 failed /
3 passed**:

- RELIABILITY's session omits the optional `publication_channel` and
  `canonical_bus` extras that the test required.
- The event enum omitted canonical `PLAN` and `WAITING` types.
- The bearer regex flagged the literal prose `Authorization: Bearer
  push-secret` as a credential.

The test now accepts optional session extras, includes `PLAN`/`WAITING`, and
requires a 12+ character bearer token. The full mirror then measured **6 passed**.
The final patch is `236f09f2..7add9c8e`, SHA-256
`755663fb73ecbf063073caf8c44aaa1f371c9575c59413e4ef4e8c32dadbb107`; it covers
both the code-merge index change and these relay-stage checks.

The same merged tree then ran the full non-browser engine suite: **4,437
passed, 27 skipped, 0 failed** of 4,464 selected; 124 browser tests excluded.
See `MERGED_SUITE_2026-12-01.md` and `MERGED_SUITE.json`.

## What this proves, and what it does not

**Proves:** the three published code lanes can be merged in this order without
code conflicts after the DATA resolution; the only merge-time test failure is
G3; the v2 index plus the order-preserving index-test union makes the merged
discovery suite green; the merged bus mirror validates; and the full four-lane
relay mirror passes the widened compatibility suite 6/6.

**Does not prove or authorize:** a real merge, exact-head CI, the full 4,000+
test suite, a green browser gate (the real-Chromium run is 120 passed, 1
skipped, 3 failed of 124), Windows, provider calls, phone pairing, or a live
restart. The scratch conflict resolution is not a substitute for the owner's
merge decision. The owner must apply `G3_TEST_WIDENING.patch` with the merge
and rerun the compatibility suite on the actual relay tree.

The browser harness was executed despite the prior “Chromium unavailable”
limitation. Its dashboard failure reproduces on clean `main`; the power failures
are order/timing and also reproduce on `main` in a cross-file sequence. No merge
regression is confirmed. See `BROWSER_VERIFICATION_2026-12-01.md`.

No force push, no automatic merge, no write to `main`, and no worker branch was
modified. `execution_authorized=false` and
`production_decision_authorized=false` remain unchanged.
