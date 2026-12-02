# Capability & Data Discovery Registry — foundation

The registry imports discovery metadata from exactly `cporter202/API-mega-list`,
`cporter202/scraping-apis-for-devs` and `cporter202/ai-agent-tools`. It is an offline
engine plus a bounded public-GitHub intake CLI, not a source downloader or strategy.

**DISCOVERED does not mean qualified.** Catalog copy, sponsored placement and
passing software tests are not market evidence, source quality, point-in-time
coverage or alpha. Unknown license/ToS stays unknown; ordinary entries require
review. Source class is descriptive adapter taxonomy only: exact hosts already
admitted by reviewed collector code classify as `licensed_feed` (commercial
vendor API) or `official_public_api` (allowlisted official endpoint); every
other host, including vendor marketing hosts, lookalikes and unlisted hosts,
stays `unknown`. No
class asserts a licence, entitlement, access or policy approval, and both stay
`REVIEW_REQUIRED`. Explicit circumvention, credential-theft and malware claims are rejected
but remain auditable. AI-tools are capability-only; opaque predictions remain
challenger-only, never observed facts or trade instructions.

All outputs are research/shadow only: `execution_authorized=false` and
`production_decision_authorized=false`. No automatic production promotion,
broker/order/sizing changes, purchases, metered calls or discovered-service probes.
The registry does not expose candidate-level HTTP, MCP, or mutation surfaces.
The restart candidate now has one bounded read-only dashboard adapter for the
three committed `latest/*.json` catalog receipts; it does not open the private
SQLite registry or qualify catalog candidates.

## Intake and replay

```bash
python -m tools.catalog_registry_ingest --catalog all --run-id manual-YYYYMMDD
python -m tools.catalog_registry_ingest --catalog api-mega-list --run-id manual-YYYYMMDD-api
```

Use unique run IDs; existing cycle receipts cannot be overwritten. `--root PATH`
selects the data directory. Configuration must match the three approved sources.
No provider credentials are read. Resolve an immutable 40-hex commit first, fetch
its README, reject files over 20,000,000 bytes. Redirects cannot escape the host
boundary. Snapshot provenance: repository, commit, path, raw SHA-256, parser
revision, UTC retrieval time and parse counts/failures.

Same pinned content/parser imports idempotently and preserves the first retrieval
time. A new parser revision creates a distinct parse identity. Hash mismatch writes
nothing; malformed rows/URLs produce hashed failure records. Imports are atomic:
a persistence fault rolls back the whole snapshot. SQLite uses WAL and foreign
keys; qualification events are append-only and transitions adjacent, never jumps.
Exact per-snapshot summaries are retained so later global family updates cannot
rewrite old receipts. Metadata replay cannot reset qualification or manual policy.

Separate observations keep candidate IDs, original URLs and all entry/snapshot
links. Referral/tracking variants share structural ancestry with one effective
independent lineage per family, without deleting records. Meaningful query
parameters remain distinct. Semantic similarity never auto-merges. Unchanged rows
in a new catalog commit add provenance links to existing candidates. Sponsored
headings cannot raise source quality or policy authority.

## Read-only provider federation

Provider federation is read-only. It reads the existing
`config/provider_endpoint_catalog.json` and local
`automation_intelligence/provider_collection_v1/latest/*.json`, not raw vendor
payloads. It never calls/imports the collector as an acquisition function, creates
jobs or makes provider HTTP requests.
The CLI invokes federation when its root contains the existing endpoint catalog;
absent evidence is explicit, not fabricated successful access.

```python
from pathlib import Path
from icarus_engine.discovery_registry import DiscoveryRegistryService

service = DiscoveryRegistryService(Path("."))
try:
    result = service.federate_existing_providers(
        Path("config/provider_endpoint_catalog.json"),
        Path("automation_intelligence/provider_collection_v1/latest"),
    )
finally:
    service.close()
```

Matches use exact admitted domains then exact canonical provider names, never
fuzzy or host-suffix matches. A link is retained only when the candidate URL path
matches the catalog operation path. Name-only wrappers and provider-level receipts
can preserve ancestry, but do not prove candidate access. Links retain exact receipt
path/SHA-256. Access evidence also requires the approved collector's HTTPS API
origin and effective port 443. Provider marketing domains retain ancestry links
but cannot borrow access evidence from the API host. HTTP, alternate ports and
non-admitted `www` variants cannot qualify. The origin allowlist in
`federation.py` matches the origins of
`tools/provider_exhaustive_collection.py:PROVIDERS`; a collector origin change
requires a reviewed update to this mapping.

Only GET operations can be linked. A candidate is a retrieval URL reference, so
mutation operations (order placement, batch posting) never become registry
lineage even when their path looks like a data endpoint. An exact literal route
also dominates a one-segment `{parameter}` template, so a POST-only path is not
re-read as a GET path parameter. The committed catalog contains six non-GET
operations; none is ever linked, while all 1,097 well-formed GET operations are
linkable. An operation id earns a query-binding requirement only when it appends
a discriminator after its exact route; the fourteen Quiver ids that encode the
SDK's trailing-slash route instead of the catalog's `{symbol}` template are path
templates, not ambiguous query variants. An id must name its catalog route or a
template prefix of it. Malformed ids, parameters and paths (including two Quiver
entries whose path embeds a query string) are quarantined in
`rejected_operations`, never linkable and never readiness-making; duplicate ids
and provider/id identity corruption fail the catalog closed.

A `latest/<provider>.json` owner-deferral record (`icarus-provider-owner-standby-v1`,
`STANDBY_PREFERRED_OWNER`) is a readiness state, never malformed evidence and
never collection: it retains its preferred repository, credential-presence flag
and receipt SHA-256, has no completion clock and cannot advance qualification.
Stale collector receipts keep their underlying status (`receipt_status`) beside
the staleness verdict (`receipt_fresh`), so a credential/authentication blocker
is not hidden by age alone. `receipt_fresh` is `null` when there is no collection
clock (owner standby) or no parsable evidence, so read it with `status` rather
than instead of it.

`ProviderFederator.readiness()` projects those receipts into one bounded
document (`icarus-provider-readiness-v1`): per-provider status, receipt status,
freshness, receipt SHA-256, completion clock, blocker codes and count, preferred
repository, `collection_fresh`, `ready` and grouped totals. `collection_fresh`
requires a fresh, substantive, page-bearing collection; `ready` additionally
requires at least one verified operation that still exists in the catalog as a
linkable GET route whose declared query bindings, if any, resolve exactly, and
carries no recorded blocker, and `catalog_available` records whether that check
could run. A separate `catalog` census reports raw and mapped totals, GET and
linkable-GET counts, unlinkable GETs, non-GET operations, id/route mismatches,
unmapped and rejected provider operations and declared/verified provenance
sources; it is a coverage view, never access evidence. Credential presence, authentication failure, owner
standby and staleness never satisfy either, and a candidate still needs its own
matching link. Each collection receipt's `endpoint_count` is compared with the raw catalog
count for that provider through `receipt_endpoint_count`,
`catalog_raw_operations` and `endpoint_count_matches_catalog`. A
`COLLECTED_PARTIAL` receipt must declare the count (missing, negative, boolean
or contradictory counts are malformed); a known mismatch blocks both `ready`
and `ACCESS_TESTED` without changing `collection_fresh`, and the summary counts
matched/mismatched receipts. The raw count includes quarantined and mutation
operations. Each provider also carries its recorded stance under
`recorded_stance` (licence class, production-data and redistribution stances,
review and cited evidence), with `licensing_status`/`licensing_reviewed` at the
document level; a stance never changes `ready`. `federate_existing_providers` returns the projection as
`readiness`, and its `execution_authorized`/`production_decision_authorized`
flags stay false. The projection is a receipt view, not monitoring and not
entitlement.

Catalog provenance hashes are verified from the catalog directory by default,
or from an operator-supplied `provenance_dir` when vendor sources are kept
out-of-tree; missing source bytes leave `provenance_verified` empty rather than
claiming a pin.

`config/provider_licensing.json` is the single licensing ledger for the eleven
shared collector providers, read by
`icarus_engine/discovery_registry/licensing.py`. Each entry records the licence
class, redistribution stance, raw-persistence rule, production-data stance and
review state. `production_data` is `NOT_AUTHORIZED` everywhere today; a
production-data stance is only accepted together with `review: REVIEWED` and a
non-empty `review_evidence` citation, and the reader's flags stay false even
then. Coverage is checked against the collector and endpoint-catalog provider
sets. A ledger entry is a recorded stance, not runtime entitlement or
authorization.

Operation-specific blockers retain allowlisted reason codes without collector
messages, credentials or raw payloads. A provider-level positive receipt cannot erase
an operation's denial or establish its entitlement. Bytes are revalidated before an
event; malformed, wrong-provider, future, missing, more-than-six-hour-old,
credential/auth-blocked, quota-paused and denied-only evidence cannot advance.
`DISCOVERED -> ACCESS_TESTED` additionally requires `substantive_work_performed: true`
and an exact operation ID in the provider receipt's `verified_operations` list, with
no blocker for that operation. Aggregate page counts without that operation-level
success evidence remain links only. Rejected/restricted candidates do not advance.

For operations sharing a provider, method and path, required query examples that
distinguish their catalog descriptors must match exactly one occurrence in the
candidate URL. For example, a verified Bybit `category=spot` operation cannot
qualify `category=option`, a missing/empty category, or duplicate category fields.
An id-qualified singleton whose suffix names a declared query discriminator
still requires that binding; an id that merely encodes a different path is
matched by its catalog path and is not a query variant. Missing or
indistinguishable descriptors for operations that genuinely share a route retain
ancestry but cannot establish access.
Each link records the candidate identity URL it was built from, and the evidence
gate re-derives the binding values from that URL's query string and requires the
stored binding set to equal the catalog's current set, so a stored `query_match`
flag, an empty binding set or a stored cross-variant value cannot be trusted on
its own. The candidate
URL is still self-asserted rather than receipt-corroborated, so re-federation is
the provenance authority; links without a recorded URL are re-linked.
Ordinary query values such as an asset symbol are not inferred to be variant
identifiers. Access remains operation-level evidence, not proof of every asset,
query combination, historical interval or entitlement.

Federation revision `registry-federation-v4` retains the API origin and query
bindings on new links/events and rejects legacy links lacking these checks.
Imports preserve immutable history: this change does not rewrite an earlier
`ACCESS_TESTED` event or demote an existing candidate automatically. Consumers
requiring current provenance must requalify historical v3 evidence under v4.

## Storage and safe receipts

| Location | Purpose | In git? |
|---|---|---|
| `research/capability_registry.sqlite3` | Registry and audit state | No |
| `.catalog_registry_cache/raw/<catalog>/<commit>/<sha256>.md.gz` | Pinned public README replay bytes | No |
| `automation_intelligence/catalog_registry_v1/cycles/<run-id>/receipt.json` | Immutable bounded cycle result | Yes, explicit allowlist |
| `automation_intelligence/catalog_registry_v1/latest/<catalog>.json` | Last successful summary | Yes, explicit allowlist |

Receipts contain provenance, counts, safe error codes, authority-false flags,
`chatgpt_tokens_used=0` and `paid_model_calls=0`; no raw rows/descriptions,
credentials or exception messages. Failed fetches leave successful latest files
untouched. Explicit credential-bearing URL/header/assignment content rejects the
catalog before raw-cache or registry persistence; only a safe failure code is
recorded. Detection is a conservative safeguard, not a guarantee that arbitrary
unlabeled strings can be recognized as secrets. Quoted assignments and common
key/token aliases are covered; generic public asset `token` parameters are not
treated as credentials. Existing gzip caches are bounded-decompressed and
hash-verified; pinned bytes repair corrupt caches atomically. A catalog with no
importable entries fails with `UNRECOGNIZED_CATALOG_FORMAT`, not a successful
empty refresh. Its hashed parse audit may remain locally, but no successful
latest receipt is written. Partial/failed cycles retain receipts and return
nonzero CLI status.

The CLI parser revision is `catalog-registry-v3`: balanced link targets/labels,
optional Markdown titles, featured linked headings and malformed one-cell table
rows are now handled without changing an old snapshot's parse identity.

## Read-only dashboard receipt adapter

`GET /api/discovery-registry` exposes an allowlisted summary of the three
committed receipts on the shared **Financial & data** page. The handler accepts
no path or catalog selector, reads no private SQLite database, and never
refreshes the upstream catalogs. It validates each receipt's expected catalog
and repository identity, 40-character source commit, content digest, retrieval
clock, nonnegative summary counts, and both false authority flags. Missing,
symlinked, oversized, malformed, or misbound receipts remain `UNAVAILABLE`;
partial data is shown as partial rather than replaced with zeros. Only bounded
counts and provenance are returned. Source probes and market-data acquisition
remain false. This is a connection to discovery metadata, not a claim that any
listed service has working credentials or an active adapter.

## Refresh and verification

The proposed workflow runs at 04:37 UTC daily and supports manual dispatch on main
after review/merge. Publishing the draft does not activate it. It tests offline
before fetching, caches only local replay/closed DB state, uploads only the
bounded receipt, and stages only receipt/latest JSON. Out-of-scope staging aborts;
it never force-pushes or rebases shared history.

```bash
python -m pytest tests_engine/test_discovery_registry_*.py -q
python -m pytest tests/test_catalog_registry_ingest.py tests/test_provider_exhaustive_collection.py -q
python -m pytest tests_engine -q
```

Tests use offline synthetic/adversarial fixtures and injected fetchers. Passing
tests does not imply a live import, production readiness or market performance. Actual
retrieval success needs its pinned cycle receipt. Approved spec/plan and Atlas
execution/rulings are under `docs/superpowers/`. Qualification/source health,
point-in-time exogenous empirical evaluation, operator surfaces and explicit
promotion decisions remain separate future plans.
