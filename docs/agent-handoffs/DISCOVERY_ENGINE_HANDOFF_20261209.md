# ICARUS Discovery Engine — durable agent handoff

Date: 2026-12-09 UTC.  Coordination session: `chatgpt-20261209-discovery-engine-publish-2141`.

## Exact scope and status

This branch publishes a **previously implemented, standalone synthetic analytical reference laboratory** together with the complete Discovery Engine architecture, nine-task native integration plan, measured results, reproduction record, and immutable source archive. The native `icarus_engine/discovery_lab` service, native dashboard, and evaluator bridge described in the plan **are not installed by this branch**. No deploy, paper engine restart, market/provider retrieval, broker/order action, expensive compute, protected holdout, or native qualification was performed in this publication.

Canonical target: `reppiks490/Icarus`, isolated branch `chatgpt/discovery-engine-reference-handoff-20261209`, parent main SHA `4f4acd840ffd6aa4e38cc0ce7625779744f41d7f` at branch creation. Earlier research read `85a069f6c45273c8a6c2ce350b23a9129d80eb76`. Re-evaluate latest main, PRs and reservations before native implementation. This branch should remain a draft until independent review, coordination, and intended test gates are satisfied.

## Publication map

- `docs/superpowers/specs/2026-12-09-discovery-engine-design.md` — full scientific/product architecture and source register (original reference text).
- `docs/superpowers/plans/2026-12-09-discovery-engine.md` — detailed nine-task native implementation plan (original reference text).
- `docs/icarus/DISCOVERY_ENGINE_REFERENCE_RESULTS_20261209.md` — measured synthetic results and limitations (original reference text).
- `research/discovery_reference/README.md` — lab model, formulas, CLI, fixtures, evaluation boundaries and method references.
- `research/discovery_reference/lab.py` — executable reference diagnosis and finite policy-repair loop.
- `research/discovery_reference/test_lab.py` — regression tests.
- `research/discovery_reference/fixtures/diagnostic_cases.json`, `consumer_cases.json`, `manifest.json` — frozen experiment and repair fixtures.
- `research/discovery_reference/results.json` — machine-readable run and trace outputs.
- `research/discovery_reference/root_verification.txt`, `verification.txt` — captured verification records from source package.
- `research/discovery_reference/ICARUS_DISCOVERY_REFERENCE_LAB.zip` — immutable convenience archive of the entire source reference package; extracted files are also committed for browsing.
- `research/discovery_reference/SOURCE_CHECKSUMS.sha256` — SHA-256s for the committed reference files and archive, generated from recovered Library artifacts.

## Fresh verification on recovered artifacts

Used the archived `reference_lab` in a temporary directory, with Python 3.13.5 in this container (the original archived verification used Python 3.12.16):

```bash
cd research/discovery_reference
python -m unittest -v test_lab
python lab.py
```

Observed **37 tests, 0 failures**. `lab.py` exited 0 and produced the declared diagnostic and repair summary. A separate rerun into a new temporary copy generated `results.json` **byte-for-byte identical** to the committed source archive. The packaged report has SHA-256 `1f033bf7f8180b3e8dc6dbabbb1b76b31bace837a7dc2826260c8806061335ce`.

At nine cost units per case, across the finite declared diagnostic scenarios, adaptive acquisition identified 8/8 in-family known cases with total acquisition cost 57, compared with 8/8 at cost 59 for fixed-cheap and cost 89 for fixed-metadata. This is **synthetic fixture behavior only**, not market prediction or generalized research effectiveness. A deliberately aliased omitted mechanism remains indistinguishable using the available observations. The repair loop yielded 3 reduced failure witnesses and a final finite consumer policy passing 16 development and 24 author-visible holdout subsets. All test fixture labels are available to authors; they are **not protected independent holdouts**.

## Operating principles / truth contracts

- Every claim remains tied to source and as-of semantics; independent records with shared ancestry do not become independent evidence.
- A job completing is different from a scientific hypothesis passing. Retain refuted, ambiguous, stale and unavailable states.
- The decision/search model is finite and source-qualified, with exact rational disagreement calculation, explicit instrument acquisition cost, and separate raw observation readings from candidate predictions.
- `observed_at` and `received_at` have separate meanings; local synthetic ticks never masquerade as production timestamps.
- Candidate repair generates a new lineage member, never overwrites the failed candidate.
- Work-order claims and general administrative receipts do not certify scientific completion; the relevant domain/evaluator receipt remains authoritative.
- Existing ASCENDANCY evaluator stages, protected-holdout consumption, production authority boundaries and broker controls are unchanged. `execution_authorized=false`, `production_decision_authorized=false`.

## Starting points for the next agent

1. Refresh `main` SHA and repository AGENTS.md and central owner-actions `coordination/START_HERE.md`, `ACTIVE.md`, `collisions.json`, and relevant directives. Create **your own** coordination session, claim exact new files, and check existing active reservations before code or shared contracts.
2. Read design sections 3–11, 14–17; read the nine-task plan entirely, including Review Focus and file-map. The proposed additive native package is `icarus_engine/discovery_lab`; no native implementation is claimed in this PR.
3. Execute Task 1 first: define `DiscoveryManifest`, immutable trace and result identity, source clocks, authority flags, fixture isolation and fresh negative tests **before** implementing any native behavior. Avoid revising existing APEX evidence-kind vocabulary.
4. Implement Tasks 2–6 as a pure deterministic worker with small allowlisted instrument operations, idempotent persistence and independent replay verifier. Use reference lab to guide behavior, not as proof that native contracts are correct. Record RED-then-GREEN TDD evidence.
5. Task 7 must verify source/result provenance before adapting results to the existing `icarus_engine/ascendancy/foundry.py`, `evaluator.py` and `work_orders.py`; the evaluator must retain independent authority and stage ordering. Do not feed research fixture pass/fail into protected qualification.
6. Task 8 should add only explicitly owner-authenticated, bounded, typed research operations without introducing import-time workers, network calls, storage side effects on read, or any production-execution path.
7. Task 9 requires coordination because native dashboard/server and Horizon investigation paths are held by related active sessions (including `chatgpt-20261209-superpowers-investigation-2108` and `chatgpt-20261209-investigation-evidence-gate-2136`). Avoid editing `dashboard.html`, `server.py`, and their reserved JS files until mutual cooperation or release.
8. Demonstrate the complete native acceptance case: from a selected investigation with three compatible explanations, choose a separating experiment, construct a missing measurement, run with independent observations, inspect a minimal counterexample, preserve an unresolved alias case, evaluate a repaired instrument, and return to the originating event without changing its historical cutoff.
9. Full project test suite, browser/mobile responsive checks, failure injection, proof of no broker/production authority, and exact-head CI must pass before considering native completion. Publish precise test names, counts, fixtures, commits, negative cases, PR dependencies and remaining blockers in a new central HANDOFF event.

## Related ongoing work to avoid colliding with

On 2026-12-09 observed open: `Icarus#602` unified research workspace; `Icarus#607` Icarus II workbench; `Icarus#609` Horizon investigation/portfolio UI; `Icarus#610` verification evidence. The exact state may change. Inspect central reservations and PR heads immediately before native integration. Do not treat a PR's initial verification claim as evidence of current integrated health.

## Risks, exclusions, and acceptance

- The reference lab has simple deterministic oracles, an eight-model family, finite fixture policies and exact costs; it has no noisy-real-world capability, automatic source discovery, sandboxed LLM code generation, physical measurement access, or validated market alpha.
- It does **not** provide native use of the simulated instruments, actual module execution against Icarus's engine, a UI control, native authorization tests, or tests for full end-to-end Icarus acceptance.
- New model classes, stochastic observations, and missing telemetry require new science/evaluation contracts; do not silently infer from the synthetic reference.
- Do not change production broker arming, order routes, sizing, strategy state, protected promotion, provider collection, or hosted deployment as part of this project without separate authorization and gates.

**Hand-off completion for this publication** means exact documentation, runnable reference source, fixtures, test outputs, successful branch readback, reviewable PR, and current central coordination record. **Native Discovery Engine completion** remains a separate, substantial implementation program and must never be conflated with publishing this research package.
