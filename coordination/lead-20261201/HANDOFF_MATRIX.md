# Handoff disposition matrix — 2026-12-01

Every worker handoff read from the published branches is listed with a
disposition. “Acknowledged” means the lead read it and did not silently drop it;
it does **not** mean the receiving lane implemented it. No disposition grants
execution, production-data, merge or restart authority.

| From → To | Handoff (source) | Disposition |
|---|---|---|
| DATA → SCIENCE | Keep standby/blocked provider lanes as unavailable evidence, never zero observations; corpus provenance is verified (`coordination/bus/HANDOFF.md`) | **OPEN** — SCIENCE has no receipt; must adopt explicitly when it publishes |
| DATA → RELIABILITY | Assert the federation readiness labels and the six-hour freshness boundary (`HANDOFF.md`) | **OPEN** — RELIABILITY is terminal; monitoring adoption is a follow-up, not claimed here |
| DATA → INTEGRATION | Consume `receipt_status` instead of inferring the blocker from top-level status; link metadata is additive (`HANDOFF.md`) | **ACKNOWLEDGED** — INTEGRATION’s current plan cites it; no dashboard consumer was changed in this packet |
| DATA → LEAD | External blockers: nine missing credentials, `intrinio` auth failure, vendor ToS, Databento entitlement | **ACKNOWLEDGED / EXTERNAL** — owner action A6; no credential sought |
| DATA → LEAD | DATA branch carries reverted `6c377c33`; merge re-applies it | **HELD** — scratch merge found 10 conflict paths; owner PR + CI; no merge |
| RELIABILITY → DATA | Split write-token from provider-secret scope; confirm 7-day hidden encrypted-archive retention (`20261201T190600Z-handoff-data.json`) | **OPEN** — DATA/owner decision; not applied |
| RELIABILITY → SCIENCE | Treat `test_workflow_hardening.py` as the template for research invariants (`20261201T190700Z-handoff-science.json`) | **OPEN** — SCIENCE follow-up; no runtime change |
| RELIABILITY → INTEGRATION | Relay/gateway close idle at 30s and cap in-flight at 32 with `503 + Retry-After`; Expo push fails closed on redirects/ambient proxies (`20261201T190800Z-handoff-integration.json`) | **ACKNOWLEDGED** — integration packet relays it; owner decision A5; no restart |
| RELIABILITY → LEAD | H1: `test.yml` permissions + 45/40-minute bounds + four Windows test files | **BLOCKED** — active `icarus2` reservation; see `OWNERSHIP_HANDOFF.md` |
| RELIABILITY → LEAD | H2 bounded crash-loop policy; H3 cancel-in-progress on acceptance persistence; H4 action SHA pinning; H5 engine in-flight cap | **OPEN — OWNER** — not changed |
| INTEGRATION → LEAD | L1 relay the mirror (`blocked: no credential`); L2 regenerate the index; L3 widen the DATA index assertion (worker also noted two relay-stage checks); L4 close with four receipts; L5 authorize merges; L6 phone bounds | **L1 BLOCKED; L2/L3 PROVEN IN SCRATCH (code 233/1 → 234; full relay mirror 3/3 → 6 passed); L4 WAITING ON SCIENCE; L5 NOT AUTHORIZED; L6 OWNER** |
| INTEGRATION → SCIENCE | S1 publish v2 records; S2 unavailable evidence, not zero; S3 name the exact revision on every evidence line | **WAITING** — no SCIENCE receipt |
| INTEGRATION → DATA | D1–D3 delivered and reproduced; D4 index/test compatibility needs widening | **PROVEN IN SCRATCH** — DATA-owned file; exact G3 patch covers index, enum and optional session extras; full relay mirror passes 6/6 |
| INTEGRATION → MOBILE/DESKTOP | No request and no edit from INTEGRATION; RELIABILITY changed the phone gateway/proxy and push under its own claim (`INTEGRATION/HANDOFFS.md`) | **ACKNOWLEDGED** — no mobile/desktop edit by the lead; phone pairing remains deferred |
| LEAD → all | Ownership holds for `test.yml` and top-level `README.md`; no merge, no force push, no live authority | **PUBLISHED** — local bus mirror + branch; owner relay required |

## What this matrix does not do

It does not implement another lane’s handoff, reopen a terminal lane, authorize
a merge, or turn an absent SCIENCE lane into a pass. Items marked OPEN remain
work or owner decisions.
