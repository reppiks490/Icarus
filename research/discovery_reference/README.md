# Executable Discovery Reference Lab

This is a deterministic, standard-library Python experiment on a deliberately small synthetic domain. It makes a discovery loop executable: preserve competing explanations, choose a costed experiment, construct an allowed measurement adapter when needed, acquire an actual fixture observation, narrow the candidate set, and perform an independent audit check. A separate loop repairs a consumer using concrete counterexamples and fixed regression tables.

**Scope:** 8 diagnostic models, 15 diagnostic scenarios, 8 bounded consumer policies, and 40 explicitly enumerated consumer inputs. This directory does not edit or integrate with Icarus. It has no network calls, packages to install, model API calls, subprocess execution, or production writes.

Every result is labeled `origin_label: SYNTHETIC_FIXTURE` and `evidence_kind: derived`. The code does not introduce a new native evidence kind or grant any native authority. Its outcome labels are `passed_evaluated_cases` and `unresolved`.

## Run it

Python 3.10 or newer is required. From this directory:

```bash
python lab.py
python -m unittest -v test_lab
```

From another working directory:

```bash
python /workspace/scratch/c054298cdb95/discovery_deepening/reference_lab/lab.py
python -m unittest discover -s /workspace/scratch/c054298cdb95/discovery_deepening/reference_lab -p 'test_lab.py' -v
```

`lab.py` writes `results.json` beside the script. `--output PATH` selects another output path. The report is deterministic: it contains no timestamps, random sampling, or floating-point scoring. Verification checks the fixture hashes before running the experiment.

## 1. The finite diagnostic problem

A model has three binary flags:

| Flag | Declared interpretation in this toy domain |
| --- | --- |
| `L` | An historical event record was used before its availability time. |
| `A` | Multiple evidence records share an ancestry root. |
| `C` | A caller uses the shadow consumer instead of the requested consumer. |

All eight combinations are allowed, including the all-zero case and mixtures. A model identifier such as `L1A0C1` denotes both late availability and the wrong consumer.

The passive observation is the Boolean discrepancy `L OR A OR C`. Therefore a discrepancy of one leaves seven models alive. No preference among those seven is inferred from the passive observation alone.

### Historical event semantics are intentionally narrow

The clock adapter and consumer use **historical event-record semantics**: a record's event time must satisfy `event_time <= cutoff`, and the repaired consumer also requires `available_time <= cutoff`. This is not a rule for general forecasts. Presently known evidence can legitimately describe a future event. A native temporal-validity integration would have to distinguish knowledge, receipt, availability, and transformation clocks, and apply the relevant contract for future-dated information. This experiment does not implement that broader contract; its frozen tables remain within the narrower event-record domain.

### Available probes

| Probe | Model prediction | Observation source | Read cost | One-time build cost |
| --- | --- | --- | ---: | ---: |
| Passive | `int(L or A or C)` | Fixed fixture reading | 0 | 0 |
| Consumer route | `C` | Actual/requested consumer strings | 1 | 0 |
| Rerouted replay | `L + A` | Fixed controlled-experiment reading | 2 | 0 |
| Clock | `L` | Event, availability, and cutoff integer timestamps | 1 | 2 |
| Ancestry | `A` | Root identifiers | 1 | 3 |
| Independent audit | `0` for every declared model | Separate fixed audit reading | 1 | 0 |

The rerouted replay is a **declared synthetic experimental signature**, not a universal property of consumer discrepancies. Its oracle is a fixed table lookup representing the result of routing a controlled experiment through the intended consumer. This reference does not launch a real replay job or derive that signature from Icarus code.

The clock adapter actually computes `int(event_time <= cutoff < available_time)` from a supplied source payload. The ancestry adapter computes whether root identifiers repeat. The route adapter compares supplied consumer identifiers. None obtains its result from `Model.predict`.

## 2. Exact probe selection

For the current version space `V`, a probe partitions candidate models by their predicted answer. With a uniform distribution over the surviving finite models:

```text
gain = 1 - sum((partition_size / len(V)) ** 2)
score = gain - acquisition_cost / 16
```

This Gini disagreement equals the expected fraction of the current finite candidates eliminated by an answer under that uniform assumption. It is not a probability that a real-world mechanism is true. All calculations use `fractions.Fraction`.

`acquisition_cost` includes the probe's read cost plus any instrument construction not yet paid for. The policy greedily selects the highest positive score among feasible, affordable, informative, unattempted probes. Ties are broken by greater gain, lower acquisition cost, then lexicographic probe identifier. This is not a proof of a globally optimal experiment sequence.

For the seven models consistent with an incident, the replay partitions them into groups of sizes 1, 4, and 2. Its gain is `4/7`; with cost 2 its score is `25/56`. The route check has gain `24/49` and costs 1. The declared score therefore selects replay first.

One audit unit is reserved before diagnostic search. The audit has no disagreement among in-family models, so a pure information-gain search would never request it. Reserving it makes the separate check unavoidable even after only one candidate remains. A failed or unavailable audit cannot become an audit-passed singleton.

## 3. Instrument construction does not create data

Only `clock_v1` and `ancestry_v1` can be constructed. Each construction instantiates a real measurement adapter with an explicit source contract and a hashed manifest. It does not generate arbitrary Python or invent a new physical sensor.

An installed adapter and an available source are different things:

- If the adapter is absent and the required source exists, construction is logged and charged before measurement.
- If the source is absent, the probe stays unavailable. Construction cannot supply it.
- If a present source is incomplete, construction can succeed while measurement fails. The failed acquisition still costs a read unit. No zero, model prediction, or inferred substitute is inserted into the observation history.
- The probe is not repeatedly retried after that failed acquisition. Other feasible experiments can still be selected.

Four explicit controls show the distinctions:

| Control | Outcome |
| --- | --- |
| `I01`: clock source absent, ancestry source present | Constructs `ancestry_v1`; narrows to `L0A1C0`; audit passes. |
| `I02`: both sources absent | Leaves `L1A0C0` and `L0A1C0`; status stays `unresolved`. |
| `I03`: clock source lacks availability time | Constructs the clock adapter; measurement fails; preserves the same two candidates. |
| `I04`: audit reading absent | Leaves a single in-family candidate but records `audit_unavailable`; status stays `unresolved`. |

## 4. Separate fixtures, inference, and assessment

`fixtures/diagnostic_cases.json` contains four development scenarios, seven held-out scenarios, and the four instrument controls. The held-out scenarios contain all four mixed-cause combinations, two omitted mechanisms detectable through the audit, and an omitted mechanism observationally identical to the ancestry model.

`CaseFixture.from_row` passes only an opaque case identifier, source payloads, and experimental readings into the runtime. It excludes expected models, split labels, and assessment metadata. The assessment labels are used only after a run when computing benchmark summaries.

Model predictions, source adapters, and audit readings have separate code/data paths. Tests temporarily replace `Model.predict` with a failing stub and confirm that the oracle and adapters can still acquire observations. The audit readings are not generated from the model selected by the search.

**These are author-visible downloadable fixtures, not secure hidden tests or externally controlled blind experiments.** “Held out” means excluded from the consumer synthesis constraints and separated in the execution protocol. No claim is made that the author never saw the fixtures, that the three-bit model family was discovered from them, or that parameter choices were independently preregistered. The SHA-256 manifest detects accidental changes; it is not external attestation.

### The deliberately undetectable unknown

`H05` first leaves the consumer model as the only candidate under adaptive search. Its separate audit returns a contradiction, emptying the version space. `H06` does the same after displaying the late-availability signature.

`H07` is an omitted mechanism with exactly the same answers as `L0A1C0` for every allowed observation, including the audit. It remains an audit-passed **conditional singleton**. This is an intentionally exposed detection failure: observational equality cannot be resolved by this protocol. The result says `model_family_complete_assumed: false` and never claims a real cause has been established.

The two detectable omitted mechanisms have planted nonzero audit readings. The reference verifies what the control loop does when an independently supplied audit contradicts the family. It does not construct a general detector for arbitrary unknown mechanisms.

## 5. Budget comparison

The policies use the same probe catalog, source access, construction rules, stopping rule, and audit reservation. The baseline orders are fixed in advance:

- `fixed_metadata`: clock, ancestry, consumer, replay.
- `fixed_cheap`: consumer, replay, clock, ancestry.

Both baselines skip probes that are unavailable, uninformative, already attempted, or unaffordable. All comparisons use equal **per-case budget caps**, not equal realized spending. Unused budget is not charged. The costs are stipulated integer units, not measured dollars, latency, API tokens, or compute time.

The following observed totals cover the same 11 benchmark cases: eight in-family cases and three outside-family controls. Each row includes all 11 audit acquisitions.

| Per-case cap | Policy | In-family audit-passed singleton coverage | Total acquisition cost | Diagnostic probe calls |
| ---: | --- | ---: | ---: | ---: |
| 3 | Adaptive | 2/8 | 31 | 10 |
| 3 | Fixed metadata | 1/8 | 21 | 10 |
| 3 | Fixed cheap | 1/8 | 21 | 10 |
| 5 | Adaptive | 4/8 | 39 | 18 |
| 5 | Fixed metadata | 2/8 | 51 | 20 |
| 5 | Fixed cheap | 4/8 | 41 | 20 |
| 9 | Adaptive | 8/8 | 57 | 24 |
| 9 | Fixed metadata | 8/8 | 89 | 28 |
| 9 | Fixed cheap | 8/8 | 59 | 26 |

At cap 9, all policies detect 2 of the 3 outside-family fixtures. All miss the deliberately aliased third fixture. The adaptive cost advantage over the stronger cheap baseline is only **2 units across all 11 cases**. The larger difference against metadata order depends on that order's expensive instrumentation. This tiny benchmark provides no evidence of general superiority.

`results.json` also includes caps 1 and 7, every full-budget trace, exact rational means, and all instrument controls. At tighter caps, the adaptive policy can spend more in exchange for greater coverage; equal caps should not be described as equal actual cost.

## 6. Counterexample-guided consumer repair

The second experiment executes an integer-valued consumer over explicit event records. Its bounded repair language contains exactly eight policies, controlled by three switches:

1. Require availability by the cutoff.
2. Count one eligible record per ancestry root.
3. Route to the requested consumer.

In **diagnostic model IDs**, a one denotes a discrepancy mechanism. In **consumer policy IDs**, a one denotes an enabled repair. The contexts are separate even though both use the short `L/A/C` notation.

The initial consumer disables all three switches. A checker evaluates it against fixed expected totals. When it fails, the reducer enumerates every subset of the failing scenario and returns a failing subset with the smallest number of records, breaking ties by integer subset mask. The synthesizer selects the first policy in the eight-policy enumeration satisfying every accumulated counterexample. The checker then searches again.

The expected totals in `fixtures/consumer_cases.json` are hand-authored truth tables for **every record subset**. They never call `consume` or a mirrored reference implementation. The three development scenarios cover route selection, late availability, and duplicated ancestry. The two held-out scenarios contain a mixed case and cutoff-boundary cases.

Observed repair trace:

| Round | Failure | Original records | Minimum-record witness | Expected | Buggy result |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | Wrong consumer | 2 | 1 | 5 | 0 |
| 2 | Late availability | 2 | 1 | 0 | 7 |
| 3 | Shared ancestry | 3 | 2 | 3 | 6 |

The final policy enables all three switches. It matches all 16 development subsets and all 24 held-out subsets. Removing each repair separately reintroduces development failures.

The minimum claim is exactly **minimum record count among subsets of that one frozen scenario**. It is not minimum across all possible event values, consumers, cutoffs, scenarios, or programs. Agreement on 40 listed inputs is not a proof for arbitrary inputs. The ancestry cases use identical values for records sharing a root; conflicting-value aggregation is outside the declared domain.

## 7. Verification and files

The verified suite has **37 unittest tests**, including an exhaustive sweep of all 15 diagnostic fixtures, all three policies, and budgets 1 through 9: 405 policy/fixture/budget combinations. It checks cost caps, exact rational partition scores, passive ambiguity, missing measurements, source/adapter separation, audit absence, mixed causes, the unknown alias, bounded repair, exhaustive witness minimization, regression ablations, and deterministic report generation.

| File | Purpose |
| --- | --- |
| `lab.py` | Executable diagnostic and repair loops, allowlisted adapters, and report generator. |
| `test_lab.py` | Independent fixture-based checks and finite exhaustive checks. |
| `fixtures/diagnostic_cases.json` | Source payloads, experimental readings, and separate assessment labels. |
| `fixtures/consumer_cases.json` | Explicit expected integer totals for all 40 record subsets. |
| `fixtures/manifest.json` | Frozen fixture hashes and scope of the integrity check. |
| `results.json` | Machine-readable experiment results and traces. |
| `verification.txt` | Captured final verification command output. |

## 8. What this does and does not establish

The lab demonstrates executable state transitions from ambiguity to observations, constrained instrument construction, conditional narrowing, audit rejection, irreducible ambiguity, and bounded counterexample repair. It also exposes where the finite protocol fails.

The unresolved research work is to construct useful candidate mechanisms and measurement definitions for real problems, obtain genuinely independent experiment results, model noise and misspecification, choose realistic costs, and assess transfer across domains. This reference supplies none of the physical, causal, market, production, security-isolation, or broad-generalization evidence required for those claims.

## Method references

These references motivated the larger design. This small implementation does not reproduce their empirical results or implement their full algorithms.

- [Armando Solar-Lezama, Program Synthesis by Sketching](https://www2.eecs.berkeley.edu/Pubs/TechRpts/2008/EECS-2008-176.html): counterexample-guided inductive synthesis. The reference here uses exhaustive enumeration of eight policies and a fixed finite oracle.
- [Hainy et al., Optimal Bayesian design for model discrimination via classification](https://link.springer.com/article/10.1007/s11222-022-10078-2): experimental design for distinguishing competing models. The reference here uses exact finite Gini disagreement, not that paper's Bayesian classification method.
- [SakanaAI/ShinkaEvolve](https://github.com/SakanaAI/ShinkaEvolve): executable program evolution as a possible future worker foundation. This lab makes no LLM calls and does not run ShinkaEvolve.
- [Ellis et al., DreamCoder](https://doi.org/10.1145/3453483.3454080): learning reusable program abstractions. This lab uses a fixed repair grammar and performs no abstraction learning.
