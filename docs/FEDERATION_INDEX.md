# ICARUS Federation Index

`icarus_engine/federation_index.py` is the whole-federation counterpart to the
futures-only `icarus_engine/system_index.py`. It compiles one deterministic,
integrity-hashed record of every transport surface, the 32-root asset graph, the
declared satellite mesh, and the contracts that must hold between them.

It is diagnostic only. It never grants execution, production-decision, broker,
provider, or deployment authority.

## Scope

This index covers three planes: transport surfaces, the futures asset graph, and
the declared satellite mesh. It does **not** compile the research/Brain,
provider-data, dashboard, or coordination-bus planes. Those stay explicit
`evidence_requirements` with their canonical evidence paths, so a conformant
index is a structural baseline rather than whole-system readiness.

## Why it exists

ICARUS is a federation: a local paper engine, a mobile gateway (public HTTP
server plus its curated upstream client), a hosted read-only edge, a TradingView
paper bridge, a bridge MCP control surface, 32 futures products, and several
satellite repositories. Each surface has its own tests. Nothing previously
proved that the surfaces still agreed with one another — for example, that every
path the mobile gateway forwards is actually served by the engine, that its
public mutation set stayed limited to pairing/session/notification/backtest, or
that the hosted edge stayed read-only.

The index makes those relationships executable invariants instead of prose. Its
high-value route, tool, node, and lane inventories are **pinned** in
`EXPECTED_INVENTORY`, so silently losing coverage is drift rather than a smaller
"conformant" report.

## Compile it

```bash
python -m icarus_engine.federation_index --json
python -m icarus_engine.federation_index --markdown --output federation-index.md
python -m icarus_engine.federation_index --check
python -m icarus_engine.federation_index --check --root /path/to/checkout   # diagnostics
```

`--check` exits `1` on any invariant failure or integrity mismatch and prints one
`FEDERATION DRIFT:` line per violation. It is safe to use in CI: the payload has
no timestamps, network calls, or environment-dependent fields. The main `tests`
workflow runs it after the pytest suite, so the gate is enforced on every push
and pull request.

## What it records

| Section | Meaning |
|---|---|
| `surfaces` | Entry point, kind, routes, mutation-capable route count, and source SHA-256 for the engine, mobile gateway server, mobile gateway upstream contract, hosted edge, paper bridge, and bridge MCP. |
| `assets` | The canonical system index summary: 32 futures roots, execution qualification counts, and the recomputed asset digest. |
| `federation` | Nodes and authority lanes from `integration/ICARUS_MESH.json`, including each node's authority ceiling. |
| `invariants` | Enforced or pinned cross-surface contracts with pass/fail and evidence paths. |
| `gaps` | One typed gap per failed invariant, naming an owner and the evidence to inspect. |
| `evidence_requirements` | Truths static inspection cannot establish (deployment identity, runtime warmth, provider freshness, broker reconciliation, coordination leases). |
| `revision` | Which checkout the surfaces came from, and whether the imported asset authority came from a different root (`mixed_root`). |
| `integrity` | SHA-256 over the canonical payload, excluding the digest field itself. |

## Enforced invariants

- every declared surface source is readable (a missing surface fails closed);
- the mobile gateway's public GET and POST sets exactly match the pinned
  inventory, its upstream client keeps 18 static routes, 3 prefix routes, and the
  single `/v1/backtest` → `/admin/backtest` authenticated mutation, and every
  forwarded path resolves to real engine dispatch;
- every protected gateway route (all GETs except `/healthz`; all POSTs except
  `/v1/pair` and `/v1/session`) is positioned after a `_session_device()` call,
  that helper verifies the signed session against an active device, and pairing
  calls `hmac.compare_digest` with the configured pairing secret;
- gateway public mutations stay limited to pairing, session, notification, and
  backtest operations — no order/trade/position routes;
- the hosted edge exposes exactly the pinned GET routes and declares
  `execution_authorized=false` / `production_decision_authorized=false`;
- the paper bridge keeps `/webhook` wired to
  `parse_alert(..., expected_secret=cfg.webhook_secret)` as an AST-verified call,
  and the bridge MCP
  keeps exactly its 85 pinned tools (including 10 required read/control tools),
  with every engine or bridge mutation targeting `/admin/` through an
  `Authorization: Bearer ENGINE_TOKEN` client;
- the engine keeps at least 240 dispatched paths (100 admin, 85 API) and all 13
  pinned critical routes;
- live execution stays disabled, the asset graph covers all 32 roots, and the
  asset digest recomputes;
- the federation mesh keeps exactly its six nodes and five lanes with pinned
  repositories, per-node ceilings, per-lane authorities and endpoints, and
  policy booleans; no node carries cross-repository execution authority, lanes
  never move backwards, and the RELEASE lane remains explicitly owner-gated;
- no surface source contains a literal `True` execution authority flag, detected
  by AST so either quote style and keyword arguments are covered;
- the hosted edge and both mobile gateway planes import no broker or runtime
  execution modules.

Adding a new transport surface, route, tool, federation node, or lane means
updating `EXPECTED_INVENTORY` and the tests in the same change. Until then, the
inventory invariant fails closed.

## What it cannot prove

A conformant index means the repository's declared structure is coherent. It does
**not** prove:

- that a Vercel deployment is live, authenticated, or current;
- that the local engine is warm, healthy, or running the indexed revision;
- that a provider credential is entitled, fresh, or consumed;
- that broker-paper orders reconcile against the broker;
- that coordination-bus leases are current.

Those remain explicit `evidence_requirements` and must be satisfied with provider,
runtime, broker, or coordination receipts. A green index is a structural baseline,
not a readiness or execution authorization.
