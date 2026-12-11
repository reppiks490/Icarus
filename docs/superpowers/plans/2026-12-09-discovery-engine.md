# ICARUS Discovery Engine Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Complete one native scientific investigation from competing executable explanations through a separating experiment, a missing measurement, a counterexample, and an evaluated instrument in the originating Icarus workspace.

**Architecture:** Add a bounded Discovery worker behind ASCENDANCY's existing external research interfaces. Use immutable experiment manifests and a separate replay verifier. Preserve existing source, evaluator, work-order, and dashboard ownership.

**Tech Stack:** Existing Python runtime with standard-library implementation for the first slice; the repository's existing test runner; native HTML and JavaScript for the coordinated UI. No new hosted service is required for this plan.

**Spec:** ICARUS_DISCOVERY_ENGINE_DESIGN.md, accompanying this file. Suggested future canonical paths are docs/superpowers/specs/2026-12-09-discovery-engine-design.md and docs/superpowers/plans/2026-12-09-discovery-engine.md.

**Status:** Implementation plan, not a record of native changes. A separate standalone reference laboratory accompanies the design and provides computed synthetic examples. Its downloadable assessment fixtures are author-visible and are not protected native holdouts.

## Global Constraints

- Inspected base: reppiks490/Icarus at 85a069f6c45273c8a6c2ce350b23a9129d80eb76; refresh exact base and repository instructions before work.
- Proposed additive source root: icarus_engine/discovery_lab. Confirm path availability and acquire current coordination ownership before editing.
- The first model family contains all eight combinations of delay, duplicated ancestry, and wrong consumer, including the healthy baseline.
- All synthetic results retain origin_label=SYNTHETIC_FIXTURE and evidence_kind=derived. They are not observed market evidence.
- The native APEX evidence-kind vocabulary remains observed, derived, reconstructed, inferred, unavailable.
- Acquisition uses exact rational Gini disagreement minus total acquisition cost/16; tie-break descending score, descending gain, ascending cost, then lexicographic probe identity.
- Frozen reference costs: consumer read 1; rerouted replay 2; clock read 1 plus construction 2; ancestry read 1 plus construction 3; independent audit 1.
- Reserve the independent audit before diagnostic acquisition. Compare budget caps 1, 3, 5, 7, and 9; main comparison cap 9.
- Scientific object identity binds the complete DiscoveryManifest, including programs, data, oracle, probes, instruments, cost schedule, budgets, and assessment partitions.
- The governor/executor safe-action set, broker controls, qualification authority, and existing evaluator stage ordering remain unchanged.
- Failed candidates remain failed; repairs create a new candidate with parent lineage.
- Research visibility includes failed, incomplete, stale, and unresolved records. Downstream use follows qualification.
- No import-time workers, network calls, or store creation. GET/read projection performs no experiment.
- Synthetic clock ticks remain inside fixture semantics. A native APEX record uses actual ingestion/calculation metadata and retains the synthetic clock domain in its value.
- Work-order ownership is explicit. No automatic claim expiry or takeover is inferred from the current board.
- All proposed functions in this plan are new unless explicitly marked Existing.

## Review Focus

1. A future event described by presently available evidence must not be confused with future information; test event time separately from actual knowledge time.
2. A mixed fault or outside-family signature must not be forced into a single-cause verdict; test both contradiction and observational alias.
3. An interrupted write or cancelled run must preserve committed observations and never acquire a conclusive scientific result by default.
4. A manifest/program/instrument mismatch must make the result unusable for promotion while preserving its research visibility.
5. A completed work order with evaluator FAIL must render as completed work and a failed candidate; neither the UI nor the bridge may relabel it as success.

---

## Scope and ordering

Tasks 1–7 create a deterministic scientific worker and independently checked artifacts. Task 8 connects existing research services. Task 9 completes the native interaction after coordination with current UI owners.

After Task 1 freezes contracts, the simulator/model work, instrument work, and verifier fixtures may proceed independently. The experiment runner depends on those interfaces. Native projection follows stable recorded artifacts.

The first native user-facing instrument is **Temporal validity**. The full three-factor model is the controlled research harness used to test discrimination, interactions, and unknowns. Do not imply that the finite harness already diagnoses arbitrary native incidents.

## File map

| File | Responsibility |
| --- | --- |
| contracts.py | Strict input decoding, trace schema, complete manifest identity |
| compiler.py | Eight finite models and executable predicted signatures |
| simulator.py | Independent fixture observations behind a narrow environment interface |
| experiments.py | Candidate partitions, cost-aware acquisition, stopping states |
| instruments.py | Clock, ancestry, and reference-consumer measurement templates |
| runner.py | Bounded attempts, observations, and diagnosis |
| challenges.py | Property witnesses, finite reduction, proposed repairs |
| verifier.py | Independent replay and artifact validation |
| store.py | Immutable local records and current/stale projections |
| bridge.py | Existing work-order, Foundry, and evaluator adaptation |
| service.py | Bounded owner-facing operations and read projections |
| discovery-lab-ui.js | Native investigation controller and accessible result views |
| discovery-lab.css | Scoped presentation aliases and layout |

All Python files are proposed under icarus_engine/discovery_lab. Tests are proposed under tests_engine/test_discovery_*.py. UI files are proposed under icarus_engine.

## Task 1: Freeze the manifest, trace, and result contracts

**Files**

- Create icarus_engine/discovery_lab/__init__.py.
- Create icarus_engine/discovery_lab/contracts.py.
- Create tests_engine/test_discovery_contracts.py.

**Interfaces**

    decode_manifest(raw: bytes) -> dict[str, Any]
    normalize_manifest(body: Mapping[str, Any]) -> dict[str, Any]
    manifest_digest(manifest: Mapping[str, Any]) -> str
    normalize_trace(rows: Sequence[Mapping[str, Any]], *,
                    clock_domain: str) -> tuple[dict[str, Any], ...]
    knowledge_status(row: Mapping[str, Any]) -> dict[str, Any]

Manifest fields: schema_version, source_repo, source_commit, model_space_digest, probe_grammar_digest, instrument_registry_digest, simulator_digest, oracle_digest, program_digest, population_digest, development_ids, assessment_ids, clock_domain, cost_schedule, acquisition_rule, resource_budget, audit_rule, origin_label.

The native v1 manifest schema is icarus-discovery-manifest-v1. Canonical identity includes every listed field. Output identity is a 64-character SHA-256 digest. Exact source commits are 40-character hexadecimal strings. Development and assessment IDs are disjoint.

Trace fields: record_id, event_time, observed_at, source_received_at, local_received_at, transform_completed_at, decision_at, consumed, root_ids, value, measurement_status. Unknown measurement values use null plus an explicit reason. Hidden synthetic fault labels are not trace fields.

Clock domains are synthetic_ticks or utc_milliseconds. Clock values are integers or null. Reject booleans in numeric fields. Native timestamp adapters normalize timezone-aware timestamps explicitly; no implicit local-time interpretation.

knowledge_status returns VIOLATED when a consumed input has a known relevant availability later than its decision cutoff; UNKNOWN when a required clock is unknown and no direct violation is already established; VALID only when all required clocks establish eligibility. event_time alone does not gate information eligibility.

- [ ] Write failing semantic tests, including:

      def test_future_event_can_be_presently_known():
          row = complete_trace_row(event_time=100, observed_at=1,
              source_received_at=2, local_received_at=3,
              transform_completed_at=4, decision_at=5, consumed=True)
          assert knowledge_status(row)["status"] == "VALID"

      def test_missing_local_receipt_stays_unknown():
          row = complete_trace_row(local_received_at=None, consumed=True)
          assert knowledge_status(row)["status"] == "UNKNOWN"

      def test_late_transform_is_direct_witness():
          row = complete_trace_row(transform_completed_at=11,
              decision_at=10, consumed=True)
          assert knowledge_status(row)["status"] == "VIOLATED"

  Define complete_trace_row in this test module with all required fields and known defaults at ticks 1–5. Tests must also reject duplicate JSON keys, bool-as-number, non-finite values, mixed clock domains, overlapping populations, unknown manifest fields, and hidden fault labels in trace rows.

- [ ] Run the focused tests and verify failure before implementation.
- [ ] Implement strict decoding, normalization, clocks, and canonical identity. No business execution or store construction belongs here.
- [ ] Verify that changing a probe, oracle, program, or budget changes the manifest digest.
- [ ] Run python -m pytest tests_engine/test_discovery_contracts.py -q.
- [ ] Commit this self-contained contract boundary.

## Task 2: Implement finite model semantics and an independent environment

**Files**

- Create compiler.py and simulator.py.
- Create tests_engine/fixtures/discovery/development.json and assessment.json from the approved reference-domain specification.
- Create tests_engine/test_discovery_models.py.

**Interfaces**

    compile_models(manifest: Mapping[str, Any]) -> tuple[dict[str, Any], ...]
    predict_signature(model: Mapping[str, Any], probe_id: str) -> int
    FixtureEnvironment.observe(probe_id: str, *,
        instrument_ids: tuple[str, ...]) -> dict[str, Any]

Models contain explicit candidate parameters for all eight combinations of the three declared factors. Predictions are deterministic integer signatures. The environment returns measured fixture payloads through its narrow interface; the acquisition policy receives no truth label or fixture scenario object.

Keep candidate prediction and fixture truth implementation independent. The initial declarative truth tables are authored separately from predict_signature. Assessment expectations are fixed before evaluating the policy and recorded in the manifest.

- [ ] Write failing tests for healthy, three single-fault, three pairwise-fault, and three-way cases.
- [ ] Add a passive observation fixture that leaves multiple candidates compatible.
- [ ] Add two outside-family cases: one distinguishable by the independent audit and one deliberately observationally aliased under the supported probes.
- [ ] Verify the environment output contains only permitted measurement fields. A fixture identifier is a provenance locator, never an input to hypothesis selection.
- [ ] Implement finite predictions and the independent environment. Keep all fixture labels outside the solver-visible interface.
- [ ] Run python -m pytest tests_engine/test_discovery_models.py -q.
- [ ] Commit the executable domain.

## Task 3: Construct the three measurement instruments

**Files**

- Create instruments.py.
- Create tests_engine/test_discovery_instruments.py.

**Interfaces**

    compile_instrument(spec: Mapping[str, Any], *,
        source_capabilities: Mapping[str, bool]) -> dict[str, Any]
    measure(instrument: Mapping[str, Any], payload: Mapping[str, Any],
        *, decision_at: int) -> dict[str, Any]

Allowed templates are clock, ancestry, and reference_consumer. An instrument binds its template version, implementation digest, input/output schemas, source capability, calibration cases, and clock domain.

clock exposes directly recorded availability and consumption. ancestry exposes verified source-root relations or unavailable; native roots must come from the established APEX lineage resolver. reference_consumer compares the consumed output with an independently implemented calculation.

- [ ] Write failing tests requiring unavailable for an absent source capability, even if a candidate predicts its measurement.
- [ ] Verify that construction does not populate an observation. A measurement exists only after reading the allowed payload.
- [ ] Test clock UNKNOWN, VIOLATED, and VALID against independently specified rows; include the future-event/current-knowledge case from Task 1.
- [ ] Test duplicated roots, independent roots, malformed ancestry, and unknown ancestry as distinct results.
- [ ] Implement the fixed template compiler and measurement handlers. Do not evaluate arbitrary expressions or generate unrestricted acquisition code.
- [ ] Run python -m pytest tests_engine/test_discovery_instruments.py -q.
- [ ] Commit the instrument boundary.

## Task 4: Select experiments and execute the bounded diagnosis

**Files**

- Create experiments.py and runner.py.
- Create tests_engine/test_discovery_experiments.py.

**Interfaces**

    rank_probes(models: Sequence[Mapping[str, Any]], *,
        availability: Mapping[str, bool], remaining_cost: int,
        cost_schedule: Mapping[str, int]) -> tuple[dict[str, Any], ...]
    update_candidates(models: Sequence[Mapping[str, Any]],
        probe_id: str, observation: Mapping[str, Any]
        ) -> tuple[dict[str, Any], ...]
    run_experiment(manifest: Mapping[str, Any],
        environment: FixtureEnvironment, *, policy: str) -> dict[str, Any]

Policies are adaptive, fixed_metadata, and fixed_cheap. The adaptive policy uses the exact score and tie-break from Global Constraints. Fixed policies skip infeasible, uninformative, or unaffordable probes. All three reserve the audit and use identical initial instrument availability.

The native result schema separately carries lifecycle_status, inference_status, semantic_status, origin_label, surviving_model_ids, observations, acquisition_history, spent_cost, reserved_audit_cost, and manifest_digest.

Inference states are IDENTIFIED_WITHIN_DECLARED_FAMILY, AMBIGUOUS, MODEL_SET_MISMATCH, and AUDIT_UNAVAILABLE. semantic_status remains scoped to evaluated synthetic cases; no candidate becomes a real-world causal conclusion.

- [ ] Write a hand-calculated partition test: bucket sizes 2,4,2 produce Gini 5/8. Use fractions.Fraction.
- [ ] Verify the same probe ranking for permuted candidate order and deterministic lexicographic ties.
- [ ] Test full-cost accounting: instrument construction plus measurement plus the reserved audit must fit the budget.
- [ ] Test passive ambiguity, missing instrument, mixed mechanisms, exhausted budget, incompatible audit, and observational alias.
- [ ] Verify unavailable is not passed to update_candidates as zero or another predicted signature.
- [ ] Implement policy ranking and the bounded loop. Record every attempted acquisition and failed construction with the cost actually declared by the protocol.
- [ ] Run each policy at budgets 1,3,5,7,9, reporting all cases.
- [ ] Run python -m pytest tests_engine/test_discovery_experiments.py -q.
- [ ] Commit the complete experiment loop.

## Task 5: Produce witnesses and new repair candidates

**Files**

- Create challenges.py.
- Create tests_engine/test_discovery_challenges.py.

**Interfaces**

    temporal_witness(trace: Sequence[Mapping[str, Any]]) -> dict[str, Any]
    reduce_witness(trace: Sequence[Mapping[str, Any]], *,
        property_id: str, reduction_domain: Mapping[str, Any]
        ) -> dict[str, Any]
    propose_repairs(parent_candidate: Mapping[str, Any],
        witness: Mapping[str, Any], *,
        repair_registry: Mapping[str, Any]) -> tuple[dict[str, Any], ...]

The first temporal witness is a consumed row whose measured availability exceeds the decision cutoff. A changed performance metric is not sufficient.

Allowed initial repairs are explicit reference operations: correct availability admission, collapse verified shared roots, and replace an incorrect consumer rule. Each proposed repair has a new program digest, candidate identity, parent_candidate_ids, and counterexample reference.

For a small frozen trace, exhaustive subset search may establish minimum record count inside that subset domain. For larger traces, a deletion reducer reports only one-minimality under its transformations.

- [ ] Write a direct-witness test from explicit timestamps, without deriving the expected answer through the implementation under test.
- [ ] Verify an unknown availability produces an unresolved property result and no invented witness.
- [ ] Test reduction preserves the violated property and reports its exact reduction domain.
- [ ] Test a repaired program on the known witness and separate benign/mixed cases.
- [ ] Verify a failed parent cannot be changed in place and its old accepted stages cannot be inherited as the repaired candidate's assessment.
- [ ] Implement bounded reduction and repair proposal.
- [ ] Run python -m pytest tests_engine/test_discovery_challenges.py -q.
- [ ] Commit the witness-and-repair capability.

## Task 6: Independently verify and persist the complete experiment

**Files**

- Create verifier.py and store.py.
- Create tests_engine/test_discovery_verifier.py and test_discovery_store.py.

**Interfaces**

    verify_run(run: Mapping[str, Any], *,
        artifacts: Mapping[str, bytes],
        manifest: Mapping[str, Any]) -> dict[str, Any]
    DiscoveryStore.append_spec(spec: Mapping[str, Any]) -> str
    DiscoveryStore.append_attempt(attempt: Mapping[str, Any]) -> str
    DiscoveryStore.append_observation(record: Mapping[str, Any]) -> str
    DiscoveryStore.append_verified_run(run: Mapping[str, Any],
        verification: Mapping[str, Any]) -> str
    DiscoveryStore.project(problem_id: str) -> dict[str, Any]

The verifier recomputes digests, costs, candidate filtering, audit outcome, and declared witnesses with independent reference logic. It validates the whole manifest, not merely the Foundry contract digest.

The store keeps immutable scientific objects and separate attempts. Proposed location is research/discovery_lab.sqlite3. Module import does not instantiate it.

- [ ] Write rejection tests for changed oracle, altered outcome, swapped instrument, stale source/program, omitted failed attempts, and forged cost totals.
- [ ] Test interrupted or partial writes retain the last committed observation and create no completed verdict.
- [ ] Test exact attempt replay is idempotent while a genuinely new attempt retains its own identity.
- [ ] Test staleness affects current projections while failed and historical records remain visible.
- [ ] Implement verifier and persistence using existing repository transaction patterns.
- [ ] Test deterministic recovery using a stopped/restarted local worker fixture. Preserve uncertain external outcomes as unsupported in v1.
- [ ] Run python -m pytest tests_engine/test_discovery_verifier.py tests_engine/test_discovery_store.py -q.
- [ ] Commit independently inspectable execution records.

## Task 7: Bind candidate identity and prepare native evaluator evidence

**Files**

- Create bridge.py.
- Create tests_engine/test_discovery_bridge.py.

**Existing interfaces**

    CandidateFoundry.register(body)
    EvaluatorCascade.register_candidate(body)
    EvaluatorCascade.candidate_definition(candidate_id)
    EvaluatorCascade.record(body)
    ResearchWorkOrderBoard.dispatch(plan, executor_result)
    ResearchWorkOrderBoard.claim(order_id, *, worker_id, owner_subsystem)
    ResearchWorkOrderBoard.snapshot()

**Proposed interfaces**

    prepare_foundry_candidate(manifest: Mapping[str, Any],
        program: Mapping[str, Any], *,
        parent_candidate_ids: Sequence[str]) -> dict[str, Any]
    prepare_evaluator_receipt(verified_run: Mapping[str, Any], *,
        candidate_definition: Mapping[str, Any],
        expected_stage: str) -> dict[str, Any]
    prepare_apex_evidence(verified_run: Mapping[str, Any], *,
        received_at: str) -> dict[str, Any]

Preparation is pure: it creates validated payloads and does not submit or claim work. Actual submission follows the existing authenticated route and declared worker ownership.

Bind the DiscoveryManifest digest into mechanism/metadata and evidence references. Preserve source repository, source commit, candidate ID, contract hash, stage, outcome, metrics, nonempty evidence references, observation time, and resource usage required by the evaluator.

Stage PASS means the declared evaluator-stage criteria passed. It does not mean a research hypothesis became true. The initial native stage is SMOKE_NULLS or LOW_FIDELITY_REPLAY only after its actual prerequisites are complete.

- [ ] Write tests rejecting an unverified run and every identity mismatch.
- [ ] Test that an ambiguous scientific result may satisfy a fixture's expected ambiguity check while remaining scientifically ambiguous.
- [ ] Test a conclusive FAIL completes the work-order projection and leaves the candidate HALTED_FAILED.
- [ ] Test repairing a failed candidate creates a new identity with retained parent references.
- [ ] Test APEX preparation uses derived with explicit synthetic provenance and actual record timestamps; synthetic ticks stay inside the value.
- [ ] Test no authority field can become true and no protected holdout is fabricated from bundled fixtures.
- [ ] Implement payload adaptation. Do not change GovernorExecutor's allowlist, evaluator stages, or claim semantics.
- [ ] Run python -m pytest tests_engine/test_discovery_bridge.py -q plus the affected native evaluator/work-order tests.
- [ ] Commit the research boundary adapter.

## Task 8: Add bounded native service operations

**Files**

- Create service.py.
- Add focused service tests.
- Modify existing native routing only under an up-to-date coordination claim and in cooperation with its current owner.

**Proposed service interfaces**

    DiscoveryService.snapshot(problem_id: str | None = None) -> dict[str, Any]
    DiscoveryService.create_problem(body: Mapping[str, Any]) -> dict[str, Any]
    DiscoveryService.prepare_run(body: Mapping[str, Any]) -> dict[str, Any]
    DiscoveryService.run_bounded(body: Mapping[str, Any]) -> dict[str, Any]
    DiscoveryService.cancel_attempt(attempt_id: str) -> dict[str, Any]

Proposed HTTP paths are /api/discovery-lab for read projection and explicit bounded admin actions for problem/run preparation and execution. These are proposed paths, not currently available endpoints.

Preserve native authentication before body parsing, viewer restrictions, selected-workspace scope, body limits, and trading-control fingerprint checks. The service supports only the fixed v1 operators.

- [ ] Write tests that GET starts no work and creates no store by importing a module.
- [ ] Test unauthorized and viewer requests before mutation/body side effects.
- [ ] Test selected-workspace mismatch, malformed payload, missing source, bounded cancellation, and repeated execution requests.
- [ ] Implement the service and coordinate route registration. Preserve existing research routing and independent submission.
- [ ] Run the focused HTTP tests and relevant existing route regressions.
- [ ] Commit the native service connection.

## Task 9: Complete the native probe-to-instrument interaction

**Files**

- Create icarus_engine/discovery-lab-ui.js and discovery-lab.css.
- Add a focused JavaScript/browser test harness in the existing repository test pattern.
- Coordinate the native subsystem attachment; do not independently replace dashboard.html or server.py.

**Proposed UI interface**

    createDiscoveryView(container, {
      readContext, inspectReceipt, returnToOrigin,
      fetchSnapshot, prepareRun, executeRun, cancelAttempt
    }) -> { setSelection, renderSnapshot, destroy }

readContext returns workspace, selected event, source revision, and cutoff. Frozen branches retain their captured origin. Moving the global selection cannot rewrite an existing run.

The initial view has a precise candidate comparison, an experiment timeline, an instrument inspector, and the temporal-validity result. A richer method landscape follows only when it has real executable candidates to display.

- [ ] Write interaction checks for selected-event continuity, branch freezing, unknown availability, failed/ambiguous visible results, and completion-versus-success distinction.
- [ ] Verify one complete journey: open investigation → inspect rival models → select probe → construct instrument → run → inspect witness → attach evaluated temporal-validity instrument.
- [ ] Add keyboard equivalents for every action. Use a structured theory outline and stacked comparison on mobile. No action requires dragging.
- [ ] Display causal hypotheses, software dependencies, evidence relations, and ancestry as separately labeled relationship types.
- [ ] Preserve synthetic designation, actual measurement time, stale state, and evaluation scope in exported results and the original context.
- [ ] Implement the controller using the coordinated native selection/inspector contract. Do not add a new framework solely for this feature.
- [ ] Verify at 390, 768, and 1440 CSS pixels, with keyboard and reduced motion. Record actual browser findings; do not infer visual quality from unit tests.
- [ ] Commit the complete native workflow.

## Completion record

Record the exact final commit, coordination claim, test commands and observed results, fixture and evaluator digests, native route behavior, browser widths, remaining unknowns, and qualified versus unqualified output states.

The first acceptance demonstration must include both a successful instrument and a truthful unresolved case. A failed candidate that remains inspectable is expected behavior.

Native implementation, visual review, independent scientific assessment, and deployment are separate statuses. This plan authorizes none of those merely by existing.

## Plan self-review

- Spec coverage: Tasks 1–7 cover the deterministic scientific core and result integrity; Tasks 8–9 cover native operation and interaction. Broader simulation, stochastic inference, open-ended code evolution, learned abstractions, and automatic new measurement discovery are explicit later research tracks.
- Interface consistency: proposed functions consume the same immutable manifest, trace, and result vocabulary; native interfaces are separately identified.
- Review Focus coverage: temporal distinction in Tasks 1/3/5; mixtures and alias in Tasks 2/4; interruption in Task 6; identity binding in Tasks 1/6/7; completion versus success in Tasks 7/9.
- Reviewer finding resolved: qualification restricts downstream promotion; research visibility includes all recorded outcomes.
- Recommended execution method for a future implementation: subagent-driven after contract freeze, with independent review of the experiment and verifier logic.
