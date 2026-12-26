# Momentum-001 under Convention v2 — honest registration path, not proof of edge

Plain meaning first: this batch proves that 25 momentum candidates can be
packaged honestly under ASCENDANCY intake Convention v2
(`../CONVENTION-V2.md`) — every identity recomputes, every candidate says
plainly whether it is distinct or a variant, whether its data is in hand or
needs-evidence, and whether it can be executed yet. It does **not** prove
that any of these strategies has an edge, that any is evaluable, or that any
is registered. Registrations remain 0, evaluations remain 0, pilot-001
remains 0/5, and passing preflight earns at most
READY_FOR_PROTECTED_QUALIFICATION downstream, never execution authority.
`execution_authorized`, `production_decision_authorized`, and
`broker_authority` are false everywhere.

## Counts, stated honestly

- This batch: 25 candidates = 20 `distinct_because` + 5 `variant_of`
  (country-index, customer, geographic, intraday last-half-hour, and
  shared-analyst are variants of canonical candidates elsewhere in the
  corpus and must not be counted as distinct). Three of the 20
  (dynamic crash-managed, stop-loss, volatility-managed) are overlay
  variants of static equity momentum: distinct mechanism, same trial
  family, not independent strategy counts.
- Corpus reporting: 727 ledgered candidates = 691 canonical + 15 condensed
  variants + 21 weeded (condense pass 2026-12-24), 0 registered,
  0 evaluated — never "727 distinct". The 2026-12-24 retro-adjudication
  (recorded outside this PR; this batch's adjudications are in its
  manifest entries) flags 5 canonical pairs as
  variants the condense pass missed, so until a condense rerun absorbs
  them the adjudicated-distinct ceiling is 686, not 691.
- Executability split: **0 executable_now**; 21 `needs_operator:<name>`,
  4 `needs_precomputed_panel:<name>` (REV6 consensus panel, factor panel,
  residual panel, value-momentum panel). Nothing here is claimed to run on
  a plain weighted-sum evaluator; silent approximation is forbidden.
- Data: 24 of 25 are `needs_evidence` (licensed / point-in-time /
  survivorship-free data not in hand, each such observation naming its
  required dataset, coverage, fields, and access terms). Only the SMA
  crossover band rule is `evidence_claimed` on public data — and it still
  needs a stateful operator, so it is not evaluable either.
- Holdout: undeclared. The manifest header stamps
  `holdout: {holdout_id: null, status: "undeclared — not evaluable"}`,
  every entry `evaluable: false`, and **every candidate body itself**
  carries `mechanism.holdout_status: "undeclared_not_evaluable"` (hashed
  by Foundry), so no registered record can be mistaken for
  holdout-protected even read without its manifest. Evaluable requires
  executable_now, evidence in hand, a body stamped `pinned`, and a pinned
  holdout; this batch has none of those for any candidate.
- Family: all entries and all bodies (`mechanism.family_id`) carry
  `family_id: ascendancy-intake-programme-v1`.
  Variants, overlays, and superseded twins all count as trials in the one
  programme family; error control must be declared before the first
  evaluation that touches a holdout.

## What is in this directory

- 25 candidate JSON bodies (`candidate-body-v1`). Identity-bearing fields
  live inside `mechanism` where Foundry hashes them verbatim:
  `structured_core` (controlled vocabulary, `structured-core-vocab-v1`),
  `executability_status`, `operator_requirements` (the named operator or
  precomputed panel appears in requirements), `holdout_status`,
  `family_id`, `falsifier_specs`, `data_tier`, and `counted_variants`
  where present. Volatile metadata (retrieval time, lane, audit date,
  mechanism-translation/variant notes) is in the manifest `sidecars`,
  never in bodies; internal process notes are not published in sidecars. Body `source_commit` is the pinned intake commit
  `53fae4c8ba7e33c3a251473c610bb6a93617db69` — a reproducibility pin, not
  provenance; true provenance is `metadata.source_url` + author/title +
  `source_verified_against` (stated as `abstract` for all 25: full-text
  verification is not claimed where it was not done).
- One content-addressed manifest, `manifest-momentum-001-<digest>.json`,
  declaring per candidate `file_digest`, `foundry_candidate_id`
  (Foundry's own `normalize_candidate()` from the pinned vendored source),
  and `research_fingerprint` (`rfp-v2:<sha256>` of the structured core),
  plus adjudication, data/executability stamps, and sidecars. It
  supersedes the legacy momentum-001 bundle manifest. Editing the sealed
  manifest changes its digest, so the filename stops matching its
  contents; corrections ship as a new superseding batch.
- `../CONVENTION-V2.md` — the convention this batch follows.
- `../tools/convention_v2.py` + `../tools/test_convention_v2.py` and
  `../vendor/foundry.py` + `../vendor/PIN.json` — the loader/validator and
  pinned vendored Foundry, shipped so this PR is self-contained: a
  reviewer can run preflight and the tests from this tree alone.

Three structured-core collisions occur inside the batch by design (coarse
buckets): fifty-two-week-high vs frog-in-the-pan, geographic vs
shared-analyst, dynamic vs volatility-managed; title-token similarity
(Jaccard ≥ 0.40) additionally flags customer vs shared-analyst (and the
geographic/shared-analyst pair). Every flagged candidate carries a
recorded adjudication in its manifest entry, on both sides of each pair;
a collision/similarity flag is not a verdict. The three
`unclassified_declared` fields below likewise each carry adjudication, as
preflight now requires.

## Honest limitations reviewers should not miss

- `falsifier_specs` carry the metric and the sign threshold (0) stated in
  each candidate's own falsifiers, but `alpha` and `cost_model_ref` are
  `null` with a blocking-for-evaluation note: neither is declared in the
  sources and neither was invented here. They must be pinned, with the
  holdout and error control, before any evaluation.
- `resource_budget.max_cost_units` is a non-zero planning allowance scaled
  by panel size/frequency (rationale in each `mechanism`), not a measured
  cost.
- Three structured-core fields are honestly `unclassified_declared`
  (customer and stop-loss weighting, factor-momentum universe): the
  vocabulary has no truthful value, so none was forced. Each forces
  adjudication review.
- Factor momentum is distinct but not reproducible yet: its 65-factor
  list/construction/vintage must be pinned from the source before
  evaluation; none was fabricated.
- Customer momentum is adjudicated `variant_of`
  customer-supplier-economic-link-predictability (same principal-customer
  quintile sort in another lane), conservatively, pending a condense
  rerun; this is an additional flag beyond the 2026-12-24 adjudication
  file and does not change the 686 ceiling quoted above until absorbed.

## Verification

From `studies/ascendancy-intake/` in this PR tree (stdlib only):

```
python3 tools/convention_v2.py preflight momentum/manifest-momentum-001-a85a8d14c4f4.json momentum/
python3 -m unittest tools.test_convention_v2
```

Whole-batch preflight (`preflight_v2`, strict) passes: 25/25 checked,
0 errors, 57 flags (53 honest warnings — falsifier-spec alpha/cost-model
gaps and the 3 adjudicated `unclassified_declared` fields — plus 4
adjudicated collision/title-similarity pair flags). Manifest
`manifest-momentum-001-a85a8d14c4f4.json`, digest
`a85a8d14c4f46b35fb457ecc3d20a96c2b7e6ffd4929358b7b29b87fa1983e39`
(recomputes; filename is content-addressed). Dot's four offline cases
(slug conflict, repackaged idea, exact replay, altered bytes) and the
adjudication-net regression tests (title similarity, unclassified forces
adjudication, both-entries collisions, panel parity, body holdout stamp)
are runnable tests in `../tools/test_convention_v2.py` (32 tests; 3
local-corpus parity tests skip in this tree), not receipt booleans.
