# AURA research expansion design

Date: 2026-12-09 America/Chicago (execution crosses 2026-12-10 UTC).
Source baseline: Icarus 4a14d547a9939866d95a4656c1bc11a673f6dc33, tree1746cbae962c6f6ba83fbdb5568f61fb2ec30677.
Coordination session: chatgpt-20261210-aura-expansion-0a4241; initial claimd231a180ee3d209fe3373b0975d9e1f3baac89d5.

## Goal

Implement a connected native research program beyond the existing SMOKE_NULLS worker: deterministic source adaptation and provenance consumption; faithful candidate replay; measured ablation and chronological fitting; complete trial accounting; uncertainty, drift and execution-cost diagnostics; durable bounded experiment execution; read-only evidence projection; and a source-bound federation capability graph. Produce executable positive and negative evidence and independently reviewed integrations. Research or archive creation alone does not satisfy this specification.

## Binding constraints

- Preserve the existing evaluator's stage order, candidate identity, source identity, budget accounting and authority restrictions. No fabricated receipts or stage skipping.
- A candidate mechanism must be the mechanism actually evaluated. Existing run_backtest installs PulseStrategy; adding AURA requires an explicit faithful replay-only policy seam, with legacy behavior unchanged.
- Candidate metadata participates in candidate identity. Every stage protocol, threshold, baseline and data identity must be preregistered before admission. Later fitted artifacts do not silently rewrite the admitted mechanism.
- Admission is independently controlled. Preserve legacy exact five-field registrations and add a versioned, consumed provenance binding. Candidate text cannot grant development authority or resolve source/receiver semantics.
- The current December market-data path remains blocked by NO_GOVERNING_DEVELOPMENT_ENROLLMENT, IEX_INTERVAL_BOUNDARY_UNVERIFIED and HISTORICAL_RECEIVER_MAPPING_UNAPPROVED. Do not export its labels, change the governing cutoff, or run scientific evaluations on it. Permitted synthetic fixtures can qualify implementation.
- Use existing native components where their semantics match. Fitted augmentation and ablation must state exactly which mechanism contribution was measured; predictive association is not causal proof or market qualification.
- Bounded, finite, deterministic or fully recorded computation; no arbitrary candidate code, dynamic candidate module imports, provider fetch, external spend, background startup, desktop restart or live-order activation.
- Evidence must retain source/data/protocol/implementation identity and real measured results. Distinguish operational refusal, interrupted work, scientific FAIL, INCONCLUSIVE and PASS. Retried submissions preserve exact retained artifacts and resource accounting.
- Preserve source confidentiality and notices. No raw licensed market rows, credentials or signed download URLs in public source/artifacts.
- Respect current repo-qualified reservations. server.py, dashboard, native workbench, external_qlib files, capabilities.py and ascendancy-ui.js are active peer boundaries. A read-only projection/export can ship independently; connecting peer UI requires a mutually accepted interface.
- Each implementation receives independent task review and the integrated branch receives a broad review. Actual Windows checks qualify platform-specific input admission. Source identity must match hosted verification.

## Architecture

The independent registry admits exact input bytes and a versioned provenance record. Fixed native measurement modules consume those inputs, the immutable candidate, and its preregistered stage protocol. A common durable stage runner retains the request/report/artifacts and submits the real result to EvaluatorCascade. A trial ledger records all declared attempts and their outcomes. An explicit bounded queue invokes only registered native stages and cannot start itself. Diagnostics and operator projections read retained measurements; they do not mint scientific or execution authority.

Native sequence: CONTRACT_VALIDATION -> SMOKE_NULLS -> LOW_FIDELITY_REPLAY -> ABLATION -> WALK_FORWARD. Protected/OOS and later qualification remain separate gates until their actual independent protocols are implemented and evidenced. Fitting can produce research artifacts before a stage is eligible, but stage submission follows the sequence.

Ablation compares baseline versus baseline augmented by the immutable AURA score under identical explicit training/evaluation conditions. WALK_FORWARD applies the preregistered paired procedure to later disjoint evaluation windows. Existing native trainers.logit fit/predict provides a bounded reusable fitting implementation; the active Qlib peer remains a separate producer.

## Interface ownership

Root owns shared stage orchestration, CLI, verification routing and final integration. Task1 owns registration/provenance and existing smoke consumer changes. Task2 owns the replay-only seam and replay measurement. Task3 owns actual paired fitting and chronological measurement. Task4 consumes Task3 for removal/refit comparisons. Later tasks own trial accounting, diagnostics, queue, projection and capability graph modules. Algorithms expose pure bounded measurement functions; the common host owns admission, persisted receipts and native resource accounting.

Exact APIs are settled in the task briefs before dependent implementation. Any change requires a recorded ruling and producer/consumer update. Independent worktrees may proceed concurrently on disjoint files; shared changes integrate sequentially.

## Completion evidence

Demonstrate the connected program from admitted fixture bytes through real smoke, replay, ablation and walk-forward receipts, retaining negative outcomes. Demonstrate corrupt input/artifact refusal, future-information refusal, coarse/incomplete tape refusal, native stage-order refusal, honest uncertainty/risk diagnostics, complete trial inventory, bounded queue recovery and duplicate-submission protection. Run actual projection rendering and its negative-state tests. Record the wider federation's inspected revisions and reachable integration contracts. No synthetic experiment is a trading performance claim.
