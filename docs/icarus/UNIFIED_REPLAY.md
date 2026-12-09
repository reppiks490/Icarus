# Unified ecosystem replay

This replay exercises five subsystems on one deterministic synthetic candle fixture. The question is whether an adaptive policy beats a fixed momentum rival across the same opportunities when features and labels arrive late. Treat the output as an engineering experiment with a constructed population and shared lineage. The rules were frozen in the runner. A prospective holdout would need its own preregistration and source review.

| Stage | Executed contract | Evidence carried forward |
| --- | --- | --- |
| CSV Evidence Lab | Audit 79 synthetic OHLCV rows against the exact fixture bytes | SHA-256, row count, clean structural report |
| AION | Build two hashed append-only ledgers and query each strictly as of the decision clock | Event hashes, observed feature availability, ledger head hashes |
| DAEDALUS | Produce two 24-opportunity folds with a three-bar purge and a three-bar embargo | All 48 held-out indexes, including missing features |
| Causal Router | Train per fold on development-only labels available strictly before that fold begins. Run the held-out decisions without sending their labels to the router | Model selection, abstention, and fold training counts |
| Horizon | Compute exact finite-population bounds on binary candidate-minus-rival correctness | Pair counts, frozen population digest, explicit unknown outcomes |

Five held-out decisions lack one of the required bars when issued. The router abstains 32 times after seeing complete features and selects 11 times. Two labels remain pending at the replay cutoff, including one selected decision. That leaves 10 complete adaptive pairs.

Across all 48 opportunities, the latent bound is **−5/12 to +1/2**. Under the operational scoring rule, each candidate non-emission counts as a miss and each unobserved rival outcome retains its full uncertainty. The operational bound is **−5/12 to −13/48**. That negative result is specific to this constructed task and scoring rule. The two estimands answer different questions about the same population.

The timing control admits the same input bars two seconds after the close. The decision schedule, target values, label-receipt clocks, fixed rival and denominator are identical. The control removes all five feature gaps and makes four additional rival predictions scorable. Existing scored rival predictions agree exactly across the two clock profiles. One newly available forecast still lacks its outcome. This isolates where timeliness changes what can be measured and motivates a prospective comparison of abstention thresholds under declared latency and loss budgets.

## Reproduce

Place the four sibling checkouts beside Icarus or give the runner their common parent with `--siblings PATH`. Install NumPy for the native DAEDALUS split. The runner verifies the source revisions recorded under `sources` in the receipt and validates the Horizon Git blob. The runner uses temporary on-disk CSV and SQLite fixtures for both clock profiles.

```sh
python -m tools.unified_ecosystem_replay --check
python -m unittest discover -s tests_engine -p test_unified_ecosystem_replay.py -v
```

[Packaged replay receipt](../../icarus_engine/unified-replay.json)

## Timing × threshold sensitivity

The packaged replay now reruns the same 48 opportunities for each of nine configurations. It crosses the existing delay schedule, a uniform two-second schedule and a stress schedule with an extra delay every fifth bar against score thresholds of 0.00, 0.20 and 0.40. Each cell independently repeats fold-local development and shadow decisions. Label receipts, the final cutoff, and the held-out denominator stay fixed. This is retrospective sensitivity analysis of the declared synthetic cohort.

| Input timing | Feature gaps | Selections at 0.00 | At 0.20 | At 0.40 |
|---|---:|---:|---:|---:|
| Timely | 0 | 48 | 0 | 0 |
| Original delay | 5 | 43 | 11 | 0 |
| Stress delay | 10 | 38 | 0 | 0 |

### Isolate development and holdout timing

Four additional runs at a threshold of 0.20 switch development and holdout timing independently.

| Development arrivals | Holdout arrivals | Development labels | Holdout feature gaps | Selections |
|---|---|---:|---:|---:|
| Original | Original | 44 | 5 | 11 |
| Original | Timely | 44 | 0 | 12 |
| Timely | Original | 48 | 5 | 0 |
| Timely | Timely | 48 | 0 | 0 |

On the fixed synthetic cohort, timely holdout arrivals alone remove all five feature gaps and add one selection. Timely development arrivals add four development labels and suppress all selections under either holdout schedule. This isolates a training-set sensitivity that the combined timing intervention would obscure. A fresh cohort can test which added development examples change the scoring margin and whether the effect persists across regimes. Candidate and rival agree on all ten paired selections at the original threshold and schedule. The negative operational range there follows from missed opportunities.
