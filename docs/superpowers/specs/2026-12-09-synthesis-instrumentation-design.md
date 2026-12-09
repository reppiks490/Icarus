# ICARUS Synthesis: Bounded Instrument Discovery (R1) Design

Date: 2026-12-09. Status: owner-requested implementation; isolated draft only. Evidence: source inspection, not a release or deployed capability.

## Intent

Build the first usable vertical slice of ICARUS Synthesis as a strictly offline, deterministic research instrument planner. It should identify observations that distinguish predeclared explanations, plan a compatible typed instrument chain, receive independently generated synthetic outcomes, reject invalid evidence, preserve negative counterexamples, and emit a reproducible content-addressed receipt. It complements APEX world populations, ORACLE/PROMETHEUS routing and DAEDALUS review; it does not reimplement their owners or authorize trading.

## Approaches considered

1. Embed a new global planner inside APEX: broad integration but duplicate authority and collide with parallel changes. Rejected.
2. Patch PROMETHEUS and the native dashboard in one change: maximum immediate visibility but overlaps active UI/research work and obscures scientific validity. Rejected.
3. Add an independent Python stdlib package under `icarus_engine/synthesis/` with a frozen synthetic challenge and documented, not yet activated, typed handoff to existing owners. **Selected as implementation judgment** to get a replayable instrument before broad integration.

The owner asked to execute rather than add design questions. These approach choices were made by the implementer; they were not separately approved.

## Public model / private evaluator boundary

The public planner receives four registered alternatives (`W00`, `W01`, `W10`, `W11`) and their declared response predictions for a fixed vocabulary of probes. All are observationally equivalent at baseline. The planner never receives the evaluator's selected hidden world identity. Probe types are `synthetic.control.v1 -> synthetic.count.v1`; the calibrated adapter maps only raw `0` and `10` to `synthetic.binary.v1`. `x` and `z` each cost 1, `xz` costs 2. A deterministic, cost-capped exhaustive search evaluates probe subsets up to two members; prioritize complete discrimination, then predicted reduction in Shannon entropy, then cost, then stable lexical order. A single `xz` probe should remain ambiguous; `x` plus `z` separates all four registered alternatives.

This is a bounded illustrative model-class result, not real-world causal identification or cryptographic blindness. The private evaluator accepts the selected world only at instantiation; it returns observations, not world IDs. No guessed likelihood or calibrated information gain from real data is claimed. Under noiseless registered predictions, likelihood is the exact-match indicator. Missing or unmodeled outcomes result in abstention or rejection, not invented certainty.

## Typed composition and evidence admission

The planner enumerates only registered, read-only, synthetic operations and a known adapter. Reject unauthorized operations, incompatible data classes or units, unknown intervention names, source-visibility mismatch, or budget overflow. Admit each observation only when it has an explicit source identity, at least one distinct ancestry ID, declared unit, integer raw count, nonnegative observation/receipt times, receipt no earlier than observation, and receipt at/before the frozen cutoff. Reject duplicate ancestry within and across observations. Do not silently convert ARGUS vs AION ordinal evidence tiers or candle proxies to authenticated depth.

The adaptation from counts to binary must be tested against independent pairs (0 -> 0 and 10 -> 1) and fail closed on unexpected counts or missing data. The first slice constructs an operation chain from a restricted vocabulary; arbitrary new code generation is deliberately deferred.

## Independent negative result and reproduction

The synthetic challenge includes a three-record contradictory sequence with duplicated ancestry; delta-debugging reduces it to the minimal subsequence that still triggers that exact rejection. The receipt records that negative result without changing the planner's positive evidence. It also demonstrates rejection of future, missing, wrong-unit, and unauthorized observations through tests. All records include schema version, synthetic-only grade, source revision parameter, frozen cutoff/seed, model digest, exact selected probes, admitted observations, registered-model posterior candidates, benchmark comparison and independent verifier command. Canonical JSON is SHA-256 content-addressed; digest establishes file integrity, not authenticity. Identical writes are idempotent; a mismatch at the same path must fail.

The independently re-run evaluator instance must recreate the same fixture response and receipt. Real independent reviewer signoff, deployment, owner PC execution and actual instrument deployment remain separate gates. No live broker authority, trading claims, provider calls, cloud jobs, additional spending, runtime changes, restart, scheduling or secret handling.

## Acceptance for this first slice

- Demonstrate baseline ambiguity, a cost-2 pair resolving all four alternatives within the registered model class, and an equal-cost but ambiguous single `xz` comparator; report equal-cost `x,z` round-robin as a tie, not an advantage.
- Verify bounded/canonical search, type and authority rejection, deterministic tie-breaking, missing/future/duplicated ancestry rejection, noisy/unmodeled outcome abstention, and calibration strictness.
- Emit an immutable digest/checkable receipt; reject tampering and conflicting overwrite; a second evaluator reproduces the result.
- Local focused tests and readback against GitHub publication recorded with exact observed counts; no invented CI or runtime claims.
- Supply a clear handoff for a separate agent to evaluate APEX/ORACLE/PROMETHEUS integration against frozen source commits and an independent review gate.

## Out of scope

No generative program synthesis, live instruments, real market data, cross-repository mutations, modification of an existing execution API, model training, automatic deployment, dashboard integration, production authority or inferred latent causal truth. Those require additional scoped design and review.

## Existing authority and inputs (inspected)

- APEX world weights: `icarus_engine/apex/worlds.py`, main inspected 2026-12-09. Caller supplies likelihoods.
- APEX experiment rankings: `icarus_engine/apex/information_gain.py`, caller supplies discrimination and cost.
- APEX causal claims: `icarus_engine/apex/causality.py`, supports typed causal metadata, not an automatic identifiability theorem.
- APEX unknown-force residuals: `icarus_engine/apex/unknown_force.py`, latent interpretation is deliberately absent.
- SuperMesh provider planning: `divine-providence/systems/supermesh_x/scripts/capability_plan.py`.
- PROMETHEUS experiment eligibility: `divine-providence/systems/prometheus/docs/architecture/experiment-routing.md`.
- Federation rules: `icarus-context-ledger/dispatch/RIOS_CHARTER.md` @ `f4f78487bfc355ad93d32de19d2a3b689c66ddfd`; canonical owner-actions coordination bus.
