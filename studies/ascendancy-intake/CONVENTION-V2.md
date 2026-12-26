# ASCENDANCY intake Convention v2 (2026-12-24)

Plain meaning: this is the honest front door. A candidate registered under v2
says exactly what it is — distinct or variant, data in hand or needs-evidence,
executable now or not-yet, holdout-protected or not-evaluable — and every
identity field can be recomputed by a loader that does not trust the submitter.
It replaces the 2026-12-14 proposal and the 2026-12-15 revised convention
(#334 comments 7713396764 / 7747951522) and applies Legion Changes 1–5,
Pepe B1–B7, and N1–N5 where cheap. Tooling ships with this convention,
self-contained relative to the `ascendancy-intake/` root:
`tools/convention_v2.py` + `tools/test_convention_v2.py` (32 tests; the 3
local-corpus parity tests skip where that corpus is absent) and the pinned
vendored Foundry copy in `vendor/` (`foundry.py` + `PIN.json`). A reviewer
can run preflight and the tests from the PR tree alone (commands in the
batch README). Registrations remain 0 and
pilot-001 remains 0/5 until a batch is actually run through this; passing
anything here earns at most READY_FOR_PROTECTED_QUALIFICATION downstream,
never execution authority. `execution_authorized`,
`production_decision_authorized`, `broker_authority` are false/absent
everywhere, always.

Reporting language (N5), effective immediately: "727 ledgered candidates =
691 canonical + 15 condensed variants + 21 weeded (condense pass
2026-12-24), 0 registered, 0 evaluated" — never "727 distinct". The
2026-12-24 retro-adjudication (recorded outside this PR; the adjudications
that affect a batch are carried in that batch's manifest entries) further
flags 5 canonical pairs as
variants the condense pass missed; until a condense rerun absorbs them, the
adjudicated-distinct ceiling is 686, not 691 (see §5).

## 1. Frozen identity spellings (Legion 1)

Exactly three identity fields, one spelling set, everywhere (manifest,
ledger, receipts, prose):

- `file_digest` — sha256 of the exact candidate file bytes.
- `foundry_candidate_id` — Foundry `normalize_candidate()` derivation (§2).
- `research_fingerprint` — `"rfp-v2:<sha256>"` for new bodies (§5). Legacy
  `rfp-v1:<sha256>` values are read-only history; never mint new rfp-v1.
  Bare-hex `research_fingerprint_v1` / `file_sha256` spellings are retired.

Slug is a readable label only, never a ledger key. Unknown top-level body
fields (slug, supplied fingerprint/candidate_id) are silently dropped by
Foundry and are forbidden in new bodies — they are not identity and must not
look like it. The manifest declares all three identities per candidate; the
loader recomputes all three and rejects the batch on any mismatch. There is
no "recomputed at registration, not asserted here" (that broke dot case d).

Manifest header pins derivation versions (Legion 3), as fields not prose:
`manifest_schema=ascendancy-intake-manifest-v2`,
`convention_version=ascendancy-intake-convention-v2`,
`candidate_body_version=candidate-body-v1`,
`schema_version=icarus-ascendancy-candidate-v1`,
`foundry_source_commit` (40-hex), `foundry_source_blob_sha`,
`ingested_against_commit` (40-hex), `research_fingerprint_version=rfp-v2`,
`structured_core_vocab_version=structured-core-vocab-v1`, `family_id`,
`holdout` (§7), `supersedes` (§8), `counts`, `manifest_digest` (§8).
Current pins: Foundry source = `reppiks490/Icarus`
`icarus_engine/ascendancy/foundry.py` blob
`5db685aba37270376be116480d9ea8cbe0df30b8`, repo HEAD at fetch
`53fae4c8ba7e33c3a251473c610bb6a93617db69` (2026-12-24, read-only via GitHub
connector, reppiks490 account only). A byte-exact vendored copy ships in
`vendor/foundry.py` with `vendor/PIN.json`; preflight imports
Foundry's own `normalize_candidate()` from it (Legion 4) — no replica drift.
Re-fetch + re-pin when Foundry changes; old manifests stay interpretable
against their pinned commit.

## 2. Canonical body `candidate-body-v1` — what Foundry actually hashes (B2)

Stated honestly, from the pinned source (`normalize_candidate`,
foundry.py:203–289): `foundry_candidate_id = sha256(canonical_json(semantic))`
where canonical JSON is `json.dumps(sort_keys=True, separators=(",",":"),
allow_nan=False)` UTF-8, and `semantic` is exactly:

`schema_version` (forced `icarus-ascendancy-candidate-v1`), `origin`
(lowercased/stripped, enumerated), `source_repo` (stripped), `source_commit`
(lowercased, exact 40-hex), `title`/`hypothesis` (stripped, length-capped),
`mechanism` **verbatim**, `expected_advantage` **verbatim**,
`required_observations` (name stripped; evidence_class lowercased;
`usable_for_confirmation` derived as `evidence_class != "unavailable"`;
optional `provider` stripped; optional `details` verbatim; sorted by name,
duplicates rejected), `falsifiers` (stripped, deduped, sorted),
`parent_candidate_ids`/`parent_genome_ids` (64-hex, deduped, sorted),
`evaluation_contract` (objectives sorted by name with direction max/min,
`descriptor_keys` deduped/sorted, `protected_holdout_required` must be true,
plus derived `contract_hash`), `resource_budget` (`max_evaluations`/
`max_wall_seconds` positive ints — a float is rejected, unlike the old
intake validator; `max_cost_units` coerced to float, so 0 and 0.0 hash the
same), `metadata` **verbatim**, `stage="PROPOSED"`, and the three authority
flags forced false (escalation in the body is rejected).

Consequences that are now rules, not surprises:

- `mechanism` and `metadata` are identity, byte for byte in canonical form.
  Mechanism parameter `12` vs `12.0` are different candidates. Title
  whitespace, falsifier order, observation order are not.
- Anything that must be identity therefore lives inside `mechanism` (or
  observation `details`): `structured_core`, `executability_status`,
  `operator_requirements`, `falsifier_specs`, `data_manifest_ref` (§§5–7).
  Top-level copies would be dropped by Foundry — the validator warns on them.
- Existing bodies' metadata is part of their identity and must not be
  "cleaned up" after manifesting (Legion 2b). Cleanup = new candidate =
  superseding batch (§8), counted as a trial (§7).

## 3. Metadata-is-identity trap rules (Legion 2, B2)

For NEW candidate bodies, by construction:

- Volatile metadata is excluded from the body: `retrieved_at`, `lane`,
  `batch`/`batch_id`, `ingested_by`, overlap-check notes (`pepe_overlap_check`,
  `overlap_check`, `overlap_notes`, `notes`) go in the manifest `sidecars`
  map keyed by slug, never in body `metadata`. The v2 validator errors on
  them in new bodies (warning in legacy audit mode).
- No batch/path/lane field may ever be added to candidate metadata at
  packaging time. Packaging never edits a body; if it must, it is a new
  candidate with a new identity and a `supersedes` link.
- Body `metadata` keeps only stable provenance: `source_url`, `author`,
  `source_title`, `publisher`, `publication_year`, `source_quality`,
  `source_verified_against` (`full_text|abstract`, N2), and
  `mechanism_translation` only if written as a stable claim about the rule
  (it is hashed; editing it later mints a new candidate).

## 4. `source_commit` semantics, honestly (B2)

- Body `source_commit` for new candidates = the pinned intake commit
  (`53fae4c8ba7e33c3a251473c610bb6a93617db69` until amended). It is a pin
  that makes identity reproducible. It is explicitly **not provenance**: it
  does not contain the candidate file, and no check may treat "SHA exists in
  repo" as evidence about the candidate.
- The manifest header carries `ingested_against_commit` (same pin) so the
  semantics survive outside the body. The loader never rewrites
  `source_commit` post-merge (rewriting would change identity); the batch-PR
  merge commit, when one exists, is recorded in the registration receipt,
  not inside candidate bodies.
- True provenance = body `metadata.source_url` + `author`/`source_title` +
  `source_verified_against`, plus the manifest (batch, sidecars, digests).
  Legacy bodies carry 4 distinct historical SHAs; they keep them (identity),
  and legacy audit mode warns rather than rewrites.

## 5. Structured fingerprint rfp-v2 + adjudication (B1)

`mechanism.structured_core` is required in new bodies, with exactly eight
fields from enumerated vocabularies (`structured-core-vocab-v1`, defined in
`tools/convention_v2.py` `VOCAB`): `signal_operator`, `universe`,
`formation`, `holding`, `weighting`, `direction`, `market`, `timeframe`.
No free text anywhere in the fingerprint — rfp-v1 hashed ingester-invented
`entry_rule_type` (unique 722/722, dedupe by construction impossible).
`research_fingerprint = "rfp-v2:" + sha256(canonical({version, vocab_version,
…eight fields}))`. Adding a vocabulary value is a convention amendment;
`unclassified_declared` is the honest escape hatch (valid, warned, and it
forces adjudication: preflight rejects the entry unless it carries a
recorded adjudication, so the escape hatch cannot double as a dedupe
escape — an all-`unclassified_declared` core mints a unique rfp and still
does not pass clean).

An rfp-v2 collision — or a shared `source_url`, or title-token similarity
at or above the condense threshold (title-token Jaccard ≥ 0.40, stopwords
removed; `TITLE_SIMILARITY_THRESHOLD` in `tools/convention_v2.py`) — is a
flag, not a verdict: coarse formation/holding buckets make parameter
neighbours collide by design. Preflight rejects the batch unless the
adjudication is recorded on **both** entries of an in-batch pair (checking
only the later entry let an unadjudicated first entry pass), and on the
new entry for a collision/similarity against an already-registered entry:
`{"distinct_because": "…"}` (the mechanism difference, in own words) or
`{"variant_of": "<rfp-v2 or slug>"}`. The controlled vocabulary shrinks
the rename space but does not close it (a plausible alternative bucket
assignment still mints a new rfp); the title/unclassified/collision net
above is what catches that rename, which is why it is implemented in
preflight with regression tests, not just described here. Variants are
counted separately from distinct strategies in all reporting and in the
trial ledger (§7). Retro-adjudication of the B1 pairs and all duplicated
source URLs was recorded 2026-12-24 outside this PR. It
agrees with the condense registry where the registry already merged a pair,
and explicitly contradicts it (with reasons) for 5 pairs the registry kept
as two canonicals: 52-week-high, variance-risk-premium, betting-against-beta,
overnight-continuation (momentum vs seasonality), and dispersion. Until a
condense rerun absorbs those, quote canonical 691 with adjudicated-distinct
ceiling 686.

## 6. Data honesty: needs-evidence is registrable (B4)

- `unavailable` / `needs_evidence` is a valid, registrable state that blocks
  evaluation. The validator must not error on it (the old intake validator
  did; that error is removed — it paid ingesters to launder licensed/PIT
  data into `observed`, which is how the corpus reached 0/727 unavailable).
  Encoding for Foundry: `evidence_class="unavailable"` +
  `details.status="needs_evidence"` (Foundry's evidence classes do not
  include the literal `needs_evidence`; the v2 validator accepts the literal
  and warns to encode it, preflight via Foundry normalization enforces it).
- Claiming `observed` for licensed/point-in-time data requires a
  `data_manifest_ref` (in observation `details`, so it is hashed) naming
  dataset, coverage, fields, and access terms — an authorized source
  manifest, per pilot-001's unblocker. Without it: downgrade to
  needs-evidence. Keyword detection (point_in_time, consensus, IBES/CRSP/
  Compustat-class names, customer disclosures, borrow, constituents, …) plus
  explicit `details.licensed_or_pit=true` triggers the requirement.
- Manifest entries carry `data_status` (`evidence_claimed|needs_evidence`)
  and `data_manifest_refs[]`, recomputed at preflight.

## 7. Executability, family, holdout (B3, B5)

- `mechanism.executability_status` + `mechanism.operator_requirements` are
  required in new bodies (inside `mechanism` so Foundry hashes them):
  `executable_now` (requirements ⊆ `{weighted_sum}`),
  `needs_operator:<name>` (name must appear in requirements), or
  `needs_precomputed_panel:<name>` (name must likewise appear in
  requirements — panel/operator parity, enforced by the validator). A
  candidate that is not executable
  registers stamped not-evaluable; the evaluation gate refuses it loudly as
  `NOT_EXECUTABLE_YET`, distinct from falsified. Silent approximation
  (continuous weights for an argmax/barrier/graph rule) is forbidden: it
  would evaluate a different strategy under this candidate's name and holdout.
- One programme family: `family_id = ascendancy-intake-programme-v1` on every
  manifest and entry. All candidates registered under this intake programme
  are one multiple-testing family, variants and near-duplicates included.
  The trial ledger counts every registered candidate, every variant, every
  superseded twin, and every excluded-but-considered variant recorded in
  adjudication/variant notes. Error control (alpha-spending/FDR/deflated
  Sharpe) must be declared before the first evaluation that touches a
  holdout; until then no significance claim may be made from this family.
- Contract identity v2 = sha256 over objectives + holdout identity + cost
  model only, **excluding `descriptor_keys`** (cosmetic descriptor edits must
  not mint fresh holdouts). Manifest entries carry both Foundry's
  `evaluation_contract_hash` (includes descriptors; it is what Foundry
  stores) and `contract_identity_hash` (v2; it is what holdout accounting
  keys on).
- Holdout: until a holdout dataset is pinned (dataset manifest hash +
  period), manifest header is `holdout: {holdout_id: null, status:
  "undeclared — not evaluable"}`, every entry is stamped
  `evaluable: false`, **and every candidate body itself** carries
  `mechanism.holdout_status: "undeclared_not_evaluable"` plus
  `mechanism.family_id: "ascendancy-intake-programme-v1"` — inside
  `mechanism`, so Foundry hashes both and a registered record cannot be
  mistaken for holdout-protected even read without its manifest. The
  validator requires both stamps in new bodies; preflight rejects a body
  claiming `holdout_status: "pinned"` under an undeclared manifest
  holdout. A body stamped undeclared is never evaluable, even if a later
  manifest pins a holdout: pinning requires a superseding body stamped
  `pinned` (a new candidate, counted as a trial), so the stamp can never
  silently upgrade. Registration without evaluation may proceed under the
  undeclared stamp. `evaluable` requires all of: `executable_now`,
  `evidence_claimed`, body `holdout_status: "pinned"`, pinned holdout.

## 8. Manifest schema, immutability, supersedes (B6)

Per-candidate manifest entry (all recomputed at preflight, none trusted):
`slug`, `file`, `file_digest`, `foundry_candidate_id`,
`research_fingerprint`, `research_fingerprint_version`,
`evaluation_contract_hash`, `contract_identity_hash`, `family_id`,
`holdout_status` (recomputed from the body stamp),
`executability_status`, `operator_requirements`, `data_status`,
`data_manifest_refs`, `evaluable`, `adjudication`
(`distinct_because|variant_of|null`), `source_url`, `title`.
Header: §1 pins + `batch_id`, `supersedes` (`{"batch_id": …,
"manifest_digest": …}` of the batch this corrects, else null — structured,
never a free-text internal path), `holdout`, `cost_model_ref`,
`registration_status`, authority flags false, `counts`, `sidecars`,
`manifest_digest` (sha256 of canonical manifest excluding itself).

Immutability is a mechanism, not a promise:

- Content-addressed filename: `manifest-<batch_id>-<manifest_digest[:12]>.json`.
  Editing a sealed manifest changes its digest, so the filename no longer
  matches its contents.
- CI check spec (to land with the first batch PR; not yet in any repo):
  for every `studies/ascendancy-intake/**/manifest-*.json` in the PR diff —
  (1) filename digest prefix must equal recomputed `manifest_digest[:12]`;
  (2) if the path exists on the base branch, bytes must be identical
  (manifests are write-once; corrections ship as a new batch whose header
  `supersedes` names the old manifest_digest); (3) run loader preflight
  (whole batch, all-or-nothing) against the candidate files in the same PR;
  (4) CODEOWNERS/branch protection on `studies/ascendancy-intake/**` so the
  check cannot be bypassed by a direct push. A corrected candidate coexisting
  with its broken twin without `supersedes` fails review.
- Locally, preflight already rejects a manifest whose `manifest_digest`
  does not recompute (tamper test in the suite).

## 9. Loader: preflight, store order, idempotency, resume (Legion 4–5, B6)

Whole-batch preflight before any write (Foundry has no batch transaction;
all-or-nothing exists only if every candidate preflights before the first
register call). Preflight runs Foundry's own `normalize_candidate()` (pinned
vendor copy), validator v2, all identity recomputations, slug/rfp/url
collision + adjudication checks, authority/holdout/executability stamps.
The B1 adjudication net (§5: title similarity, unclassified-forces-
adjudication, both-entries in-batch collisions) is enforced here with
regression tests for each trigger. Dot's four offline cases are runnable
tests, not receipt booleans:
(a) same slug, different contents → rejected (loader/ledger check; slug is
invisible to Foundry); (b) renamed/repackaged same idea → rfp-v2 flag,
rejected without adjudication, flagged-but-passed with `distinct_because`;
(c) exact replay → no-op, where exact = same `foundry_candidate_id` **and**
same `file_digest` for every entry (a whitespace-only reformat keeps the
candidate_id, changes the digest, and is rejected under (d), not waved
through); (d) altered bytes or mismatched declared ID → rejected.

Registration (`register_batch` in `tools/convention_v2.py`):

- Idempotency key = `foundry_candidate_id`. Both stores are idempotent on
  identical semantic bytes and integrity-error on divergence; the loader
  journal (append-only receipts, caller-persisted after each append) is
  keyed by the same ID.
- Store order, per candidate in manifest order: Foundry `register()` first,
  journal, then evaluator `register_candidate()`, journal. They are separate
  stores with the same identity (evaluator.py `register_candidate` uses the
  same `normalize_candidate`).
- Partial meanings: `foundry_only` (crash between stores, or mid-batch) =
  registered in Foundry, not yet in evaluator; resume by re-calling with the
  same journal — completed pairs skip, the half-done pair replays only the
  missing store, no duplicates. Never evaluate from Foundry alone.
  `evaluator_only` must never occur (order prevents it); if observed in a
  journal it is a hard error. Dying after 13/25 and replaying the whole
  batch is therefore defined: 13 no-ops + 12 completions.
- TOCTOU: preflight runs inside `register_batch` immediately before writes,
  against the caller-supplied existing-entries snapshot; a batch landing
  between an earlier standalone preflight and registration is caught by the
  in-loader re-preflight and by store idempotency/integrity errors. A
  cross-process lock / ledger-version precondition is still owed before
  concurrent loaders run (named gap, §11).
- `NOT_EXECUTABLE_YET` / needs-evidence / holdout-undeclared candidates
  register in both stores stamped `evaluable: false` with disposition
  recorded in the journal; the evaluation gate refuses them. Registration
  is not evaluation and implies neither.

Ledger migration (append-only): existing `ledger.jsonl` rows are never
edited. Identity backfill appends `row_type=identity_backfill_v2` rows with
`slug`, `lane`, `path`, `file_digest`, `foundry_candidate_id`,
`research_fingerprint_v1_legacy`, `research_fingerprint` (rfp-v2 only if a
structured_core exists — never invented for legacy bodies), `family_id`,
`title`, `source_url`. `ledger_backfill_rows()` builds them idempotently
(re-running against a ledger already containing the digests yields zero
rows). A proposed backfill for the current corpus (722 rows) has been generated
locally; it is not part of any batch PR and is **not** merged into the
ledger by this convention; merging is a deliberate append step. Slug collisions across lanes (2 identical-slug pairs) are
disambiguated by `path`, never by slug alone.

## 10. New-intake checklist (per candidate)

1. Own-words hypothesis/mechanism; source_url + author + verified-against.
2. `structured_core` from vocabulary; check rfp-v2 + source_url collisions
   and title-token similarity (Jaccard ≥ 0.40) against ledger and batch;
   record adjudication if flagged (both entries in-batch; any
   `unclassified_declared` field forces adjudication).
3. Pin every parameter (no `_or_` choices in `parameters`; split counted
   variants instead — B7/N3). Deterministic strike phrasing
   (`at_or_above/below`) is not an unchosen parameter.
4. Honest observations: unavailable/needs-evidence where true;
   `data_manifest_ref` before any observed licensed/PIT claim.
5. `executability_status` + `operator_requirements` (named operator/panel
   must appear in requirements); `mechanism.holdout_status` +
   `mechanism.family_id` stamps; no silent approximation.
6. `falsifier_specs` structured fields (metric, threshold, alpha,
   cost_model_ref, regime_window) — warned if missing, blocking for
   evaluation (N1). Honest resource budget (N4: uniform `max_cost_units=0`
   warns).
7. Body `source_commit` = pinned intake commit; volatile metadata to
   manifest sidecar only.
8. Package as a batch: manifest (content-addressed filename), preflight
   pass, then register via loader with journal. Report counts as
   distinct / variants / needs-evidence / not-executable / registered /
   evaluated — never raw volume as distinctness (N5).

## 11. Known gaps this convention does not fix

- Momentum-001's 25 bodies **in the v2-final batch do comply with v2**
  (structured_core, mechanism executability + holdout/family stamps,
  falsifier_specs, volatile metadata in scrubbed manifest sidecars, pinned
  source_commit, B4/B7 data fixes; validate + preflight pass — see the
  batch README). The legacy bodies they supersede — the original
  momentum-001 bundle and the wider pre-v2 corpus — do not comply (no
  structured_core/executability/stamps; volatile metadata in bodies; mixed
  source_commits) and remain auditable in legacy mode only; each needs the
  same per-candidate regeneration, minting new identities, before it can
  be registered as v2.
- No holdout dataset is pinned and no cost model is declared, so every
  record is not-evaluable until both exist. This convention makes that
  stamp honest; it does not create the holdout.
- CI enforcement (§8) is specified, not landed (no PR in this leg).
- Concurrent-loader locking / ledger-version precondition (§9) is specified
  as owed, not implemented; single-loader operation is assumed.
- AURA operator reality (which operators actually exist) is asserted by
  ingesters in `executability_status`; only an evaluator-side capability
  manifest can verify `executable_now` claims. Until then treat
  `executable_now` as a claim to be checked at smoke, with
  `NOT_EXECUTABLE_YET` as the loud failure mode.
