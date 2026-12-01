# DATA checkpoint — relay required

Session `freebuff-20261201-data-worker-1`, branch `freebuff/4b0cdcfc958932111f212294`
(channel **LOCAL_MIRROR_ONLY**; verify the tip with `git log -1 --oneline`).

`reppiks490/icarus-owner-actions` is not writable from this workspace, so the
canonical bus holds none of these records. The lead must relay this digest and
the referenced records. Everything below is offline evidence: no provider call,
no credential, no execution authority and no merge happened.

## For each role

- **SCIENCE (provider corpus / evidence):** the corpus pins were re-verified
  end to end (`provider-corpus.json` sha256 `58325d59…65194e`, blob `6451722b…`
  and all three `corpus-consumption.json` artifact hashes). Consumers return
  `HISTORICAL_CONTEXT_CONSUMED` / `HISTORICAL_CONSUMPTION_VERIFIED` with
  `execution_authorized=false`. Standby and blocked lanes must stay unavailable
  evidence, never zero-valued observations.
- **RELIABILITY (monitoring contract):** `federate_existing_providers` now returns
  `readiness` (`icarus-provider-readiness-v1`): per-provider status, receipt
  status, freshness, receipt SHA-256, completion clock, blocker codes,
  `collection_fresh`, `ready`, `advanceable_operations` and `recorded_stance`
  (licence class, `production_data_stance`, `redistribution_stance`, review and
  cited evidence), plus grouped totals, `catalog_available` and
  `licensing_status` with missing/unexpected provider lists. `ready` needs a
  fresh, substantive, page-bearing receipt with at least one linkable verified
  GET operation (resolved query bindings) still present in the catalog and
  unblocked. The live projection is
  11 providers, 0 ready, 10 blocked and stale, 1 owner-standby (`bybit`).
- **INTEGRATION (registry consumers):** link metadata grew additively
  (`candidate_identity_url`, `operation_query_values`, `receipt_status`,
  `receipt_fresh`, `preferred_repository`, `credential_present`). Non-GET
  operations are never linked, an exact literal route dominates templates, and
  the evidence gate re-derives query bindings from the recorded candidate URL.
  Persisted v4 links created before `candidate_identity_url` existed do not
  re-qualify; re-federate rather than trusting old rows.
- **LEAD:** the residual external blockers are unchanged — nine lanes
  `BLOCKED_MISSING_CREDENTIAL`, `intrinio` `BLOCKED_AUTHENTICATION` with a
  credential present, vendor terms-of-service and Databento entitlement review
  outstanding. No provider is production-data eligible.

## Repairs in this lane

1. Owner-standby receipts are a validated readiness state, not malformed evidence.
2. Receipt status and freshness are preserved beside the staleness verdict.
3. Exact API-host adapter taxonomy, bound to the federation origins.
4. Production-data policy requires recorded rights, a cited `LICENSE_TOS_CHECKED`
   lifecycle step, a persisted event and a production-data decision with details.
5. Standby ownership is enforced (`intrinio` → `reppiks490/Icarus`, others →
   `reppiks490/Icarus-engine`).
6. Mutation (POST) operations never enter discovery lineage; exact literal
   routes dominate one-segment templates.
7. Catalog-bound readiness, with `collection_fresh` separated from `ready`.
8. Licensing ledger for exactly the eleven collector providers; a grant needs a
   cited review and still grants no runtime authority.
9. Persisted links are re-resolved against the catalog and their recorded
   candidate URL before any evidence event.
10. Readiness reports the licensing stance without granting rights, and a
    provider only counts as advanceable when its verified operation is a
    linkable GET route with resolved query bindings.

## Evidence

- `docs/audits/DATA_PROVIDER_READINESS_20261201.md` — full audit record,
  including the branch incident disclosure.
- `234 passed` across the data suite, including licensing-aware readiness, a
  real-catalog service round trip, marketing-domain taxonomy and this digest.
- `coordination/bus/` — session, summary, the event records and `INDEX.json`.

## Safeguards preserved

`STANDBY_PREFERRED_OWNER`, bounded failover, `execution_authorized=false`,
`production_decision_authorized=false`, no raw vendor payloads, no credential
values, no live broker arming. No reserved path was touched.
