# DATA lane review — `freebuff/icarus-data-readiness-audit`

Audited branch tip: `47c1ab68` against the measured lineage head `3b5eb8b`.
Selected test update: 218/218 passed after the Windows path assertion was
normalized with `.as_posix()`. The initial failure was test portability, not an
index/record mismatch; see `DATA_TESTS.md`.
Scope: **13 commits, 30 paths, +3,062 / −75** (`git diff --shortstat 3b5eb8b...47c1ab68`).
All 13 commits are by `Buffy (Freebuff)`, between `2026-12-01T18:29:04Z` and
`2026-12-02T03:58:38Z`. This is a diff and committed-evidence review, not a
reproduction of the lane's test runs: the branch is not checked out in this
worktree, so no lane test result is claimed here.

## Commit groups

| Group | Commits | Intent |
|---|---|---|
| Ownership, licensing, production-data gate | `4bcb062b`, `38340a4e`, `d1f56d0e` | Pin provider ownership for owner-standby receipts; require cited evidence for licence/ToS qualification; close the store boundary so an asserted production policy needs a persisted qualification event. |
| Catalog binding and replay integrity | `41737dbf`, `26c73901`, `b6a4fc69`, `d59476c9`, `15987ff8` | Harden discovery lineage, make readiness truthful, re-resolve persisted links, bind readiness to the catalog, derive link bindings from the recorded candidate URL, and attach licensing to readiness with a real-catalog round trip. |
| Licensing projection and readiness semantics | `30a25c2a`, `165846b4`, `7509fbe4` | Make the licensing projection self-evidencing, require a linkable operation before readiness advances, and record licensing as a stance rather than an authority grant. |
| Pass 4/5 catalog admission and provenance | `cdfd76f6`, `47c1ab68` | Quarantine malformed catalog entries, make all 1,097 well-formed GETs linkable, reject binding/location forgery, add the catalog census, and compare receipt `endpoint_count` with the raw catalog count. |

The chain is a sequence of audits and corrections, not one feature commit: pass
records explain earlier false claims and the later repairs. That history is
useful evidence, but the earlier pass counts (226, 234, 249) are not the final
state; the lane records 259 at pass 5.

## Path inventory

### Engine — 6 files, +631 / −43

| Status | Path | Change |
|---|---|---|
:---:|---|---:|
| M | `icarus_engine/discovery_registry/contracts.py` | +21 / −5 |
| M | `icarus_engine/discovery_registry/federation.py` | +432 / −27 |
| A | `icarus_engine/discovery_registry/licensing.py` | +148 / −0 |
| M | `icarus_engine/discovery_registry/policy.py` | +14 / −11 |
| M | `icarus_engine/discovery_registry/service.py` | +3 / −0 |
| M | `icarus_engine/discovery_registry/store.py` | +13 / −0 |

The four paths `icarus_engine/audit/run.py`,
`icarus_engine/discovery_registry/store.py`, `icarus_engine/events/calendar.py`
and `icarus_engine/trainers/run.py` also change on another lane; `store.py` is
the only DATA engine path directly in that overlap set.

### Config and documentation — 3 files

| Status | Path | Change |
|---|---|---|
:---:|---|---:|
| A | `config/provider_licensing.json` | +97 / −0 |
| M | `docs/audits/DATA_PROVIDER_READINESS_20261201.md` | +310 / −14 |
| M | `docs/icarus/CAPABILITY_DATA_DISCOVERY_REGISTRY.md` | +76 / −4 |

### Tests — 8 files, +1,350 / −9

| Status | Path | Change |
|---|---|---:|
| M | `tests/test_catalog_registry_ingest.py` | +1 / −1 |
| A | `tests_engine/test_coordination_bus_records.py` | +168 / −0 |
| M | `tests_engine/test_discovery_registry_contracts.py` | +40 / −1 |
| M | `tests_engine/test_discovery_registry_federation.py` | +491 / −7 |
| A | `tests_engine/test_discovery_registry_licensing.py` | +121 / −0 |
| M | `tests_engine/test_discovery_registry_policy.py` | +36 / −0 |
| M | `tests_engine/test_discovery_registry_store.py` | +51 / −0 |
| A | `tests_engine/test_provider_readiness.py` | +442 / −0 |

Three test files are new; five are modified. The names show coverage of the
new behaviors (endpoint-count provenance, GET-only linking, exact-route
precedence, forged link rejection, ledger tampering, store qualification), but
presence is not execution. One test is explicitly data-dependent:
`test_real_committed_receipts_project_consistently` asserts the committed
receipts match the committed catalog and expects 10 matched endpoint counts.

### Coordination — 13 files, +598 / −5

| Status | Path |
|---|---|
:---:|---|
| A | `coordination/bus/HANDOFF.md` |
| A | `coordination/bus/INDEX.json` |
| A | `coordination/bus/events/2026/12/20261201T183000Z-update-data-post-audit-corrections.json` |
| A | `coordination/bus/events/2026/12/20261201T183200Z-complete-data-post-audit.json` |
| A | `coordination/bus/events/2026/12/20261201T184400Z-claim-data-hardening-pass-2.json` |
| A | `coordination/bus/events/2026/12/20261201T184600Z-complete-data-final-pass2.json` |
| A | `coordination/bus/events/2026/12/20261201T185900Z-claim-data-hardening-pass-3.json` |
| A | `coordination/bus/events/2026/12/20261201T190500Z-complete-data-final-pass3.json` |
| A | `coordination/bus/events/2026/12/20261202T025730Z-update-data-pass4-catalog-binding.json` |
| A | `coordination/bus/events/2026/12/20261202T032630Z-claim-data-pass5-receipt-catalog-provenance.json` |
| A | `coordination/bus/events/2026/12/20261202T035500Z-complete-data-pass5-receipt-provenance.json` |
| M | `coordination/bus/sessions/freebuff-20261201-data-worker-1.json` |
| M | `coordination/bus/summaries/freebuff-20261201-data-worker-1.json` |

These are **LOCAL_MIRROR_ONLY** records. The lane explicitly discloses that the
canonical bus was read-only from its workspace and that its first push defaulted
to the starting branch, advancing `origin/main` before a revert. Do not treat
this directory as a canonical-bus publication.

## Claim/evidence review

### What the code actually enforces

- **GET-only linking.** `links_for` skips every operation whose method is not
  `GET`. The catalog's six POST operations cannot become provider links or
  access events. Exact literal routes dominate one-segment templates, so a
  POST-only path is not re-read as a GET path parameter.
- **Operation-level replay checks.** `evidence_events` re-resolves each stored
  link against the current catalog, requires the operation to still be a GET
  with the same path, recomputes the HTTPS origin and candidate path, requires
  the stored binding set to equal the current catalog binding set, and
  re-derives the query values from the recorded candidate URL. A rewritten
  `query_match`, an empty binding set, a cross-variant value or a repointed
  location does not emit `ACCESS_TESTED`.
- **Production-data gate.** A `Candidate` in
  `ALLOWED_PRODUCTION_DATA` must have a qualification state at or past
  `LICENSE_TOS_CHECKED`, recorded `license_state` and `tos_state`, and a
  non-empty `evidence_ref` is required when entering `LICENSE_TOS_CHECKED`.
  `PolicyDecision` in that state must carry licence/ToS details, and the store
  requires a persisted `LICENSE_TOS_CHECKED` event before accepting the
  candidate.
- **Readiness is a projection.** `ProviderFederator.readiness()` reports
  `collection_fresh`, `ready`, receipt hashes and clocks, blocker counts,
  catalog census and licensing stances. `ready` requires a fresh, substantive,
  page-bearing collection and at least one verified operation that is still a
  linkable GET with no recorded blocker. It is not authentication, entitlement,
  collection liveness or execution authority. `execution_authorized` and
  `production_decision_authorized` remain `False`.
- **Licensing ledger.** `config/provider_licensing.json` covers exactly the 11
  collector providers. Every entry is `review: OUTSTANDING`,
  `production_data: NOT_AUTHORIZED`, `redistribution: UNKNOWN`,
  `raw_persistence: ENCRYPTED_ARTIFACT_ONLY`; there are **no reviewed entries**
  and no evidence citations. The loader rejects unknown vocabulary, duplicate
  keys, oversized files, false/missing authority flags, a reviewed entry
  without evidence, and an authorized production entry without a completed
  review plus evidence. A stance never changes `ready`.
- **Catalog accounting.** The branch counts 1,105 raw operations: 1,099 GET and
  6 POST. Two malformed Quiver GET routes are quarantined, leaving 1,103
  admitted and 1,097 linkable GETs. Duplicate ids and provider/id identity
  mismatches fail the catalog closed; malformed ids, parameters and paths are
  quarantined and censused rather than silently dropped.
- **Receipt provenance.** Each `COLLECTED_PARTIAL` receipt must declare an
  integer `endpoint_count`; missing/negative/boolean counts and counts smaller
  than the verified-operation set are malformed. A known mismatch against the
  raw catalog blocks `ready` and `ACCESS_TESTED` without erasing
  `collection_fresh`. I independently read the committed catalog and
  receipts: the raw counts are alpaca 17, eodhd 88, fmp 230, fred 31,
  intrinio 248, massive 148, quiver 40, tickstream 33, tiingo 29 and twelve
  185, exactly the ten counts recorded by the receipts. Bybit has no collection
  count because it is owner-standby.

### What is recorded, not independently established

- **Credential and authentication status.** The readiness document's
  "nine providers missing a credential" and "intrinio presents a credential
  and fails authentication" are readings of committed receipt fields, not live
  probes. The code deliberately treats `credential_present` as a boolean flag,
  never as authentication or entitlement. No provider was called here, no
  credential value was read, and the GitHub Actions secret plane was not
  available to this audit.
- **Freshness.** `receipt_fresh` is computed against the receipt clock and a
  six-hour boundary. It proves the receipt is recent relative to that clock,
  not that the provider is live or that a new collection would succeed.
- **Licensing and ToS.** The ledger records stances, and every stance is
  outstanding/unknown. The production-data gate accepts non-empty licence/ToS
  strings and a non-empty evidence reference; it does not validate a contract,
  a URL, a reviewer identity or legal scope. A recorded citation is therefore
  structural evidence, not a completed rights review.
- **Endpoint-catalog provenance.** Section 2's "no provenance defect" applies
  to the separate `provider-corpus.json` and `corpus-consumption.json`
  artifacts, whose embedded receipt hashes are internally consistent. The
  endpoint catalog's own source pins are a different surface: four providers
  have provenance entries but the three declared source files
  (`openapi.yaml`, `massive-openapi.json`, `intrinio-openapi.json`) are not
  committed, so `provenance_verified` remains empty. Sections 6 and 9 say this;
  a reader quoting only section 2 would overstate catalog provenance.
- **Test counts.** The lane records 226, 234, 249 and 259 passing at successive
  passes. The test functions and data-dependent assertions are present, but
  this audit did not execute them because the branch is not checked out.
- **Bus delivery.** The lane's own records say the canonical bus was
  read-only, the push defaulted to the starting branch and advanced
  `origin/main` before a revert, and the local mirror is not visible to
  canonical-bus readers. That is an explicit delivery limitation, not a
  successful federation publication.

### Boundary and credential check

A diff-wide search for `execution_authorized`, live-broker/arming, Alpaca,
secret, credential and order-submission terms found only policy text, boolean
`execution_authorized: false` fields, credential-presence flags and refusal
language. No credential value, live arming, broker submission or execution
authority is introduced. The licensing config explicitly sets both authority
flags false. `provider_licensing.json` contains no secret values.

## Risks and limits

1. **Readiness labels can be over-read.** `ready` means "this receipt view
   could reach the access gate", not "safe to collect" or "licensed". The docs
   say this repeatedly, but consumers must not collapse `ready`,
   `collection_fresh`, `credential_present` and authority into one status.
2. **Evidence references are presence checks.** The production gate does not
   verify the cited evidence, and the licensing ledger has no reviewed entry.
   A legal/ToS review remains external and unproven.
3. **Catalog source pins remain unverified.** The 10/10 endpoint-count match is
   strong accounting evidence, but the endpoint catalog itself is not
   cryptographically tied to committed vendor sources here. An
   operator-supplied `provenance_dir` can verify them, but that did not happen
   in this repository.
4. **Real-data tests are coupled to committed receipts/catalog.** A future
   receipt or catalog edit can change the "10/10" expectation; the test suite
   is evidence for this snapshot, not a standing provider guarantee.
5. **Four overlapping engine paths.** DATA touches a subset of the same files
   as RELIABILITY/SCIENCE; a wholesale branch merge would create avoidable
   conflicts and could mix unrelated hardening.
6. **Local bus mirror.** The coordination records are useful local evidence but
   are not canonical-bus-visible and should not be merged as if they were the
   canonical record.
7. **Test execution gap.** This review did not run the lane's 259 tests; the
   branch must be checked out and its suite run before a port decision.

## Owner decision

**Port the DATA engine/config/tests as a reviewed unit, not the branch
wholesale.** The code is bounded, offline, fail-closed and materially improves
catalog/link/readiness integrity. Before porting:

1. Check out `47c1ab68` in an isolated worktree and run the lane's own
   `259`-test set, including the real-catalog/receipt tests.
2. Resolve the four shared engine paths against RELIABILITY/SCIENCE; keep the
   DATA changes to `discovery_registry` scoped and do not mix them with the
   other lanes' unrelated edits.
3. Keep `config/provider_licensing.json` and the docs, but archive the local
   bus mirror rather than publishing it as canonical.
4. Keep every authority flag false and leave credential, authentication,
   entitlement, ToS, production-data and endpoint-catalog source pins as
   explicit external blockers.
5. If the discovery registry is not on the current roadmap, archive the lane
   explicitly; do not describe the tested HEAD packet as covering this work.

VERDICT: PORT-WITH-VERIFICATION — coherent, security-positive DATA hardening; not mergeable wholesale, not live-authorized, and its lane tests were not run in this audit.
