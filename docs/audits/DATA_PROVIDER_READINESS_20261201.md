# DATA audit — provider readiness, corpus provenance, adapter taxonomy, licensed data

Worker: DATA worker 1 of 4 (session `freebuff-20261201-data-worker-1`).
Branch: `freebuff/4b0cdcfc958932111f212294` (never `main`).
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

Repair: exact-host taxonomy derived only from hosts already admitted by reviewed
code (`federation.PROVIDER_DOMAINS`, `market_sources` allowlist, and the
FRED/Bybit collector entries). Matching is exact and case-insensitive; lookalikes
(`api.massive.com.evil.example`), marketing domains (`bybit.com`) and every
unlisted host stay `unknown`. Both new classes remain `REVIEW_REQUIRED` with
`license_state`/`tos_state` unset — classification is adapter description, not
entitlement.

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
construction; blank `license_state`/`tos_state` values are rejected too. This
adds a gate only — it grants nothing.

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
3. Exact-host adapter taxonomy as described in section 3.
4. `Candidate` production-data policy now requires recorded licence and ToS state.

Evidence: `tests_engine/test_discovery_registry_federation.py`,
`tests_engine/test_discovery_registry_policy.py`,
`tests_engine/test_discovery_registry_contracts.py`; the whole
`test_discovery_registry_*.py` group and `tests/test_catalog_registry_ingest.py`
pass on this branch (`167 passed`). Reproducing the live snapshot after the repair returns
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
- Credentials, entitlement and ToS remain external. No provider is qualified,
  no live feed is enabled, and no execution authority is implied.
- Handoff to SCIENCE: provider corpus consumption must keep treating standby and
  blocked lanes as unavailable evidence, never as zero-valued observations.
- Handoff to RELIABILITY: the federation readiness labels and the six-hour
  freshness boundary are the contract to assert in monitoring.
- Handoff to INTEGRATION: discovery-registry link metadata grew additively;
  dashboard/receipt consumers should surface `receipt_status` instead of
  inferring the blocker from the top-level `status`.
