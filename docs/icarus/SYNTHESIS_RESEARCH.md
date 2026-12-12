# ICARUS Synthesis: Research Foundations and Next Experiments

Date: 2026-12-09. Evidence grade: literature-backed hypotheses + independently runnable synthetic fixture, not proof of real-world utility.

## What was inspected and what it implies

- APEX `icarus_engine/apex/worlds.py` maintains a bounded weighted counterfactual population. `update()` consumes *caller-provided likelihoods*; generating defensible observation likelihoods is an upstream scientific job rather than a reason to replace the world-population object.
- APEX `icarus_engine/apex/information_gain.py` ranks experiments using supplied discrimination/cost estimates. Its arithmetic should not be relabeled as calibrated realized information gain. A narrow new step could estimate discrimination *under a declared model and measurement protocol* and preserve the assumptions.
- APEX `icarus_engine/apex/causality.py` carries typed support, horizons, timestamps and contradictions but does not infer the causal truth of an arbitrary graph.
- APEX `icarus_engine/apex/unknown_force.py` records residuals and groups candidate signatures with `interpretation=None`. This is a promising source of unresolved questions, not evidence that a recurring residual is a real new latent mechanism.
- SuperMesh-X `systems/supermesh_x/scripts/capability_plan.py` compiles a provider for one requested capability with fallbacks, authority and privacy preflight; `adapter_negotiation.py` checks transport and auth. A typed multi-step composition search can be additional without replacing it.
- PROMETHEUS `systems/prometheus/docs/architecture/experiment-routing.md` already distinguishes eligible replay, stale-evidence deferral, specialization abstention and failed hypotheses. Synthesis must not reclassify stale inputs as negative results or bypass the protected reviewer.

Source pins: `Icarus/main` at `85a069f6c45273c8a6c2ce350b23a9129d80eb76` before implementation; `icarus-context-ledger/dispatch/RIOS_CHARTER.md` blob `f4f78487bfc355ad93d32de19d2a3b689c66ddfd`; `divine-providence/docs/ARCHITECTURE.md` previously inspected blob `37de1c1c1504cd5e3697750225bf945b98928c97`. Re-fetch source before claiming an interface is current.

## Research principles used, and limitations

**Finite distinguishability.** If several registered models make the same baseline prediction, additional measurements must be selected according to which models predict different outcomes. Shannon-entropy reduction in this prototype is exact under an *artificial uniform prior and deterministic synthetic outcomes* only. The search is exhaustive over three listed probes and sets of length at most two, not an open-ended intelligent experiment designer.

**Constrained synthesis.** Syntax-guided synthesis represents search over programs from a restricted grammar subject to a logical specification. ICARUS's first corresponding unit is an operation chain with explicit types, cost, source and authority, not generated arbitrary code. See Alur et al., *Syntax-Guided Synthesis*, FMCAD 2013: https://ieeexplore.ieee.org/document/6679385/.

**Counterexamples.** Counterexample-guided inductive synthesis (CEGIS) alternates constructing candidates with finding inputs that refute them. Here we implement only deletion-minimization of a known duplicate-ancestry failure: there is not yet an automated iterative program synthesizer or formal proof over all inputs. See Abate et al., *Counterexample Guided Inductive Synthesis Modulo Theories*, CAV 2018, accepted manuscript: https://www.repository.cam.ac.uk/items/e0f2aa2a-af2b-4b9b-9429-6ff0a99a3559.

**Repertoires of condition-specific solutions.** Quality-diversity approaches such as MAP-Elites motivate preserving multiple conditionally useful tools, rather than requiring one global winner. No quality-diversity optimizer is implemented in this slice. See Mouret and Clune, *Illuminating search spaces by mapping elites*: https://arxiv.org/abs/1504.04909.

**Evolving challenges.** POET studies co-evolution of environments and their solutions; it motivates a controlled curriculum in which held-out challenge generators remain separate from candidate builders. It is a future direction, not an achieved ability: https://arxiv.org/abs/1901.01753.

**Transportability and causal qualification.** Transporting an empirical result to another setting needs declared population, intervention, measurement and sampling assumptions. Type compatibility does not imply causal transportability; receipt quality must express this limitation. Pearl and Bareinboim, *External Validity: From Do-Calculus to Transportability Across Populations*: https://pmc.ncbi.nlm.nih.gov/articles/PMC4941504/.

## Next experiments, in order

1. **Sealed evaluator with noisy outcomes.** Define stochastic likelihoods using predeclared calibration, separate seed streams for learner and evaluator, positive and negative control probes, equal-budget baselines, unknown-model abstention, and independent-heldout regimes. Compare realized error and cost, not only synthetic entropy reduction.
2. **Typed adapter generation.** Add a tiny restricted transformation grammar with input/output units, temporal scopes and information-loss annotations; generate candidates and use a reference verifier/counterexample to eliminate invalid mappings. Test ARGUS/AION semantic incompatibilities, duplicated origins, delayed observations and no-imputation fields. Do not autogenerate executable vendor access.
3. **Hypothesis discovery from residuals.** Feed APEX unknown-force events as unresolved patterns, explicitly register multiple explanations and falsifiers, and determine whether available observations can separate them. A repeated signature is not automatically a new factor.
4. **Research allocation qualification.** Compare experiment selection to round-robin, random and cheapest-first under the same total cost and frozen population; document cases where the adaptive choice loses. Review predictive distributions and observation likelihoods before calling scores information gain.
5. **Transfer tests.** Evaluate whether a qualified operation's semantics survive a different evidence family or research task. Record domain-specific equivalences and failures instead of assuming shared names imply shared behavior.
6. **Native read-only inspection.** Display the frozen rival worlds, selected experiments, counterexamples, scope warnings and source identity through existing authorized dashboard/Horizon UI only after the active UI owner qualifies integration. No duplicate dashboard or research store.

## Acceptance gates before any real-data qualification

- Registered rival explanations and null behavior defined before outcome inspection.
- Independent truth/measurement oracle or suitable observational validation protocol, with no future evidence, source mixing or changed population.
- Explicit likelihood/noise model and calibration checks; unmodeled observations can yield unknown.
- Deterministic bounded resource budget and replay with source/code hashes, data provenance, licenses and availability.
- Independent test runner/reviewer and exact-head CI; findings retained even when negative.
- Preserved owner boundaries and explicit authorization; never treat a synthetic research result as execution authority.

This is a scientific engineering backlog, not a measured claim that the proposed methods will outperform existing ICARUS research allocation or predict markets.
