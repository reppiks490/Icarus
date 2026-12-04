# ICARUS Federation Index

`icarus_engine/federation_index.py` is the whole-federation counterpart to the
futures-only `icarus_engine/system_index.py`. It compiles one deterministic,
integrity-hashed record of every transport surface, the 32-root asset graph, the
declared satellite mesh, and the contracts that must hold between them.

It is diagnostic only. It never grants execution, production-decision, broker,
provider, or deployment authority.

## Why it exists

ICARUS is a federation: a local paper engine, a mobile gateway, a hosted read-only
edge, a TradingView paper bridge, 32 futures products, and several satellite
repositories. Each surface has its own tests. Nothing previously proved that the
surfaces still agree with one another — for example, that every path the mobile
gateway forwards is actually served by the engine, or that the hosted edge stayed
read-only.

The index makes those relationships executable invariants instead of prose.

## Compile it

```bash
python -m icarus_engine.federation_index --json
python -m icarus_engine.federation_index --markdown --output federation-index.md
python -m icarus_engine.federation_index --check
```

`--check` exits `1` on any invariant failure or integrity mismatch and prints one
`FEDERATION DRIFT:` line per violation. It is safe to use in CI: the payload has
no timestamps, network calls, or environment-dependent fields.

## What it records

| Section | Meaning |
|---|---|
| `surfaces` | Entry point, transport kind, routes, mutation-capable route count, and source SHA-256 for the local engine, mobile gateway, hosted edge, and paper bridge. |
| `assets` | The canonical system index summary: 32 futures roots, execution qualification counts, and the recomputed asset digest. |
| `federation` | Nodes and authority lanes from `integration/ICARUS_MESH.json`, including each node's authority ceiling. |
| `invariants` | Enforced cross-surface contracts with pass/fail and evidence paths. |
| `gaps` | One typed gap per failed invariant, naming an owner and the evidence to inspect. |
| `evidence_requirements` | Truths static inspection cannot establish (deployment identity, runtime warmth, provider freshness, broker reconciliation, coordination leases). |
| `integrity` | SHA-256 over the canonical payload, excluding the digest field itself. |

## Enforced invariants

- every declared surface source is readable;
- the hosted edge exposes GET routes only and declares `execution_authorized=false`;
- the mobile gateway's only POST route is the rate-limited `/v1/backtest`, and
  every upstream path it forwards is served by the engine;
- the hosted edge and mobile gateway import no broker or runtime execution modules;
- the paper bridge's `/webhook` validates a configured webhook secret;
- live execution stays disabled and the asset capability graph covers all 32 roots;
- no federation node carries cross-repository execution authority, authority lanes
  never move backwards, and any RELEASE lane requires explicit owner authorization;
- no surface source contains a literal `True` execution authority flag.

Adding a new transport surface means adding it to `SURFACE_SOURCES` and to the
tests. Until its sources are readable and its contract is declared, the
`surfaces.sources_available` invariant fails closed.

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
