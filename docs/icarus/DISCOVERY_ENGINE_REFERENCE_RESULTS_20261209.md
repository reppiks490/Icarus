# ICARUS Discovery Engine — Executed Reference Results

Date: December 9, 2026, America/Chicago.

## What is complete

A runnable, standard-library Python laboratory demonstrates a finite discovery loop and a separate counterexample-guided consumer repair loop. The package contains executable code, declarative fixtures, tests, machine-readable results, and reproduction instructions.

This is a synthetic analytical reference. It does not modify native Icarus, execute a live provider, establish a market advantage, or grant native qualification. The accompanying architecture and implementation plan describe the proposed integration separately.

## Verification

The author and root independently ran the suite. A separate reviewing agent inspected the core logic and independently reproduced the experiment.

| Check | Observed result |
| --- | --- |
| Root Python runtime | 3.12.16 |
| Unit tests | 37 passed |
| Exhaustive acquisition-accounting test | 15 fixtures × 3 policies × 9 budget caps = 405 combinations |
| Experiment CLI | Exit code 0 |
| Regenerated report | Byte-identical to the packaged results.json |
| Independent scientific-logic review | No material findings within the declared synthetic scope |

The review checked separate observation and prediction paths, exclusion of assessment labels from the planner, cost and audit accounting, mixed mechanisms, outside-family behavior, and witness reduction. This was code and protocol review; it was not independent empirical validation on real data.

From an extracted reference_lab directory:

    python lab.py
    python -m unittest -v test_lab

Python 3.10 or newer is required. No third-party packages, network calls, or model API calls are used. Running lab.py regenerates results.json; --output PATH selects another destination.

## 1. Diagnostic experiment

The candidate family has three binary mechanisms:

- L: a historical event record is used before its availability time.
- A: several records share one ancestry root.
- C: the actual consumer differs from the requested consumer.

All eight combinations are present, including the healthy baseline and mixed mechanisms. The main benchmark contains eight in-family scenarios and three outside-family scenarios. Four additional instrument controls are evaluated separately.

The passive discrepancy reveals only whether at least one of the three mechanisms is present. An incident therefore leaves seven candidates alive. The system chooses among a consumer-route measurement, a controlled rerouted replay, a clock measurement, and an ancestry measurement. It also acquires a separately supplied audit reading.

### Selection and cost

For the current finite candidate set V, each probe partitions candidates by predicted answer. The adaptive score is:

    Gini disagreement = 1 - sum((partition_size / len(V)) ** 2)
    score = Gini disagreement - acquisition_cost / 16

Calculations use exact rational arithmetic. Acquisition cost includes reading the measurement and constructing its adapter when required. Ties use greater gain, lower cost, and lexicographic probe ID. The policy is greedy; global optimality is not claimed.

Frozen costs are consumer read 1, rerouted replay 2, clock read 1 plus build 2, ancestry read 1 plus build 3, and audit 1. Every policy reserves the audit unit before diagnostic acquisition. The audit is not selected by disagreement because all declared models predict the same audit response.

The baselines have fixed orders:

- Fixed cheap: consumer, replay, clock, ancestry.
- Fixed metadata: clock, ancestry, consumer, replay.

They share the candidate family, source access, costs, budget caps, and audit requirement. They skip infeasible, uninformative, attempted, or unaffordable probes. Costs are declared units, not measured dollars, wall time, or API tokens.

### Complete budget comparison

All totals cover the same eleven benchmark scenarios and include eleven audit acquisitions. In-family coverage counts a correct conditional singleton whose audit passed.

| Per-case cap | Policy | In-family coverage | Total acquisition cost | Diagnostic probes |
| ---: | --- | ---: | ---: | ---: |
| 1 | Adaptive | 1/8 | 11 | 0 |
| 1 | Fixed cheap | 1/8 | 11 | 0 |
| 1 | Fixed metadata | 1/8 | 11 | 0 |
| 3 | Adaptive | 2/8 | 31 | 10 |
| 3 | Fixed cheap | 1/8 | 21 | 10 |
| 3 | Fixed metadata | 1/8 | 21 | 10 |
| 5 | Adaptive | 4/8 | 39 | 18 |
| 5 | Fixed cheap | 4/8 | 41 | 20 |
| 5 | Fixed metadata | 2/8 | 51 | 20 |
| 7 | Adaptive | 8/8 | 57 | 24 |
| 7 | Fixed cheap | 8/8 | 59 | 26 |
| 7 | Fixed metadata | 8/8 | 65 | 27 |
| 9 | Adaptive | 8/8 | 57 | 24 |
| 9 | Fixed cheap | 8/8 | 59 | 26 |
| 9 | Fixed metadata | 8/8 | 89 | 28 |

The main cap-nine result is a two-unit adaptive saving against fixed cheap. The larger saving against fixed metadata depends on that baseline's expensive early instrumentation. At cap three, adaptive search spends more to identify one additional in-family scenario. Equal budget caps are not equal realized spending.

This small hand-designed benchmark does not establish general superiority or a realistic economic advantage. It makes the acquisition policy and its tradeoffs inspectable.

### Outside-family results

All three policies reject two of the three outside-family fixtures. Those two fixtures supply nonzero audit readings that contradict every declared candidate.

The third omitted mechanism matches every permitted observation of the ancestry model, including the audit. It remains a conditional singleton at full budget. This is a deliberate detection failure. The protocol cannot distinguish mechanisms that produce identical observations under every available probe.

The runtime exposes the conditional nature of its surviving candidate. It does not claim that the real mechanism has been established or that its model family is complete.

### Instrument controls

| Control | Observed behavior | Declared cost |
| --- | --- | ---: |
| Clock source absent, ancestry source available | Builds ancestry_v1 and separates the ancestry candidate; audit passes | 8 |
| Clock and ancestry sources absent | Preserves two candidates: late availability and shared ancestry | 4 |
| Clock source present but availability field absent | Builds clock_v1, fails to obtain the measurement, and preserves both candidates | 7 |
| Audit reading absent | One diagnostic candidate remains, but audit_unavailable keeps the result unresolved | 7 |

Building an adapter does not create a source measurement. A failed read is charged and recorded; it does not become zero, a predicted signature, or a fabricated observation.

Instrument construction here instantiates two allowed measurement adapters. Open-ended measurement invention is a future research track.

## 2. Executable consumer repair

A second loop executes an integer-valued event consumer. Its finite repair language has eight policies formed by enabling or disabling:

1. Availability admission at the cutoff.
2. One eligible record per ancestry root.
3. Routing to the requested consumer.

The initial consumer disables all three repairs. A checker compares outputs with hand-authored expected totals. On failure, a reducer enumerates every record subset of the failing scenario and returns one with the minimum failing record count. The synthesizer then selects a policy satisfying all accumulated development witnesses.

| Round | Failure exposed | Original records | Minimum-record witness | Expected total | Actual total |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | Wrong consumer | 2 | 1 | 5 | 0 |
| 2 | Late availability | 2 | 1 | 0 | 7 |
| 3 | Shared ancestry | 3 | 2 | 3 | 6 |

The final policy enables all three repairs and agrees with:

- 16 of 16 development subsets.
- 24 of 24 held-out subsets.

Removing the availability repair causes two development failures. Removing ancestry handling causes two. Removing correct routing causes twelve.

These ablations show that each repair matters on this finite fixture population. The witness minimum applies only to record subsets of the originating frozen scenario. Agreement on forty specified inputs does not prove correctness on arbitrary values or programs.

The expected totals are declarative subset tables. They do not call the consumer implementation. Assessment outputs are checked after the repaired policy is selected, but all downloadable fixtures are author-visible. They are not secure or externally held blind tests.

## 3. What transfers into the native design

The reference establishes executable examples of candidate filtering, budgeted acquisition, missing-source handling, conditional inference, audit contradiction, minimal failure witnesses, bounded repair, and regression checking.

The native plan adds work that this reference does not implement: strict production contracts, full experiment identity, persistence and restart reconciliation, native work-order ownership, an independent replay verifier, actual evaluator submissions, authenticated service routes, and the investigation UI.

The first proposed native instrument is Temporal validity. It checks whether consumed information was actually usable by the decision cutoff. Its clocks include observation, source receipt, local receipt, and transformation completion.

The toy's historical event-record semantics also require event_time <= cutoff. That restriction must not be imported as a universal native rule: currently available information may legitimately describe a future event.

Native synthetic evidence remains derived with explicit SYNTHETIC_FIXTURE provenance. Native scientific evaluation, integration, visual acceptance, and deployment retain separate completion states.

## 4. Integrity record

These SHA-256 digests identify the delivered implementation and results. They provide reproducibility references, not truth or authority guarantees.

| File | SHA-256 |
| --- | --- |
| lab.py | f74d55c00582553e53e42b66c943c5cfeb5b2925c99cdeb6f1e01549715e3ac2 |
| test_lab.py | 552e9086fa9c9f78be29ec69d33cc08305628cb40e1b2415c68584907ab30294 |
| results.json | 1f033bf7f8180b3e8dc6dbabbb1b76b31bace837a7dc2826260c8806061335ce |
| fixtures/diagnostic_cases.json | 3410b55d904110814bb49a67e4c5637c573f85d4aa82df098988f26773e649a5 |
| fixtures/consumer_cases.json | 9b68c658824b1afbcf3f4f9f96ad497a4a791fdd5f6001c253ae817095593231 |

The architecture document contains the pinned Icarus source register and the primary research references motivating the larger design. The lab README explains the precise difference between those research methods and this bounded implementation.
