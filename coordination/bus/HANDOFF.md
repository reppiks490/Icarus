# OMNIVISION Stage 1 gateway — relay required (2026-12-03)

Session `freebuff-20261201-data-worker-1`, branch
`freebuff/icarus-data-readiness-audit` (channel **LOCAL_MIRROR_ONLY**). Base tip
`9ad65b94`; this slice is **uncommitted** and was not pushed. The canonical
`reppiks490/icarus-owner-actions` bus is reachable and the GitHub CLI is
authenticated with `repo` scope, but this record remains local because
publication was not separately authorized.

The missing OMNIVISION Stage 1 governed evidence gateway is implemented. The
new `ControlPlaneStore` composes the existing capability registry, provenance
DAG and trial ledger with append-only admissions, invalidations, provenance
journaling and a generation-aware second-store refresh. The new
`EvidenceGateway` is provider-free: factual world-state only, exact current
capability, exact capability-to-raw `produced_by` edge, point-in-time admission
and projection, immutable commit marker, and always
`execution_authorized=False` / `production_decision_authorized=False`.

Audit passes found and fixed a purpose leak, incomplete provenance binding,
future provenance, invalidation gaps, sub-second rounding, entitlement breadth,
ambiguous edges, trial-lineage gaps and a two-store generation race. The focused
suite is **51 passed, exit 0**, with 4 Stage 1 integration tests also passing.
A pre-hardening full suite exited 0; two intermediate attempts failed only on
unrelated timing/worker tests that pass alone. The **exact current tree** then
completed the full suite with **exit 0**; evidence is in the audit record and
verification file.

Codex entry points:

- `docs/handoffs/ICARUS_OMNIVISION_STAGE1_GATEWAY_CODEX_HANDOFF_20261203.md`
- `docs/audits/OMNIVISION_STAGE1_GATEWAY_20261203.md`
- `coordination/bus/events/2026/12/20261203T032000Z-update-omnivision-gateway.json`

No provider call, credential use, live arming, execution authority, merge, push
or canonical-bus write occurred. The lead must relay this record and the local
documents.

The older whole-repository audit checkpoint below is historical and is **not**
evidence for this slice or for the current tree.

---

# WHOLE-REPOSITORY AUDIT checkpoint — relay required (2026-12-02)

Session `freebuff-20261201-data-worker-1`, branch `freebuff/icarus-data-readiness-audit`
(channel **LOCAL_MIRROR_ONLY**). At that checkpoint the canonical
`reppiks490/icarus-owner-actions` bus was not writable from this workspace;
the current connection verification above supersedes that access statement.
`git log -1 --oneline` verifies the tip.

Fresh verification on audited code commit
`ea4a79d2cf32b4bc6c550420b73ef9cd300f6682`: **4,285 passed, 210 skipped, 0
failed** of 4,495 collected (exit 0). The optional 88-item Playwright dashboard
suite was excluded at that checkpoint because Chromium was not installed. The
current workspace follow-up installed Playwright Chromium and passes the
dashboard suite (89 cases before final consolidation; 3 focused post-change
regressions) and power browser module (16 cases) separately; the
historical audit record remains scoped to the commit above. A fresh
whole-repository run on the final tree is not claimed: concurrent test work
exhausted the shared temp volume. No provider call, credential use, live
arming, merge or canonical-bus write occurred.

**Codex entry point:** read
`docs/handoffs/ICARUS_WHOLE_REPO_AUDIT_CODEX_HANDOFF_20261202.md` first, then the
full audit record `docs/audits/ICARUS_WHOLE_REPO_AUDIT_20261202.md`. Both live in
this worktree and require relay with the records below.

The audit covers creation history (4,827 commits from 2026-09-20), architecture
and trust boundaries, data/evidence invariants and test quality. Concrete
repairs include webhook secret-log redaction and 1 MB body caps, strict
constant-time bearer auth, forwarded-IP trust only from loopback, JSON
text-event authentication, loopback bind plus tunnel/default-secret refusal,
SQL column whitelisting, escaped bridge alert fields, Evidence Lab
`RUN_STATUS` fail-closed behavior and receipt caps, Brain/Evolution receipt
caps, chart CSV bounds, plant clock-ahead mtime handling, shared placeholder
detection and Windows test portability. Full detail:
`docs/audits/ICARUS_WHOLE_REPO_AUDIT_20261202.md`.

Residual blockers: external provider credentials/entitlement/ToS, the canonical
bus write, the unexecuted optional Playwright suite, bare plain-text alerts
(no secret field), and the documented corpus transport trust boundary. The
lead should relay this COMPLETE record. Execution remains unauthorized.

---

# Historical DATA checkpoint — superseded by the whole-repository audit above

Session `freebuff-20261201-data-worker-1`, historical branch before the current
rename to `freebuff/icarus-data-readiness-audit` (channel **LOCAL_MIRROR_ONLY**;
verify the current tip with `git log -1 --oneline`).

At this checkpoint `reppiks490/icarus-owner-actions` was not writable from this
workspace, so the canonical bus holds none of those records. The current
connection verification above supersedes the access statement; the records
remain local until separately authorized for publication. The lead must relay
this digest and the referenced records. Everything below is offline evidence: no provider call,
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
  `licensing_status` with missing/unexpected provider lists, plus a catalog
  admission census. `ready` needs a fresh, substantive, page-bearing receipt
  with at least one linkable verified GET operation whose declared query
  bindings, if any, resolve exactly, still present in the catalog and unblocked. The live projection is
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
   routes dominate one-segment templates, and path-template GETs link by their
   route. An id that merely encodes a different path is not a query variant.
7. Catalog-bound readiness, with `collection_fresh` separated from `ready`.
8. Licensing ledger for exactly the eleven collector providers; a grant needs a
   cited review and still grants no runtime authority.
9. Persisted links are re-resolved against the catalog and their recorded
   candidate URL before any evidence event: HTTPS origin, catalog route match and
   query bindings are recomputed, and the stored location fields must agree.
10. Readiness reports the licensing stance without granting rights, and a
    provider only counts as advanceable when its verified operation is a
    linkable GET route whose declared query bindings, if any, resolve exactly.
11. All 1,097 well-formed GET operations are linkable; the 14 Quiver path
    templates whose SDK ids carry a trailing-slash route are no longer mistaken
    for ambiguous query variants. Two malformed Quiver paths with embedded query
    strings are quarantined in `rejected_operations`, and only the six non-GET
    operations are excluded.
12. The evidence gate requires a link's stored binding set to equal the current
    catalog set, so an empty or cross-variant forged binding cannot qualify.
13. The catalog loader fails closed on duplicate ids and provider/id identity
    mismatch; malformed ids, parameters and routes are quarantined and counted;
    out-of-scope provider operations are counted as unmapped.
14. Readiness carries a bounded catalog census (raw/admitted/rejected totals,
    GET and linkable counts, non-GET operations, id/route mismatches, provenance
    providers and verified provenance hashes).
15. Each `COLLECTED_PARTIAL` receipt must declare `endpoint_count`; it is
    checked against the raw catalog count per provider. Missing, contradictory
    or mismatched counts are not readiness- or access-making: a mismatch blocks
    both `ready` and `ACCESS_TESTED` without erasing `collection_fresh`. Live:
    10/10 matched, 0 mismatches; Bybit's standby has no count.
16. Catalog source pins can be verified from an operator-supplied
    `provenance_dir`; the committed `provenance_verified` is still empty because
    the three declared source files are absent.
    Catalog provenance is partial: 4 of 11 providers carry provenance entries
    (three file SHA-256 pins plus one URL-only entry) and the source files are
    not committed, so `provenance_verified` is empty here.

## Evidence

- `docs/audits/DATA_PROVIDER_READINESS_20261201.md` — full audit record,
  including the branch incident disclosure.
- `259 passed` across the data suite, including licensing-aware readiness, a
  real-catalog service round trip, path-template linkability, binding-forgery
  regressions, the admission census, marketing-domain taxonomy and this digest.
- Live readiness census: 1,105 raw operations, 1,103 admitted, 2 rejected, 1,097
  admitted GETs (all linkable), six POST, 14 id/route mismatches, 0 unmapped,
  provenance_verified empty; 0 providers ready. A committed full-catalog
  regression links 1,066 unique candidate URLs to 1,265 links, events every
  candidate and makes all 11 providers ready under fresh synthetic receipts.
- Receipt provenance: 10/10 collection endpoint counts match the raw catalog,
  0 mismatches; Bybit standby has no count. Provenance pins remain unverified
  because the source files are not committed.
- `coordination/bus/` — session, summary, the event records and `INDEX.json`.

## Safeguards preserved

`STANDBY_PREFERRED_OWNER`, bounded failover, `execution_authorized=false`,
`production_decision_authorized=false`, no raw vendor payloads, no credential
values, no live broker arming. No reserved path was touched.
