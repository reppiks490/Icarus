# DATA audit — provider readiness, corpus provenance, adapter taxonomy, licensed data

Worker: DATA worker 1 of 4 (session `freebuff-20261201-data-worker-1`).
Branch: `freebuff/4b0cdcfc958932111f212294`. Publication channel and the
one push incident are disclosed in section 7.
Audit clock: 2026-12-01T18:18Z. Repository head observed at audit start: `c9bf2c4e`.
Method: offline reads only — committed receipts, committed catalogs, committed
pins, and the repository's own consumers. No provider request was made, no
credential was read, no collection was triggered, and no broker/live path was
touched. `execution_authorized=false` throughout.

This note distinguishes what was **observed**, what was **repaired**, and what
remains an **external blocker**. Nothing here qualifies a provider, a feed, a
model or a strategy.

## 1. Provider readiness (observed)

Source: `automation_intelligence/provider_collection_v1/latest/*.json` as
committed at `c9bf2c4e`. These are the collector's own records; they are not
refreshed by this audit. "Age" is relative to the audit clock, so staleness is a
property of the snapshot time, not a new provider failure.

| Provider | Stored status | Credential present | Pages | Verified ops | Age |
|---|---|---|---|---|---|
| massive | `BLOCKED_MISSING_CREDENTIAL` | no | 0 | 0 | > 6 h |
| twelve | `BLOCKED_MISSING_CREDENTIAL` | no | 0 | 0 | > 6 h |
| fmp | `BLOCKED_MISSING_CREDENTIAL` | no | 0 | 0 | > 6 h |
| eodhd | `BLOCKED_MISSING_CREDENTIAL` | no | 0 | 0 | > 6 h |
| tiingo | `BLOCKED_MISSING_CREDENTIAL` | no | 0 | 0 | > 6 h |
| quiver | `BLOCKED_MISSING_CREDENTIAL` | no | 0 | 0 | > 6 h |
| fred | `BLOCKED_MISSING_CREDENTIAL` | no | 0 | 0 | > 6 h |
| alpaca | `BLOCKED_MISSING_CREDENTIAL` | no | 0 | 0 | > 6 h |
| tickstream | `BLOCKED_MISSING_CREDENTIAL` | no | 0 | 0 | > 6 h |
| intrinio | `BLOCKED_AUTHENTICATION` | yes | 0 | 0 | > 6 h |
| bybit | `STANDBY_PREFERRED_OWNER` | no | — | — | no clock |

Interpretation:

- Nine credentialed providers have no key in this repository's Actions plane.
  Missing credentials are an **external blocker**, per the standing rule; they
  are not relabeled as success and no key was sought.
- `intrinio` presents a credential and still fails authentication. Credential
  presence is therefore not authentication and not entitlement.
- `bybit` is not a collection record. It is the documented ownership deferral to
  `reppiks490/Icarus-engine`; the secondary repository must not duplicate the
  preferred lane.
- No provider has `collected_pages > 0` or `verified_operations` in this
  snapshot, so no discovery-registry candidate can advance to `ACCESS_TESTED`
  from it. That is the correct outcome, not a regression.

Runtime market-data adapters are a separate surface: `icarus_engine/feeds/`
contains Yahoo, FMP, Databento, bars and event/vintage adapters. The eleven
collector providers are research-collection lanes, not live runtime feeds, and
`MarketUniverseAdapter` intentionally admits only `yahoo` and `fmp`.

## 2. Corpus provenance (verified)

Both pinned corpus consumers were exercised offline at the audit clock.

| Artifact | Binding | Result |
|---|---|---|
| `icarus_engine/provider-corpus.json` | sha256 `58325d59…65194e` = `provider_corpus.SOURCE_SHA256`; git blob `6451722b…3a52b` = `SOURCE_BLOB_SHA`; source commit `84dd20e5…` | `HISTORICAL_CONTEXT_CONSUMED` |
| `icarus_engine/corpus-consumption.json` | run `39115319263`; source `a6054cb9…`; consumer `7b42eaa5…`; three artifact receipts `12132181638`, `12132122538`, `12132291117` | `HISTORICAL_CONSUMPTION_VERIFIED`, 3 corpora |

Each artifact's `receipt_sha256` was recomputed over its embedded
`receipt_json` and matched. Both projections keep `historical_only`,
`entitlement_status=UNVERIFIED`, `live_feed_qualified=false`,
`strategy_qualified=false`, `execution_authorized=false`, and
`raw_payloads_included=false`. No provenance defect was found; the pins are
internally consistent and pinned to exact bytes.

## 3. Adapter taxonomy (repaired)

`PolicyTriage.classify_source` could only emit `AI_TOOL`, `MCP_CAPABILITY`,
`SCRAPER_ACTOR` and `UNKNOWN`. `SourceClass.LICENSED_FEED` and
`SourceClass.OFFICIAL_PUBLIC_API` existed in the contract but were never
produced, so every commercial vendor host and every official public endpoint
collapsed into `unknown`.

Repair: API-host taxonomy derived only from origins already admitted by reviewed
code (`federation.PROVIDER_API_ORIGINS`, the `market_sources` allowlist, and the
FRED/Bybit collector entries). Only API hosts are listed: FMP and EODHD serve
their API from the bare domain, while vendor marketing hosts (`polygon.io`,
`twelvedata.com`, `alpaca.markets`, `bybit.com`), lookalikes
(`api.massive.com.evil.example`) and every unlisted host stay `unknown`. Matching
is exact and case-insensitive with a trailing root dot treated as the same DNS
host. Both classes remain `REVIEW_REQUIRED` with `license_state`/`tos_state`
unset — classification is adapter description, not entitlement. A consistency
test binds this table to the federation's admitted provider origins.

Discovery lineage is retrieval-only. `links_for` skips every non-GET catalog
operation, so the six mutation operations in the committed catalog
(`twelve:post:/batch`, `intrinio:post:/securities/screen`,
`tickstream:post:/exec/order|close|protect`) never become provider links — a
metadata registry must not carry an order-placement operation. An exact literal
route also dominates a one-segment template, so a POST-only path such as
`/securities/screen` is never re-read as a GET path parameter and attributed to
a data operation.

## 4. Licensed data (one invariant closed, external blockers explicit)

Observed controls that are already correct:

- Licensed raw payloads are not committed: the provider collector encrypts
  archives with an HKDF-derived AES-256 key and the corpus consumers reject
  `raw_payloads_included=true`.
- Databento bars enter only as private intake with caller-attested revision and
  `entitlement_status=UNVERIFIED`; metadata receipts may leave the runner, bars
  may not.
- TradingView CME packs are documented as display-only and are not a feed the
  engine may ingest or redistribute.

Gap closed: `Candidate` accepted `PolicyState.ALLOWED_PRODUCTION_DATA` with no
recorded licence or ToS state, so licensed data could have gained production-data
policy while rights were unknown. That combination is now rejected at
construction. Recorded rights without a qualification state at or past
`LICENSE_TOS_CHECKED` are rejected too, and entering that lifecycle step now
requires a non-empty `evidence_ref`, so an evidence-free transition walk cannot
synthesise a production-data candidate. The registry store refuses to persist a
candidate with production-data policy unless that candidate already has a
persisted `LICENSE_TOS_CHECKED` event, and a `PolicyDecision` asserting
production policy must carry recorded licence and ToS details. Blank
`license_state`/`tos_state` values are rejected. Free-text rights values are
still not content-validated: the gate is the lifecycle step plus a cited review,
not string semantics. The gate only adds; it grants nothing.

The licensing ledger (`config/provider_licensing.json`, validated by
`icarus_engine/discovery_registry/licensing.py`) makes the remaining gap
machine-checkable for the eleven collector providers. Every entry keeps
`production_data: NOT_AUTHORIZED`, `raw_persistence: ENCRYPTED_ARTIFACT_ONLY`
and an explicit `redistribution` stance (`UNKNOWN` or `PROHIBITED`). A
production-data stance is accepted only with `review: REVIEWED` **and** a
non-empty `review_evidence` citation, so an uncited review or grant is rejected
rather than asserted. The loader also rejects unknown stance values, duplicate
keys, oversized input and unsupported authority flags, and its `snapshot()`
keeps `execution_authorized` and `production_decision_authorized` false even for
a cited entry. Coverage is bound to the collector and endpoint-catalog provider
sets, so adding a provider without a licensing entry fails the suite.
Databento is deliberately outside this ledger: it has no collector lane, and its
entitlement question is the private-intake control recorded above, not a
collector stance.

External blockers that stay explicit and unresolved here:

- Provider credentials absent for the nine lanes above; `intrinio` rejects the
  presented credential.
- Vendor terms-of-service review for each licensed feed remains outstanding; no
  provider is marked production-data eligible.
- Databento entitlement remains `UNVERIFIED`; the corpus is historical research
  input only.
- The preferred-owner lanes live in `reppiks490/Icarus-engine`; this worker did
  not call them.

## 5. Repairs and verification

1. `ProviderFederator._receipt` now recognises the collector's
   `icarus-provider-owner-standby-v1` record as `STANDBY_PREFERRED_OWNER`
   (previously `MALFORMED_PROVIDER_EVIDENCE`). The record is validated strictly:
   exact key set, matching provider, federation repository, boolean credential
   flag, `execution_authorized=false`, zero token/paid-model counts, Databento
   excluded. It retains `receipt_sha256`, `preferred_repository` and
   `credential_present`, and can never advance qualification.
2. Receipt metadata now carries `receipt_status` (the collector's own status) and
   `receipt_fresh`, so `STALE_PROVIDER_EVIDENCE` no longer hides
   `BLOCKED_MISSING_CREDENTIAL`, `BLOCKED_AUTHENTICATION` or quota states.
3. API-host adapter taxonomy as described in section 3.
4. `Candidate` production-data policy now requires recorded licence and ToS state
   **and** a qualification state at or past `LICENSE_TOS_CHECKED`; entering that
   step requires a non-empty `evidence_ref`, so the store's append-only walk
   cannot reach it without a cited review. The store also rejects persisting
   production-data policy without that persisted event, and a production-data
   `PolicyDecision` must carry licence/ToS details.
5. Standby owner deferral must match the provider ownership map: `intrinio` to
   `reppiks490/Icarus`, every other shared K1 provider to
   `reppiks490/Icarus-engine`. An inverted, unknown, out-of-catalog or malformed
   repository is `MALFORMED_PROVIDER_EVIDENCE`, so a hand-written record cannot
   falsify the duplicate-spend boundary it exists to prove.
6. A taxonomy/ownership consistency test binds the policy host table to the
   federation's admitted provider origins, so a new collector origin fails the
   suite until it is classified.
7. Discovery lineage excludes every non-GET catalog operation, so mutation
   endpoints can never become provider links. An exact literal route dominates a
   one-segment template, so a POST-only path is not re-read as a GET path
   parameter. Against the committed catalog, all six mutation operations stay
   unlinked for their own provider origin and path.
8. `ProviderFederator.readiness()` projects the committed receipts offline into
   one bounded document (`icarus-provider-readiness-v1`): per-provider status,
   receipt status, freshness, receipt SHA-256, completion clock, blocker codes,
   blocker count, preferred repository, `collection_fresh` and `ready`, plus
   grouped totals and `catalog_available`. `collection_fresh` requires a fresh,
   substantive, page-bearing collection; `ready` additionally requires at least
   one verified operation that still exists in the current catalog as a
   linkable GET route whose declared query bindings, if any, resolve exactly, and
   carries no recorded blocker.
   Credential presence, authentication failure, owner standby and staleness never
   satisfy either, and a candidate still needs its own matching link. Each provider also carries its recorded
   stance under `recorded_stance` (`license_class`, `production_data_stance`,
   `redistribution_stance`, review, cited evidence), never as a bare capability
   name. The document
   reports `licensing_status` (`AVAILABLE`, `INCOMPLETE` or `UNAVAILABLE`),
   `licensing_missing`, `licensing_unexpected` and `licensing_reviewed`, so a
   coverage hole is visible rather than silently absent. When the ledger is
   unavailable, coverage was never assessed, so both lists are empty rather than
   listing every provider.
   `federate_existing_providers` returns the projection as `readiness`, so the
   RELIABILITY handoff has an actual consumer.
9. `config/provider_licensing.json` records the licensing stance for exactly the
   eleven collector providers. The loader rejects an uncited `REVIEWED` entry, a
   production-data grant without a completed review and evidence, unknown stance
   values, authority flags, duplicate keys and oversized files; a cited
   `REVIEWED` grant loads but keeps both authority flags false. A coverage check
   binds the ledger to the collector and catalog provider sets.
10. `coordination/bus/INDEX.json` indexes every mirrored session, event and
    summary, and `tests_engine/test_coordination_bus_records.py` applies a
    bounded structural subset of the canonical rules (identity, session binding,
    enums, time ordering, target safety), asserts index completeness and
    refuses credential material. `coordination_fabric validate` remains the
    authority.
11. `evidence_events` re-resolves every persisted link against the current
    catalog before issuing an event: the operation must still exist, still be a
    GET route and still have the recorded path, and the link must carry its
    query bindings. A replayed row pointing at `tickstream:post:/exec/order` or
    at a retired path cannot produce `ACCESS_TESTED`; a missing metadata key
    skips that link instead of aborting the batch.
12. Links record the candidate identity URL they were built from, and
    `evidence_events` re-derives the binding values from that URL's query string
    instead of trusting the stored `operation_query_match` or stored values. A
    row whose flag or values were flipped while its recorded URL lacks the
    binding cannot qualify. A row can still assert a different candidate URL than
    the one originally linked, so re-federation remains the provenance
    authority; links written before this field existed do not re-qualify.
13. `readiness()` attaches the recorded licensing stance and reports
    `licensing_status`/`licensing_reviewed`, giving the ledger its runtime
    consumer without letting a stance affect `ready` or either authority flag.
    An end-to-end test federates the 181 literal Twelve Data retrieval
    operations from the real catalog through the store and service: it asserts
    complete operation link coverage, the 2 verified / 179 unverified split, two
    access events, replay idempotence and a ready provider.
    `coordination/bus/HANDOFF.md` is indexed as the relay digest for the lead.

Evidence: `tests_engine/test_discovery_registry_federation.py`,
`tests_engine/test_discovery_registry_policy.py`,
`tests_engine/test_discovery_registry_contracts.py`; the whole
`test_discovery_registry_*.py` group plus
`tests_engine/test_provider_readiness.py`,
`tests_engine/test_coordination_bus_records.py` and
`tests/test_catalog_registry_ingest.py` passed at the time (`234 passed`; a historical pass record).
Reproducing the live snapshot after the repair returns
`STANDBY_PREFERRED_OWNER` for bybit with zero qualification events, and
`receipt_status` values for all ten collection receipts.

## 6. Residual risk and handoffs

- Persisted provider-link rows are not rewritten. The bybit link identity changes
  because the status component changed, so a replay creates a new link row and
  keeps the old one as history; `last_known_time` on replay is preserved by the
  service.
- `status_counts` from federation can now contain `STANDBY_PREFERRED_OWNER`.
  Consumers that whitelist statuses must add it rather than treating it as a
  parse failure.
- New metadata keys (`receipt_status`, `receipt_fresh`, `preferred_repository`,
  `credential_present`) are additive; consumers must not read
  `credential_present` as authentication or entitlement.
- The readiness projection is a receipt view, not monitoring: it does not
  re-check provider liveness, and `ready` is not entitlement or authentication.
- The licensing ledger records stances only. No entry is reviewed and it cannot
  authorize collection or production data. It is attached to the readiness
  document, where a stance never changes `ready` and a cited `AUTHORIZED` entry
  still leaves both authority flags false.
- Of the 1,105 raw operations, 1,097 well-formed GETs are linkable, two
  malformed Quiver routes are quarantined and counted, and six non-GET
  operations are never linked. Eligibility is explicit for all 1,105 entries;
  none is silently dropped.
- Endpoint-catalog provenance is partial and not re-verifiable here: four of the
  eleven providers carry provenance entries, and the three declared source files
  (`openapi.yaml`, `massive-openapi.json`, `intrinio-openapi.json`) are not
  committed, so their SHA-256 pins cannot be recomputed. The catalog's
  `PINNED_OFFICIAL_CATALOG_SNAPSHOT` completeness label is therefore a claim this
  repository cannot verify; readiness reports the pinned providers without
  certifying them.
- 230 required query parameters in the catalog have a null or empty example,
  across 212 operations. Binding checks enforce only declared examples, so
  linkability is operation-level evidence, not proof that every required
  parameter combination was exercised.
- Credentials, entitlement and ToS remain external. No provider is qualified,
  no live feed is enabled, and no execution authority is implied.
- Handoff to SCIENCE: provider corpus consumption must keep treating standby and
  blocked lanes as unavailable evidence, never as zero-valued observations.
- Handoff to RELIABILITY: the federation readiness labels and the six-hour
  freshness boundary are the contract to assert in monitoring.
- Handoff to INTEGRATION: discovery-registry link metadata grew additively;
  dashboard/receipt consumers should surface `receipt_status` instead of
  inferring the blocker from the top-level `status`.
- `receipt_fresh` is `null` for an owner-standby record (no collection clock) and
  for missing or unparsable evidence, so it cannot distinguish those two cases
  on its own; read `status` and `receipt_status` together.
- Persisted `registry-federation-v4` links created before `candidate_identity_url`
  existed no longer qualify; re-federate the candidates to establish current
  provenance rather than trusting the old query claim. Even a current link's
  candidate URL is self-asserted rather than receipt-corroborated: the receipt
  proves the operation, not the candidate, so a replayed row can name a variant
  URL it was not originally built from. Re-federation is the authority.

## 7. Publication channel, branch, and lead-ownership disclosure

- **Bus channel.** The canonical bus `reppiks490/icarus-owner-actions` was cloned
  read-only and read before any edit (`coordination/START_HERE.md`,
  `coordination/ACTIVE.md`, `coordination/collisions.json`, and the directives).
  This workspace holds no write credential for that repository, so the CLAIM,
  HANDOFF, COMPLETE and UPDATE records plus the session and summary are committed
  here under `coordination/bus/` as an explicit **local mirror**
  (`publication_channel: LOCAL_MIRROR_ONLY`). They validate with the bus's own
  `coordination_fabric` validator (session, events and summary all valid, 0
  collisions) but they are **not** visible to sessions reading the canonical
  repository. SCIENCE, RELIABILITY and INTEGRATION cannot
  be reached from this chat; the handoff is addressed to the lead and to those
  role tokens and must be relayed. `coordination/bus/INDEX.json` indexes every
  mirrored record and `tests_engine/test_coordination_bus_records.py`
  revalidates the mirror in CI; the canonical repository remains unwritable from
  this workspace.
- **Lead ownership.** The canonical `ACTIVE.md` snapshot was generated
  `2026-10-25T16:41:50Z` with 0 collisions. The live reservations overlapping
  plausible data paths were `reppiks490/Icarus:pyproject.toml` and
  `reppiks490/Icarus:.github/workflows/test.yml` (session
  `icarus2-20261020-federation-integration`) plus `LICENSE.md`/`README.md` across
  the owner repositories (session `codex-20261025-icarus-licensing`). None of
  those paths is touched here.
- **Branch incident.** All work was produced on
  `freebuff/4b0cdcfc958932111f212294`. The first `cloud_git push` in this
  workspace ignored the checked-out branch, defaulted to the starting branch, and
  advanced `origin/main` from `c9bf2c4e` to `6c377c33`. The same commit was then
  pushed to the isolated branch, and revert `368ca57f` was pushed to `main`:
  `c9bf2c4e^{tree} == 368ca57f^{tree} == f0c7b951e59c27f865ead01f4a99f92871a7225b`,
  so `main`'s content is byte-identical to its pre-incident state. `main`
  history retains both commits, nothing was force-pushed, and no content from
  this work remains on `main`.

## 8. Pass 4 — catalog admission census and binding integrity

Pass 4 audited the whole 1,105-operation catalog rather than the readiness
surface alone and found five defects that pass 3's tests had not pinned.

1. **Path-template reads were misclassified as ambiguous query variants.**
   `_operations()` required a query binding whenever an operation id differed
   from `provider:method:path`. Fourteen Quiver GET operations carry the SDK's
   trailing-slash route in their id (`quiver:get:/beta/historical/allpatents/`)
   while the catalog path is the legitimate template
   `/beta/historical/allpatents/{symbol}`. They are singleton path templates with
   no query discriminator, yet all fourteen resolved to `query_bindings=None`.
   A fresh Quiver receipt verifying one of them could not make Quiver ready and
   no candidate could link to those routes. A query qualification now requires
   the id to append a suffix to the exact route; an id that merely encodes a
   different path is matched by its catalog path. All 1,097 well-formed GET
   operations are linkable; two malformed Quiver routes are quarantined under
   item 4, and the six POST operations remain excluded.
2. **A forged binding set could qualify a different variant.**
   `evidence_events()` re-derived values from the link's recorded candidate URL
   but never compared the stored binding set with the catalog's current set. A
   link could store `{}` to erase Bybit's required `category`, or store
   `{"category": "linear"}` on a verified `...:spot` operation with a matching
   URL. The gate now requires exact equality with the catalog-resolved bindings
   before deriving URL values, so empty, moved and stale binding claims are
   rejected.
3. **A persisted link could rewrite its candidate location.** The replay gate
   re-derived query bindings from the recorded `candidate_identity_url` but never
   re-derived its origin or path. A row could point at
   `https://evil.example/v5/market/kline` or an unrelated path and still emit
   `ACCESS_TESTED`. `evidence_events()` now requires HTTPS, the admitted provider
   origin, a recomputed catalog route match (including exact-route dominance) and
   agreement with the stored `api_origin`, `candidate_path` and
   `operation_path_match` before issuing an event.
4. **The catalog loader failed open on identity corruption.** Duplicate ids
   silently overwrote earlier operations and a declared `provider` that
   disagreed with its id prefix silently disappeared. Both now fail the catalog
   closed, so `catalog_available` is false instead of a partial catalog being
   presented. Provider prefixes outside the federation map are counted as
   `unmapped_operations` and named in `unmapped_providers`; they are never
   silently treated as covered.
5. **Malformed operations could become linkable and readiness-making.** An id
   without its method/route shape was accepted, and paths containing a query,
   traversal, duplicate separator or whitespace were admitted. Route syntax is
   now validated and an id route must equal its catalog route, append a query
   suffix, or be a legitimate template prefix. Malformed ids, parameters and
   routes are quarantined: counted in `rejected_operations`, named in
   `rejected_operation_ids`, never linkable and never readiness-making. The two
   committed Quiver entries whose path embeds a query string are quarantined
   rather than guessed at or silently repaired; a synthetic fresh receipt
   verifying one is pinned to remain unready.

`readiness()["catalog"]` now carries the bounded admission census: raw and mapped
operation totals, rejected operation count and ids, method counts,
GET/linkable/unlinkable GET counts, non-GET count, id/route mismatch count and the
first 20 mismatch ids, unmapped provider operations, provenance providers,
declared provenance sources, verified provenance hashes, catalog completeness and
coverage gaps. Each provider also reports `catalog_operations` and
`catalog_linkable_operations`. The committed projection is 1,105 raw operations,
1,103 admitted, two rejected malformed Quiver routes, 1,097 admitted GETs (all
linkable), six POST, fourteen Quiver id/route mismatches, no unmapped operations
and no verifiable provenance hash. The two rejected entries are
`quiver:get:/beta/live/insiders?ticker=` and
`quiver:get:/beta/live/wallstreetbets?count_all=true`.

Historical pass evidence: `249 passed` across `tests_engine/test_discovery_registry_*.py`,
`tests_engine/test_provider_readiness.py`,
`tests_engine/test_coordination_bus_records.py` and
`tests/test_catalog_registry_ingest.py`. New regressions cover a real path
template link and readiness transition, a fresh receipt for a Quiver template,
the full admission census, forged binding sets (empty and cross-variant), a
repointed candidate path/origin, malformed ids, parameters and routes,
quarantined operations that cannot make a provider ready, duplicate ids,
provider/id mismatch, a verified provenance hash and unmapped provider
reporting. A committed full-catalog regression links 1,066 unique candidate URLs
to 1,265 links, asserts every admitted GET operation id is linked, emits an event
for every candidate under fresh synthetic receipts and makes all eleven providers
ready; this is behavior, not just the census predicate.

## 9. Pass 5 — receipt and source provenance

Pass 5 added two offline provenance checks without changing any authority state.

First, each collection receipt's `endpoint_count` is compared with the raw
catalog count for that provider. `readiness()` reports
`receipt_endpoint_count`, `catalog_raw_operations` and
`endpoint_count_matches_catalog` per provider, plus
`endpoint_counts_matched`/`endpoint_count_mismatches` in the summary. A
`COLLECTED_PARTIAL` receipt must declare the count; a missing field, or more
verified operations than the declared count, is `MALFORMED_PROVIDER_EVIDENCE`.
A known mismatch blocks both `ready` and `ACCESS_TESTED` without erasing
`collection_fresh`. All ten collection receipts match the
committed catalog exactly (alpaca 17, eodhd 88, fmp 230, fred 31, intrinio 248,
massive 148, quiver 40, tickstream 33, tiingo 29, twelve 185); the Bybit
owner-standby record has no endpoint count. The raw count deliberately includes
quarantined and mutation operations, so Quiver's receipt still accounts for the
two malformed entries and Twelve's for its one POST.

Second, `ProviderFederator(..., provenance_dir=...)` can verify the catalog's
declared source hashes from an operator-supplied directory, keeping vendor bytes
out of the repository. The default remains the catalog's directory. In this
repository `provenance_verified` is still empty because the three declared
source files are not committed; a positive regression proves the verification
branch with a matching digest, another proves the directory override, and
wrong-digest/oversized sources are refused. Hashes are read with a 20 MB bound.

Evidence: `259 passed` across `tests_engine/test_discovery_registry_*.py`,
`tests_engine/test_provider_readiness.py`,
`tests_engine/test_coordination_bus_records.py` and
`tests/test_catalog_registry_ingest.py`. New regressions cover matching,
mismatched, zero-provider and boolean endpoint counts, a missing mandatory
count, verified operations exceeding the count, the live 10/10 match, external
source-directory pin verification, a wrong-digest negative, a bounded oversized-source
negative, and service regressions proving a mismatch or missing count records no
`ACCESS_TESTED` event.

Residual: endpoint-count agreement proves catalog/receipt accounting, not
transport, entitlement or collection. Source pins remain external evidence; an
empty `provenance_verified` is an explicit gap, not a pass.
