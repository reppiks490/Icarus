# ICARUS Synthesis R1: Agent Handoff

Date: 2026-12-09. Classification: additive, synthetic-only source candidate. No production promotion.

## First read

- Owner intent: build a system that identifies missing measurements, composes safe instrumentation, performs discriminating experiments, learns from counterexamples, and makes verified capabilities reusable across ICARUS without replacing existing owners.
- Active workstream: `chatgpt-20261209-synthesis-instruments-2135`; home repository `reppiks490/Icarus`; branch `chatgpt/synthesis-instruments-20261209`; initial base `85a069f6c45273c8a6c2ce350b23a9129d80eb76` (2026-12-09).
- Canonical coordination: `reppiks490/icarus-owner-actions/coordination/START_HERE.md`, `ACTIVE.md`, `collisions.json`; workstream registration and PLAN event are in its session and date-partitioned event directory.
- Source requirements: `reppiks490/icarus-context-ledger/dispatch/RIOS_CHARTER.md` @ `f4f78487bfc355ad93d32de19d2a3b689c66ddfd`.
- Design: `docs/superpowers/specs/2026-12-09-synthesis-instrumentation-design.md`.
- Plan: `docs/superpowers/plans/2026-12-09-synthesis-instrumentation.md`.
- Proof artifact: `docs/icarus/fixtures/synthesis-r1-synthetic.json` (synthetic-only receipt; digest verifies integrity, not source authenticity).

## Implemented in this candidate

1. `icarus_engine/synthesis/kernel.py`: finite declared world predictions, three probe operations, one strict calibration adapter, typed/authority/visibility/budget checks, exhaustive bounded probe-set ranking and exact within-fixture posterior filtering.
2. `icarus_engine/synthesis/challenge.py`: separate deterministic evaluator object containing the test world, receipt/observation timing and provenance admission, deletion-minimized negative duplicate-ancestry counterexample, equal-budget comparators, frozen JSON receipt, semantic verification, exclusive restart-safe write, bounded independent-process verification.
3. `icarus_engine/synthesis/__main__.py`: `python -m icarus_engine.synthesis` to create a synthetic result; `--verify` to validate an existing result.
4. `tests_engine/test_research_synthesis_slice.py`: isolated standard-library tests for type safety, evidence admission, discriminating probes, posterior abstention, limited fixture replay, negative minimization, tampering, idempotency and independent-process readback.

### Verifiable local commands

From the repository root with Python 3.10+:

```bash
python -m unittest discover -s tests_engine -p test_research_synthesis_slice.py -v
python -m icarus_engine.synthesis --source-ref 85a069f6c45273c8a6c2ce350b23a9129d80eb76 --output /tmp/icarus-synthesis-r1.json
python -m icarus_engine.synthesis --verify /tmp/icarus-synthesis-r1.json
python -m icarus_engine.synthesis --source-ref 85a069f6c45273c8a6c2ce350b23a9129d80eb76 --output /tmp/icarus-synthesis-r1.json
```

Last locally observed in isolated container using Python 3.13.5: **47 focused unittest checks, all passed**. Independent-process CLI verify returned `VERIFIED_SYNTHETIC_ONLY`; a second write to the same receipt was idempotent. The bundled synthetic receipt ID is `99840b1e68608f32c0a2b91b178586691af9a4e68967489011521e8e185bedb0`, source ref points to the starting `Icarus/main` revision, *not the subsequent feature-branch commit*. Publication/readback and hosted checks must be recorded separately; local tests alone do not certify a native or owner-PC deployment.

The planner's selected probes are `x` and `z` at cost 2. They distinguish four registered noiseless explanations; `xz` alone costs 2 and leaves two. A round-robin `x,z` comparator does equally well: **no synthetic benefit over that baseline is claimed**. The negative case reduces a three-record ancestry collision to two records. This demonstrates the design mechanics, not real information gain, statistical significance, causal identification, reliable generalized instrument generation, or trading performance.

## Reproducer and independent QA

- Fetch the draft PR's exact head. Validate every source blob against the stored receipt/PR readback identities before acting on it.
- In a clean directory with Python 3.10+, run the focused unittest command and CLI verify; compare receipt IDs, output count and status.
- Manually inspect registered models and held-out evaluator separation. The model class and default fixture world are readable in the repository; this is runtime separation, **not a cryptographic blind experiment**.
- Challenge source identity, timing, duplication, count calibration, units, privacy class and authority with new negative fixtures. Treat falsification as valuable; do not silently widen inference.
- Review restart behavior: a write-once hard link makes publication atomic on a filesystem that supports same-volume hard links; elsewhere the writer must fail closed. Inspect partial/interrupted-file cases on supported platforms.
- Request an **independent reviewer**. This candidate has author-run tests, not independent scientific signoff.

## Integrations: documented seam, not active wiring

| Existing owner | Potential input/output of Synthesis | Gate before wiring |
|---|---|---|
| APEX `worlds.py` | Provide explicit likelihood support per registered world/observation, preserving caller-supplied model authority. | Qualified observation model, calibration, abstention and source pins. |
| APEX `information_gain.py` | Supply a discriminability/cost estimate with `kind=registered_noiseless_fixture`, not a calibrated confidence. | No rebranding fixture entropy as real-world information gain. |
| APEX `unknown_force.py` | Take unexplained residual signatures as *questions* to distinguish. | No automatic assignment of real latent causes. |
| PROMETHEUS/ORACLE | Export an eligible experiment candidate, declared alternatives and a rerun condition. | Preserve router's fresh-evidence eligibility and negative-result semantics. |
| DAEDALUS/ASCENSION | Provide frozen synthetic case plus independent review protocol. | Protected tails and promotion decisions remain exclusively theirs. |
| NEXUS/AION/ARGUS/ATHENA | Consume verified temporal/provenance evidence under each owner's distinct semantics. | No raw evidence-tier integer mapping; no candle-proxy promotion to actual depth. |
| SuperMesh-X | Request a compatible, read-only capability plan. | Real provider availability, permission, privacy and source freshness independently verified. |
| Native dashboard/Horizon | Future read-only visualization of receipts and rival model separation. | Coordinate with active native UI claims, avoid `server.py`, dashboard, JS/CSS changes. |

## Explicit blockers and open risks

- There is no claimed real-data integration, external experiment, holdout, generated arbitrary program, learned source model, real measurement-probe creator, or deployed UI. The first prototype uses a **fixed restricted vocabulary** and strict adapter; automatic instrument synthesis is future work.
- Fixed uniform model prior, deterministic predictions and no noise are illustrative; the posterior is only within four chosen alternatives. Out-of-model or missing outcomes abstain/reject; independent observation likelihood calibration remains undone.
- Receipt SHA-256 is integrity, not provenance authentication or trust. The source revision field is caller-provided; consumer must independently pin the feature-branch SHA and verify source/test identities.
- Local focused tests are not the main repository's full test suite. Hosted CI, Windows qualification, owner-PC adoption, independent review, and external source applicability are separate.
- No production/private source data, provider calls, added expense, changes to active coordination defaults, live broker arming, or background schedules are authorized.

## Parallel follow-on assignments (claim a new non-overlapping path before editing)

- **Instrument compatibility:** propose and qualify a generic operation-to-operation contract algebra with explicit unit/clock/ancestry mappings; use synthetic tests before adapter code generation.
- **Evaluation scientist:** construct a sealed noisy/partial-observation benchmark, counterfactual probe oracle and equal-budget baselines; prove results remain no better than fair baselines when they do.
- **Independent QA:** source-identity readback, exact-head hosted tests, Windows/NTFS exclusive-hardlink behavior, failure-injection, out-of-model/noisy cases and review of claimed separation.
- **Architecture reviewer:** compare the Synthesis handoff contract against currently deployed APEX, RIOS, ORACLE/PROMETHEUS, DAEDALUS and AION data contracts without writing to their state.
- **Owner UI reviewer:** only after separate integration approval, define a read-only receipt inspector over existing dashboard/Horizon seams. Coordinate with active native UI sessions.

## Resume protocol

Read owner-actions current records; do not trust this document for live coordination freshness. Adopt the PR's exact head, fetch and verify all blobs, run the focused tests and verify the fixture receipt. File a fresh `PLAN`/`CLAIM` for new paths; avoid active collisions. Continue in an isolated branch and attach every observed test/run receipt. Never use a research receipt as a trade or release authorization. Keep negative findings, unresolved scientific questions and real deployment evidence separate.
