# ICARUS Discovery Engine — Architecture and Scientific Design

Date: December 9, 2026, America/Chicago.

Status: proposed native architecture with a separate executable synthetic reference laboratory. This document is a design deliverable. It does not claim a deployed Discovery Engine, a production integration, an empirical discovery, or a trading advantage.

Canonical source examined: reppiks490/Icarus at 85a069f6c45273c8a6c2ce350b23a9129d80eb76. Source inclusion does not establish what is running on the owner's computer. Refresh source and coordination state before implementation.

## 1. The product decision

Build an executable scientific workbench inside Icarus. Its primary operation is:

> These explanations fit the observations. Construct a feasible experiment that distinguishes them, build the measurement it needs, execute the experiment, and expose what the result establishes.

Foundry is the delivery layer: implementation, packaging, applications, and maintained capabilities. Discovery is the scientific layer: executable hypotheses, experiment construction, instruments, counterexamples, and qualified empirical results.

The owner accepted this direction and asked to go deeper. The technical choices in this document are proposed engineering decisions. The current scope is the detailed design, implementation plan, and analytical reference laboratory. Native runtime implementation and its acceptance evidence are separate deliverables.

### Intended outcome

An investigation should finish with a usable instrument or method, an executable experimental protocol, evaluated results, and an account of what remains unresolved. The system should preserve useful negative results and unidentifiable questions.

### Definition of an instrument

An instrument is a versioned software measurement capability with an observable target, implementation, input contract, timestamp semantics, calibration procedure, failure behavior, cost profile, and output contract.

Examples include information-age measurement, independent-source counting, reference-consumer comparison, missing-input detection, model-residual measurement, and bounded scenario generation. A software instrument cannot create an inaccessible physical observation or a historical timestamp that was never recorded.

### Definition of discovery

Discovery means producing a candidate method, measurement, explanation, or reusable abstraction whose usefulness is then evaluated. A system-generated idea is a hypothesis. A successful software test is evidence about the test conditions. A formal certificate applies to its explicit specification. Empirical and scientific claims require appropriate independent evidence.

## 2. Approaches considered and recommendation

| Approach | Benefit | Tradeoff | Decision |
| --- | --- | --- | --- |
| Extend the existing Icarus research boundaries with a bounded scientific worker and native workspace | Preserves evidence identity, coordination, existing evaluators, and native context | Requires careful adapters and sequencing around current work | Recommended initial approach |
| Introduce a separate general agent platform that owns the whole lifecycle | Faster access to a broad ecosystem of agent abstractions | Competing state, retry, authority, and provenance owners; substantial migration | Consider only for a measured unmet runtime need |
| Build a visual concept studio with simulated execution | Fast feedback on interaction and layout | Does not establish working scientific execution | Useful only as a clearly identified visual prototype |

The recommended architecture reuses current Icarus components and adds the missing executable scientific path. It does not expand the governor's administrative executor into a scientific authority.

## 3. Verified foundations and exact gap

The inspected source already includes typed invention, architecture genomes, ancestry, diversity frontiers, evidence accounting, counterfactual research, and formal guard witnesses. These are foundations to reuse.

| Existing source | Inspected behavior | Discovery extension |
| --- | --- | --- |
| ASCENDANCY invention.py | Finite typed transformation grammar emits untested hypotheses | Implement selected primitive semantics and compile bounded runnable candidates |
| ASCENDANCY frontier.py | Compares evaluations under one immutable contract and retains diverse candidates and lineage | Supply measured candidate behavior and counterexamples from actual execution |
| ASCENDANCY executor.py | Three administrative action kinds; scientific research/evidence remain external | Consume external research work through the existing board; preserve executor authority |
| APEX information_gain.py | Ranks supplied discrimination, cost, uncertainty-reduction, and improvement estimates | Derive predicted experiment discrimination from executable models and measure realized usefulness |
| OMNIGENESIS formal.py | Constructs exact guard-collision witnesses and checks limited automaton properties | Add separately scoped temporal/multi-step checkers where a suitable verifier exists |
| Unified Intelligence Spine | Preserves source identity and disagreement; incremental predictive information remains unmeasured until outcome validation | Route qualified research results into contribution testing through existing downstream gates |

This is a bounded source audit. It does not establish absence of related work in every satellite or private branch.

### Integration facts

The inspected canonical tree contains no discovery_lab package. The proposed additive package is icarus_engine/discovery_lab. This is a proposed destination, not an existing API.

Current shared dashboard, server, and Blackbox investigation-context paths have active coordination ownership. Native UI integration must be coordinated with that work. At the latest inspection, research workspace PR #602 and native workbench PR #607 were still open drafts; Horizon UI PR #609 was open and no longer a draft. These states are observations that must be refreshed before editing.

The existing ResearchWorkOrderBoard can dispatch governor work and claim it for an explicit worker and owner subsystem. Its completion projection relies on conclusive evaluator evidence for the current stage. A worker saying it has completed a task does not confer qualification. A conclusive failed evaluation can complete a work order while leaving the candidate failed.

The inspected board has no automatic claim-expiry or reassignment API. Recovery must not take over another worker's claim by inventing a lease protocol. Resolve an abandoned claim through the established coordination workflow.

The current Foundry evaluation-contract digest covers objectives, descriptor keys, and the protected-holdout requirement. It does not bind the whole Discovery experiment. Therefore Discovery adds a separate immutable DiscoveryManifest containing the fixture population, model set, probe grammar, instrument implementations, independent oracle, search budget, and source identities. Bind that digest in the candidate mechanism/metadata and in every stage's evidence references.

EvaluatorCascade.record validates stage order, identity, budgets, and receipt structure. It does not independently run the scientific computation or establish that supplied metric values are true. A separate replay verifier must validate Discovery results before a native receipt is prepared.

## 4. Product architecture

The system has six bounded workers and a shared workspace.

### 4.1 Hypothesis compiler

Consumes a typed HypothesisSpec and produces a CompiledHypothesis. The compiler validates operator availability, units, time semantics, assumptions, parameter bounds, graph references, and deterministic identity.

Version one supports a deliberately small language of implemented operators. A diagram edge without an implemented semantic operation stays unresolved. No arbitrary Python, shell, URL, expression evaluation, or plugin invocation is accepted through the model document.

A compiled hypothesis exposes a prediction function for an allowlisted experiment. Compilation means the model is executable under its contract; it does not establish that its assumptions describe the real system.

### 4.2 Experiment designer

Consumes a versioned candidate set, available observables, allowed interventions, and budget. Produces an ExperimentSpec and a selection explanation.

For the first finite deterministic slice, the designer predicts the outcome of each feasible probe under every remaining candidate and partitions the candidate set by those outcomes. It scores the expected reduction in candidate uncertainty, adjusted for cost. The exact scoring rule is part of the evaluation contract.

For later noisy models, predictive distributions replace deterministic outputs. The design must then specify noise, priors, likelihood or simulation procedure, numerical error, and the approximation used for discrimination.

### 4.3 Instrument constructor

Consumes a missing-observable requirement and produces an InstrumentSpec from an allowlisted template. Construction binds a validated implementation, source scope, clock contract, calibration fixtures, and output validator.

Version one constructs instances of reviewed clock, lineage, and reference-consumer instruments. It does not autonomously generate unrestricted acquisition code. A later instrument-synthesis research track can propose new implementations, subject to independent evaluation.

Construction cannot retrospectively repair absent data. If the required source does not exist, the result is an acquisition requirement or an unresolved experiment.

### 4.4 Scientific runner

Executes compiled hypotheses, instruments, and experiments in a bounded research environment. It pins inputs, versions, clocks, resource limits, and capability availability before execution.

The first implementation runs finite deterministic operators with no network dependency. Future external tools enter through reviewed adapters with explicit invocation and output contracts. An advertised capability is not treated as an executable connection.

The runner records actual completion, resource use, missing inputs, interrupted outcomes, and artifact hashes. It does not manufacture evaluator or qualification receipts.

### 4.5 Challenger and counterexample reducer

Searches a declared input/scenario domain for a candidate's violated property. Returns a specific witness and the checking conditions, or a bounded unresolved result.

Reduction uses declared validity-preserving transformations. A deletion-based reducer may report a witness as one-minimal under those transformations. It must not call that globally minimal unless an exhaustive procedure supports the claim.

Repair proposes a new candidate version. It must preserve the original witness, pass previous regression cases, and face independent assessment. The evaluator definition stays outside the candidate's editable surface.

### 4.6 Independent evaluator and result adapter

The evaluator owns the assessment protocol, hidden assessment material, and conclusive evaluator receipt. Discovery produces candidate artifacts and observations for evaluation.

A result adapter permits promotion into downstream capability or evidence projections only when current-revision qualification supports it. The research workspace displays every recorded investigation outcome, including failures, ambiguity, unavailable measurements, and stale historical results, with explicit qualification and freshness. Qualification is a condition for downstream use, not a condition for research visibility.

A previously valid result may become stale when its source, evaluator, model, or instrument version changes. Historical results remain inspectable.

## 5. First complete scientific domain

### Question

Why do two Icarus research consumers disagree?

### Candidate explanations

- L: information availability is delayed relative to the event.
- A: multiple apparent evidence sources share an upstream ancestry.
- C: a consumer applies an incorrect transformation.
- Mixtures: more than one of L, A, and C.
- Baseline: none of the modeled mechanisms is active.
- Outside-family condition: the observed signature is incompatible with every modeled candidate.

The first reference domain is a finite synthetic model. Its mechanism labels are declared benchmark semantics, not inferred real-world causality.

The executable toy uses historical event-record semantics, including event_time <= cutoff. Native temporal validity must instead distinguish the time described by an event from the time its information became usable: presently available evidence can describe a future event. The native contract therefore checks relevant observation, receipt, and transformation clocks against the decision cutoff rather than rejecting future event times by themselves.

### Why this domain

It exercises time semantics, independence accounting, executable consumer behavior, instrumentation, experimental design, and counterexamples using a controllable environment. It directly relates to Icarus's existing evidence contracts.

It is also small enough to audit. The experiment can enumerate its permitted candidates and probes, distinguish an unmeasured quantity from zero, and demonstrate a truthful unresolved result.

### Observation and intervention distinction

An observation reads a measured quantity without changing the modeled system. An intervention deliberately changes a permitted experimental input or mechanism. The spec records which applies.

Changing receipt timing in a synthetic replay tests behavior under that constructed timing condition. It does not establish that a particular historical market outcome had that cause.

### Missing instrumentation

Passive output alone may leave several candidates compatible. Clock or ancestry observability can initially be absent. A missing observation must not become a default numeric value.

The designer may identify an informative probe that requires an instrument. The system constructs the approved template, validates it, executes the measurement, and then updates the candidate set.

If an instrument cannot be provided within the authorized environment or budget, the run retains the compatible candidate set and reports the unresolved observation requirement.

## 6. Experiment mathematics

Let V be the finite set of candidates consistent with measurements so far. For an allowed experiment e, each candidate predicts an observation y. Candidates producing the same y form a partition V_y.

Two reasonable acquisition criteria are:

1. Expected information gain under a declared prior.
2. Expected candidate elimination under a declared prior.

For a uniform prior and deterministic outcomes, expected remaining candidates are:

    expected_remaining(e) = sum_y |V_y|^2 / |V|

Expected elimination is:

    expected_elimination(e) = |V| - expected_remaining(e)

A cost-aware score can divide expected elimination by a strictly positive declared cost, or subtract a predeclared cost penalty. The reference laboratory uses exact rational Gini disagreement minus total acquisition cost divided by 16. For a uniform deterministic candidate set, Gini disagreement is 1 - sum_y (|V_y| / |V|)^2; multiplying by |V| gives expected candidate elimination. The tie-break is descending score, descending gain, ascending cost, then lexicographic probe identity.

The frozen reference costs are: consumer read 1; controlled rerouted replay 2; clock read 1 plus one-time construction 2; ancestry read 1 plus one-time construction 3; independent audit 1. The audit cost is reserved before diagnostic search. Passive observation is free and common to every policy. Resource units are synthetic protocol values, not measured money or time.

An instrument's one-time acquisition cost must be included when it is unavailable. The benchmark compares budget caps 1, 3, 5, 7, and 9. Its main full-budget comparison uses cap 9, with both metadata-first and cheap-first fixed probe baselines.

This quantity is an experiment-selection estimate under the declared model set. It is not a calibrated probability that a model is true.

### Required behavior

- No feasible discriminating probe: return an unresolved compatible set.
- No matching candidate after a measurement: return model-set mismatch.
- Multiple candidates remain after budget exhaustion: report all survivors.
- Exactly one candidate remains: report identified within the declared model family.
- Exact observational equivalence: claim only when a suitable exhaustive or formal check establishes it over the declared experiment domain.
- No separating experiment found: state the domain and search budget rather than claiming equivalence.

### Approximate and noisy extension

The finite slice uses exact observation signatures. A noisy extension requires a separate protocol. It must account for repeated measurements, correlated sources, noise distributions, model misspecification, and the fact that a candidate may approximate an observation without being the true mechanism.

Model-derived expected information gain is evaluated against realized discrimination and cost across independent tasks. A high predicted score is not evidence of a successful experiment.

An in-family singleton is insufficient to detect every outside-family failure. The first benchmark reserves a separate audit observation and its cost for every policy. An outside-family world that produces the same signatures as an in-family candidate under all observed probes remains observationally aliased. Report that limitation; no finite audit can guarantee detection of all unmodeled mechanisms.

## 7. Objects and identity

Every scientific object is immutable after it becomes executable or evaluable. Editing creates a new revision with an explicit parent.

| Object | Required fields | Purpose |
| --- | --- | --- |
| DiscoveryManifest | model/probe/instrument/oracle versions, populations, source/program digests, costs, budget, audit rule | Binds the complete scientific experiment |
| ProblemSpec | objective, source event, workspace, observation cutoff, success criteria, permitted actions, budget | Defines the investigation |
| HypothesisSpec | operator graph, variables, units, parameter domains, assumptions, prediction interface | Defines a candidate explanation |
| ExperimentSpec | candidate-set digest, probe/intervention, expected signatures, acquisition rule, costs, stopping rule | Defines the test |
| InstrumentSpec | observable target, implementation digest, source scope, clocks, calibration, output schema | Defines measurement |
| ObservationRecord | observed_at, received_at, measurement status, value or absent reason, instrument identity, source identity | Records what was measured |
| RunManifest | input digests, source revision, evaluator revision, environment, budget, attempts | Makes execution inspectable |
| Counterexample | property, witness, domain, checker identity, reduction relation, reproduction command | Records a failure |
| EvaluationRecord | candidate and contract identities, population, results, uncertainty, scope, conclusive state | Supports assessment |
| CapabilityPackage | implementation, contracts, instruments, evaluations, dependencies, version | Makes a result reusable |

### Identity rules

Canonical JSON must preserve type distinctions, reject duplicate object keys, reject non-finite numbers, and use deterministic serialization. Digests identify content, not truth or authority.

Object identities include scientific semantics. Changing a cutoff, expected signature, permitted intervention, evaluator, population, or measurement definition creates a different object.

Execution attempt IDs are distinct from scientific object IDs. Retrying an unchanged deterministic computation is a new attempt of the same specification.

### Clock rules

The presentation layer can show event time, observation time, received time, and calculation time. Historical knowledge requires the relevant observation and receipt boundaries to satisfy the selected cutoff.

Unknown timestamps remain unknown. Backfilled data preserves its actual receipt time and cannot retroactively become available to earlier analyses.

The user may request a hypothetical timing intervention. That branch is explicitly hypothetical and cannot replace the recorded history.

## 8. State and authority

### Separate state dimensions

Maintain distinct fields for:

- lifecycle: draft, compiled, queued, running, interrupted, completed, cancelled;
- measurement: available, unavailable, malformed, stale;
- scientific verdict: refuted, passed_evaluated_cases, proved_under_specification, unresolved, model_set_mismatch;
- canonical evidence class: observed, derived, reconstructed, inferred, unavailable;
- origin label: explicitly synthetic fixture, recorded source, or hypothetical intervention;
- qualification: as determined by the existing independent evaluator;
- execution/production authority: inherited from existing Icarus policy, never inferred from a successful experiment.

These fields are not interchangeable. A completed run can contain unavailable measurements and an unresolved scientific verdict. APEX's canonical evidence kinds do not include a synthetic kind. Synthetic calculations enter an appropriate derived record with an explicit SYNTHETIC_FIXTURE marker in the value/provenance and an identified fixture source; they never enter as observed market facts.

APEX historical reads already gate observation, source receipt, and engine-owned local receipt. The inspected implementation does not additionally filter calculated_at. Discovery explicitly models transformation completion and decision availability; it does not claim the existing APEX store already supplies that extra constraint.

### Research boundary

Discovery is research-only. Its local execution authority means permission to run its bounded experiment operators; it does not imply broker, production-decision, or qualification authority.

The ASCENDANCY governor and executor retain their current roles. Discovery workers consume the external research work intended for them. The internal executor's safe-action set remains unchanged.

### Qualification boundary

Raw observations, worker completion claims, administrative receipts, and evaluator receipts remain distinct types. A candidate enters later stages only through the existing evaluator-owned evidence path for its current revision and stage.

An evaluator FAIL halts the current candidate. A repair is a new candidate with parent_candidate_ids, a new program and manifest digest, and the original failure preserved. It cannot edit the failed candidate into a passing revision or reuse the old candidate's accepted stage outcomes.

## 9. Persistence, recovery, and invalidation

Proposed store: research/discovery_lab.sqlite3, using the project's established persistence patterns. Tables store immutable specifications, attempts, observations, witnesses, and dependency references. Large artifacts live in a content-addressed research directory; the database stores their digests and sizes.

The store is created through explicit service construction. Importing a module must not start workers, make network calls, or create research state.

### Recovery

An attempt's state is persisted before a bounded operation starts. After restart, deterministic local operators can be reconciled using input and output identity. External operations require adapter-specific idempotency or reconciliation.

An uncertain external outcome remains uncertain until reconciled. Retrying must not silently duplicate an external write. Version one avoids external writes and focuses on local deterministic recovery.

An operation's timeout is a resource outcome. It is not a scientific refutation unless the declared property itself concerns bounded completion.

### Dependency changes

When an input or implementation changes, preserve old observations and evaluations. Mark dependent current projections stale and create a new bounded research task. Completed historical work is not rewritten to appear freshly validated.

### Playback, rerun, and fork

- Playback reads recorded events and outputs.
- Rerun executes the preserved specification again.
- Fork changes a specified part of the configuration and creates a new lineage branch.

Stochastic or external calls can produce different outputs on rerun. Recovery of workflow state does not imply exact reproducibility of a new experiment.

## 10. Evaluation discipline

### Three distinct evaluation sets

Development cases provide feedback for construction. Challenge cases search for failure and become development material once disclosed. Final assessment cases remain isolated until the declared assessment.

Repeatedly selecting candidates based on a supposedly held-out score makes that score development feedback. The system records query counts and candidate attempts.

### Comparison baselines

The initial acquisition policy is compared with a fixed probe order using the same candidate family, allowed instruments, cost schedule, stopping rule, and mandatory independent audit. Report probe count, total declared cost, correct identification within family, unresolved cases, and model-set mismatches.

A hand-designed finite benchmark is not evidence that adaptive selection improves real-world performance. A tie or loss against the fixed baseline is an acceptable result and must remain visible.

### Independent truth

The reference laboratory uses independently specified synthetic observation truth tables or a separate simulator to avoid having the prediction function grade itself. This is logical separation for analysis, not a security boundary.

Production assessment requires isolation sufficient for the chosen threat and contamination model. A candidate must not read hidden assessment inputs, alter the evaluator, redefine the objective, or choose which attempts are reported.

### Metrics

| Dimension | Initial measure | Interpretation |
| --- | --- | --- |
| Identification | Survivors and correct in-family singleton outcomes | Applies only within declared family |
| Acquisition | Probe count and stated resource units | Benchmark cost model, not observed dollars |
| Missingness | Unavailable measurements preserved | No manufactured observation |
| Misspecification | Outside-family signatures detected | Only detectable differences in observed channels |
| Counterexamples | Reproducible violating traces | Scoped to property and input domain |
| Repair | Prior failures plus independent cases | Empirical unless a verifier proves a property |
| Recovery | Equivalent deterministic outputs after restart | Does not cover arbitrary external side effects |
| Reuse | New task success under the same contract | Does not establish unrestricted transfer |

## 11. Native interaction architecture

The same ProblemSpec, selected event, cutoff, branch origin, and evidence inspector persist across views. A new selection can change the live inspector but cannot silently rewrite an existing branch.

### Theory workspace

The primary canvas contains variables, modeled relationships, explicit equations, measurements, and timing. Causal hypotheses, software dependencies, and evidence support use distinct edge types and labels.

Drawing a relation creates a draft semantic object. The compiler shows unresolved units, missing operator semantics, incompatible clocks, and unsupported interventions before execution.

Selecting two hypotheses opens a separating-experiment action. Selecting a missing observable opens an instrument requirement. Selecting an assumption exposes its source and falsifier.

### Experiment workspace

The experiment timeline displays planned conditions, predicted signatures, observation arrival, resource use, and the evolving candidate set. Predictions and observations use explicit labels and different visual treatment.

The operator can inspect why a probe was selected, which alternatives were considered, and which costs were assumed. Cancellation preserves completed observations and marks the remaining run unresolved.

### Method landscape

Every displayed method corresponds to an executable candidate or an explicitly non-executable draft. Axes are declared descriptors. Performance, uncertainty, and ancestry are independent attributes.

Compatible subgraphs can be combined into a proposed child. Compilation exposes inherited assumptions and adapter requirements. The child receives a new identity and fresh evaluation.

### Stress laboratory

The user modifies a pinned research environment through declared faults such as arrival delay, source removal, ancestry duplication, schema change, and worker interruption. Each gesture generates an explicit scenario specification.

The view identifies which components were executed and which were simulated. A failure can open a reproducible witness and a candidate detector or repair.

### Mobile

Phone navigation is event → explanation → experiment → result → instrument. One main artifact is visible at a time. The inspector becomes a bottom sheet. Complex graphs have accessible list and table representations.

### Motion and density

Use motion for running work, arriving observations, and deliberate navigation. Respect reduced motion. Numeric values must not animate in ways that suggest interpolation between unobserved measurements. Status must remain understandable without color.

A visually striking workspace should obtain its richness from semantic zoom, branch structure, precise clocks, and selectable evidence—not from permanent decorative activity.

## 12. Six high-value research combinations

### 12.1 Observability-aware abstention

Combine competing hypotheses, permitted observation channels, and acquisition costs. Determine which candidate distinctions can be resolved with the current instruments. Where they cannot, report a concrete missing measurement or abstain.

The first algorithm is finite partition analysis. A later research extension searches small sets of measurements that jointly distinguish models. Evaluate it against exhaustive solutions on small problems and simple greedy baselines on larger ones.

Falsifier: the selected measurements fail to separate candidates under the declared observation model or their real discrimination is materially lower than predicted.

### 12.2 Counterexample-derived instruments

Combine an actual failure trace, a property checker, and an instrument template library. Reduce the trace, propose an observable early signature, build a detector, and challenge it against benign cases and independent faults.

The system gains a monitoring capability from an evaluated weakness. The instrument's value is measured by its detection behavior and nuisance rate, not by how compelling the failure visualization looks.

Falsifier: the detector merely memorizes the known witness, fails on changed instances, or flags harmless cases at an unacceptable rate.

### 12.3 Reusable abstractions with transfer contracts

Find recurring structures in successful programs and propose a typed subroutine. Track which programs it compresses, the properties it preserves, and the cost of using it.

Test it on tasks not used to invent the abstraction. For cross-domain use, record units, state mapping, intervention semantics, missing assumptions, and negative controls.

Falsifier: the abstraction reduces source length but increases search cost, breaks semantics, or fails independent target-domain tasks.

### 12.4 Outcome-maturity-aware drift

Combine delayed-label calibration, historical replay, and arrival instrumentation. Compare cohorts at matched outcome maturity, and ask whether a change survives alignment of the reporting delay.

The proposed instrument distinguishes a persistent change in observed performance from sensitivity to when labels became available. Any censoring adjustment declares its additional assumptions.

Falsifier: changing only reporting delay in a stationary synthetic process produces the same claimed drift as a genuine process change. Unknown outcome-dependent censoring must yield an inconclusive result.

### 12.5 Conditional decision-validity intervals

Combine a declared bound on process change, finite-scenario regret, and observation age. Expand the admissible uncertainty as inputs age and recompute whether a chosen option satisfies its declared tolerance.

The result is a conditional validity interval, or several intervals if acceptability is not monotonic, with a specific observation-refresh requirement. It is not a universal expiration time or a forecast guarantee.

Falsifier: an independently observed path violates the assumed change bound, or the reported interval fails the declared finite-world tolerance. Sampled scenarios cannot establish exhaustive coverage.

### 12.6 Evidence-dependency fragility

Combine verified source ancestry, group ablation, and witness reduction. Find recorded combinations of upstream dependencies whose removal changes a material conclusion. Treat uncertain ancestry through alternative scenarios.

The instrument reports a reproducible dependency weakness and the corroborating measurement that would reduce it.

Falsifier: duplicate evidence creates apparent independent support, or uncertain source relationships are presented as established independence.

## 13. Scope and delivery sequence

### Release 0 — analytical reference laboratory

A standalone finite synthetic experiment validates acquisition, missing instrumentation, ambiguity, model mismatch, counterexample handling, and bounded repair. It has no native integration or live provider dependencies.

### Release 1 — native deterministic scientific worker

Implement the typed contracts, model compiler, instrument templates, experiment selection, local runner, witness reducer, immutable records, and independent evaluator bridge. Complete one investigation end to end.

### Release 2 — native interaction

Integrate with the current shared investigation context and workbench after coordination. Deliver Theory, Experiment, and Instrument views for the first domain. The initial user-facing instrument is temporal validity: a direct witness exists when a consumed input became available after its decision cutoff. A performance change by itself is not that witness. Unknown availability produces unknown validity. Add Method and Stress views only where they operate on real implemented artifacts.

### Release 3 — measured system simulation

Add execution harnesses for selected real research components and fit simulated replacements to observed behavior. Evaluate simulator fidelity and stress-search effectiveness separately.

### Release 4 — broader method synthesis

Add selected implemented mathematical primitives, candidate evolution, counterexample-driven repair, and reuse tests. Keep evaluation budgets and independent assessment explicit.

### Release 5 — learned abstractions and broader transfer

Treat abstraction discovery, automatic measurement invention, and cross-domain transfer as research tracks. Advance them only when controlled comparisons demonstrate useful results.

## 14. What acceptance means

The first native slice is accepted only when a user can start from a native investigation, create compiled rival models, select an informative experiment, obtain a real or explicitly synthetic observation, inspect the surviving candidate set, reproduce a counterexample, and open a validated instrument in the original context.

Missing measurements, outside-family results, multiple surviving models, and exhausted budgets must all have complete user journeys. A well-formed artifact with no meaningful measured result does not satisfy the milestone.

No demonstration should imply general scientific autonomy. The initial claim is an implemented, evaluated loop in a defined domain.

## 15. Proposed implementation package

Proposed Python package: icarus_engine/discovery_lab.

Proposed responsibilities:

- contracts.py: typed objects, canonical identity, clocks, and authority fields.
- compiler.py: finite hypothesis language and prediction semantics.
- simulator.py: independently specified fixture observations behind a narrow environment interface.
- experiments.py: admissible probes, acquisition scoring, and candidate updates.
- instruments.py: approved measurement templates and calibration.
- runner.py: bounded execution, attempts, recovery, and recorded observations.
- challenges.py: property checking, witness reduction, and bounded repair proposals.
- verifier.py: independent recomputation of scientific results and artifact identity.
- store.py: immutable local records and dependency projections.
- bridge.py: existing work-order and evaluator adapters.
- service.py: bounded owner-facing service surface.

Proposed UI assets: discovery-lab-ui.js and discovery-lab.css, integrated through the coordinated native subsystem surface. Existing dashboard/server source ownership must be respected.

Implementation details and exact proposed signatures live in the companion implementation plan. Existing signatures are listed separately from proposed interfaces so a future agent cannot mistake an architectural proposal for a callable native API.

### Exact existing bridge signatures

These are existing interfaces at the inspected revision:

    ResearchWorkOrderBoard.dispatch(self, plan: Mapping[str, Any],
        executor_result: Mapping[str, Any]) -> dict[str, Any]
    ResearchWorkOrderBoard.claim(self, order_id: str, *,
        worker_id: str, owner_subsystem: str) -> dict[str, Any]
    ResearchWorkOrderBoard.snapshot(self) -> dict[str, Any]
    CandidateFoundry.register(self, body: Mapping[str, Any]) -> dict[str, Any]
    EvaluatorCascade.register_candidate(self,
        body: Mapping[str, Any]) -> dict[str, Any]
    EvaluatorCascade.record(self, body: Mapping[str, Any]) -> dict[str, Any]
    EvaluatorCascade.candidate_definition(self,
        candidate_id: str) -> dict[str, Any]

The initial bridge uses an existing evaluation stage only after its prerequisites are satisfied. Work routing and owner identity are preserved: scientific work cannot be claimed under an arbitrary owner label.

The native ASCENDANCY surface already renders work orders and evaluator state. Discovery's detailed view should link to that status rather than maintain a competing completion flag.

## 16. Evidence and source register

All canonical code links below pin the inspected revision.

1. ASCENDANCY invention: https://github.com/reppiks490/Icarus/blob/85a069f6c45273c8a6c2ce350b23a9129d80eb76/icarus_engine/ascendancy/invention.py
2. ASCENDANCY frontier: https://github.com/reppiks490/Icarus/blob/85a069f6c45273c8a6c2ce350b23a9129d80eb76/icarus_engine/ascendancy/frontier.py
3. ASCENDANCY executor: https://github.com/reppiks490/Icarus/blob/85a069f6c45273c8a6c2ce350b23a9129d80eb76/icarus_engine/ascendancy/executor.py
4. APEX information value: https://github.com/reppiks490/Icarus/blob/85a069f6c45273c8a6c2ce350b23a9129d80eb76/icarus_engine/apex/information_gain.py
5. OMNIGENESIS formal witnesses: https://github.com/reppiks490/Icarus/blob/85a069f6c45273c8a6c2ce350b23a9129d80eb76/icarus_engine/omnigenesis/formal.py
6. Unified Intelligence Spine: https://github.com/reppiks490/Icarus/blob/85a069f6c45273c8a6c2ce350b23a9129d80eb76/docs/icarus/UNIFIED_INTELLIGENCE_SPINE.md
7. APEX documentation: https://github.com/reppiks490/Icarus/blob/85a069f6c45273c8a6c2ce350b23a9129d80eb76/docs/icarus/APEX_OMEGA.md
8. Unified research workspace draft: https://github.com/reppiks490/Icarus/pull/602
9. Native workbench draft: https://github.com/reppiks490/Icarus/pull/607
10. ShinkaEvolve official implementation: https://github.com/SakanaAI/ShinkaEvolve
11. Counterexample-guided synthesis: https://www2.eecs.berkeley.edu/Pubs/TechRpts/2008/EECS-2008-176.html
12. Bayesian design for model discrimination: https://link.springer.com/article/10.1007/s11222-022-10078-2
13. DreamCoder: https://arxiv.org/abs/2006.08381
14. Temporal workflow semantics: https://docs.temporal.io/workflow-definition
15. LangGraph replay/fork semantics: https://docs.langchain.com/oss/python/langgraph/use-time-travel
16. Work orders: https://github.com/reppiks490/Icarus/blob/85a069f6c45273c8a6c2ce350b23a9129d80eb76/icarus_engine/ascendancy/work_orders.py
17. Candidate Foundry: https://github.com/reppiks490/Icarus/blob/85a069f6c45273c8a6c2ce350b23a9129d80eb76/icarus_engine/ascendancy/foundry.py
18. Evaluator cascade: https://github.com/reppiks490/Icarus/blob/85a069f6c45273c8a6c2ce350b23a9129d80eb76/icarus_engine/ascendancy/evaluator.py
19. APEX evidence contracts: https://github.com/reppiks490/Icarus/blob/85a069f6c45273c8a6c2ce350b23a9129d80eb76/icarus_engine/apex/contracts.py
20. APEX evidence store: https://github.com/reppiks490/Icarus/blob/85a069f6c45273c8a6c2ce350b23a9129d80eb76/icarus_engine/apex/store.py
21. ASCENDANCY native UI: https://github.com/reppiks490/Icarus/blob/85a069f6c45273c8a6c2ce350b23a9129d80eb76/icarus_engine/ascendancy-ui.js
22. Current coordination: https://github.com/reppiks490/icarus-owner-actions/blob/main/coordination/ACTIVE.md

Research references establish relevant methods and bounded precedents. They do not certify this proposed integration or its future performance. A formal property, a simulation result, and a real observed outcome retain different scopes.

## 17. Agent handoff

Before changing canonical source, record the exact base SHA, current coordination claim, paths owned, paths excluded, PR dependencies, schema revisions, experiment/evaluator identities, test commands, and measured results.

Reserve the additive package and test paths. Coordinate UI and server integration with their current owners. Preserve independent qualification and existing source-of-truth ownership.

Report native integration, scientific evaluation, UI verification, and deployment as distinct completion states. Link the exact source revision for every accepted result. Do not convert this document or its reference laboratory into an execution authorization.

## 18. Reference laboratory results

The companion ICARUS_DISCOVERY_REFERENCE_RESULTS.md records the executed benchmark, verification, and limits. The downloadable ICARUS_DISCOVERY_REFERENCE_LAB.zip contains the Python implementation, 37 tests, frozen fixtures, full result traces, and reproduction instructions. It requires the Python standard library only.

At a nine-unit per-case cap across the same eleven diagnostic cases:

| Policy | Correct in-family conditional singletons | Total declared acquisition cost | Diagnostic probes |
| --- | ---: | ---: | ---: |
| Adaptive | 8/8 | 57 | 24 |
| Fixed cheap | 8/8 | 59 | 26 |
| Fixed metadata | 8/8 | 89 | 28 |

Every policy also acquires eleven separate audit readings, whose costs are included. The units are stipulated protocol costs. The two-unit adaptive saving against the stronger cheap baseline is a modest finite benchmark result; it does not establish a general efficiency advantage.

Every policy rejects two detectable outside-family scenarios. A third omitted mechanism is deliberately observationally identical to an in-family model, including on the audit channel, and remains a conditional singleton. Its survival is an exposed detection limit, not a correctly discovered cause.

Four instrument controls distinguish absent adapters from absent or malformed source data. They demonstrate successful construction of an ancestry adapter, ambiguity when both separating sources are unavailable, a constructed clock adapter that cannot measure its incomplete payload, and an unresolved result when the audit cannot be obtained.

The finite consumer repair loop needs three counterexample rounds. Its minimum-record witnesses contain one, one, and two records within their respective frozen scenarios. The final policy agrees with all sixteen development subsets and all twenty-four held-out subsets; removing each individual repair reintroduces failures. These forty inputs are author-visible fixtures, not protected native holdouts or a proof for arbitrary inputs.

Final root verification on Python 3.12.16: all thirty-seven tests pass, including a sweep of 405 fixture/policy/budget combinations; the experiment exits with code zero; regenerated results are byte-identical to the packaged report. An independent reviewer also inspected oracle separation, cost accounting, alias behavior, and witness reduction, and reported no material scientific-logic findings within the declared synthetic scope.

The analytical reference is complete. Native package implementation, native UI integration, real-world measurement, independent empirical assessment, and deployment remain separate milestones.

## 19. Design review

An independent builder review found no material unanswered planning questions in the architecture. It identified one ambiguity: qualification gating must restrict downstream use without hiding failed or unresolved research. Section 4.6 now makes that distinction explicit.

The review is a design assessment. It is not native integration testing or scientific validation of the proposed system.
