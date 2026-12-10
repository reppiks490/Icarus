# ICARUS Unified Intelligence Spine

The Unified Intelligence Spine is the composition boundary that turns ICARUS from a federation of advanced subsystems into one inspectable research organism without erasing subsystem identity.

## Non-negotiable contracts

1. Every contribution keeps its source identity.
2. Causal availability requires both observation time and receipt time to be available by the requested as-of boundary.
3. Shared ancestry is discounted instead of being counted as independent confirmation.
4. Disagreement is preserved rather than averaged away invisibly.
5. Foreign lenses remain quarantined and removable.
6. Structural novelty is not called predictive information gain.
7. Predictive promotion remains downstream of protected ICARUS validation.
8. The spine has no production-decision or execution authority.

## Canonical claim

Each contributor emits a source-scoped claim with:

- source and source kind;
- canonical semantic key;
- signed stance in [-1,+1];
- confidence in [0,1];
- evidence class;
- observed and received timestamps;
- regime and horizon;
- evidence-lineage roots;
- explicit falsifiers;
- finite JSON details.

The claim receives a deterministic content identity. Lineage must be a list or
tuple of nonempty string identifiers. Duplicate identifiers and root ordering
normalize to the same claim identity. Missing, null, and empty lineage normalize
to unknown ancestry; a string such as `"ABC"` is rejected rather than interpreted
as three roots.
Validated details are detached from caller-owned nested containers so later
caller mutation cannot change an accepted claim's identity.

## Fusion

Claims are first filtered by causal availability, then grouped by semantic key,
regime, and horizon. Within each group, any shared declared lineage identifier
connects claims into one structural dependency component. Connectivity is
transitive: `{A,B}` and `{B,C}` share one component, as do `{A}`, `{A,B}`, and `{B}`.
A later-received bridge cannot connect components in an earlier as-of view.

Each component contributes at most one representative to consensus. The highest
confidence wins; equal confidence is resolved by the lexicographically smallest
canonical claim ID. Component and member ordering is deterministic. A claim with
unknown ancestry remains inspectable but receives no ancestry-qualified consensus
weight. Different source names are not evidence of independence. If no known
component has positive confidence, consensus and representative disagreement are
null.

The original claims are never overwritten. The fused state exposes:

| Field | Meaning |
| --- | --- |
| `consensus_stance` | Confidence-weighted mean of the selected component representatives with positive confidence. |
| `weighted_disagreement` | Confidence-weighted mean absolute deviation of representatives around that consensus. |
| `all_claim_weighted_disagreement` | Diagnostic dispersion of **all** positive-confidence claims, including discounted and unknown-ancestry claims, around their own raw weighted mean. It is not used for consensus weighting. |
| `directional_conflict` | Whether any positive-confidence available claim has positive stance and another has negative stance, including disagreement within one component or with unknown ancestry. |
| `representative_directional_conflict` | The narrower conflict diagnostic among selected component representatives. |
| `structural_dependency_groups` | Each component's claim IDs, declared roots, roots shared by multiple members, sources, representative claim ID, and within-component directional conflict. |
| `structural_dependency_group_count` | Number of components with declared ancestry; a component can have zero confidence. |
| `effective_independent_families` | Compatibility alias for `structural_dependency_group_count`; it is **not** an effective sample size or a measured independence count. |
| `unknown_ancestry_claims` / `unknown_ancestry_claim_count` | Sorted IDs and count of claims excluded from consensus because their ancestry is unknown. |
| `shared_ancestry_discounted` | Known-ancestry claim count minus structural component count. Unknown ancestry is not counted as a duplicate. |
| `statistical_independence` | Always `NOT_ESTABLISHED`; disjoint declarations cannot establish statistical independence, source authenticity, or complete ancestry. |

For example, positive and negative claims derived from the same root contribute
one representative, but their disagreement remains visible through the all-claim
and within-component diagnostics. The new diagnostics preserve disagreement
without counting correlated claims as separate confirmation.

The existing schema version, public call signatures, normalized valid-claim
identities, and false authority flags remain unchanged. Consumers of the legacy
family count should use its explicitly structural meaning. Consumers of
`directional_conflict` now see all-claim disagreement; the former representative
scope remains available as `representative_directional_conflict`.

## Contribution accounting

For every source the spine reports structural novelty and structural redundancy relative to all other current sources. These are representation-overlap diagnostics only.

`predictive_incremental_information` remains `null` until a protected outcome-validation process measures it. This is deliberate: ICARUS must not confuse a new representation with an edge.

## Foreign perception systems

"The Eyes Through F4D3" and any later external methodology enter as `source_kind=foreign_lens`. They can contribute hypotheses and semantic state, but remain quarantined. Their unique contribution can therefore be measured, ablated, falsified, retired, or promoted through normal ICARUS candidate qualification without contaminating native subsystem identity.

## Existing runtime integration

The canonical learning ledger already feeds this spine:

1. Forecast writes and existing native harvesting, including SIBYL, reach
   `LearningFabric` in `icarus_engine/learning_fabric.py`.
2. `LearningFabric.intelligence_snapshot()` reads a bounded window with both
   emission and durable first-receipt time available at the requested cutoff.
3. `forecast_spine()` in `icarus_engine/intelligence_feed.py` projects those rows
   into canonical claims and returns the fused state and original projected claims.
4. Authenticated `GET /api/ascendancy/intelligence` and the selected-workspace
   intelligence reader expose the result. The existing ASCENDANCY panel displays
   the forecast feed and provenance; component diagnostics are available in the
   API response.

The ancestry correction therefore changes the existing runtime projection without
adding another scheduler, forecast store, endpoint, or decision route. Reads do
not harvest, train, or settle outcomes, and outcome settlement does not rewrite
the original forecast claims.

Forecast semantics remain scoped by producer, declared source revision, target
definition, label set, metadata, and observation time. The adapter does not assume
cross-producer or cross-revision comparability. Multiple forecasts within one
matching scope can be grouped by their declared evidence ancestry. Numeric
forecasts without a stance contract and other unprojectable rows remain explicit
in the feed's exclusion diagnostics. The bounded-window flag still applies:
components describe only the causally available claims returned in that window.

## Further validation

Additional native and foreign-lens adapters must satisfy the claim contract and
establish semantic comparability before their output can be fused. Persisting
fused snapshots or routing them into PARALLAX/DAEDALUS for incremental-value testing
requires a separate integration; this projection does not claim those steps are
implemented.

That downstream test is the actual standard:

```
Does source S improve protected out-of-sample outcome quality
conditional on the rest of ICARUS?
```

If not, the source stays redundant or is retired. If yes, the surviving semantic contribution can advance through the existing protected gate stack.

Regression coverage in `tests_engine/test_unified_intelligence.py` includes an
independent pairwise graph traversal over all 512 assignments of three roots to
three claims, plus unknown ancestry, causal bridge filtering, deterministic ties,
scope isolation, and frozen valid-claim identities. The existing
`tests_engine/test_intelligence_feed.py` exercises real durable ledger writes
through the authenticated HTTP route, including a later receipt that joins two
components only after it becomes available.


## Capability orchestration

The Unified Intelligence Spine consumes only capability outputs that satisfy the contracts in `ASCENDANCY_CAPABILITY_ORCHESTRATOR.md`. Capability availability, evidence authority, and market semantics are resolved before a claim enters the spine. A connected tool is therefore not an independent vote merely because it exists, and a blocked provider remains explicitly unavailable rather than contributing a neutral value.
