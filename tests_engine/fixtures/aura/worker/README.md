# AURA scientific worker fixture

`signal_fixture.json` contains 64 deliberately synthetic observations: eight
invented instruments in eight decision-time groups. It contains no market data.
The `signal` feature is a constructed positive predictor, while the symmetric
`noise` feature has zero rank correlation with the future labels. Each declared
label interval ends 30 seconds after its decision; decision groups are 60 seconds
apart. All observations and labels precede the declared evaluation cutoff.

`dataset_registry.json` is an example operator-owned development allowlist. The
worker requires this registry independently of candidate metadata and verifies
the exact file bytes against its SHA-256. Candidate metadata alone cannot enroll
a file, change its data kind, or select a protected partition.

The native candidate mechanism must have this exact declarative form:

```json
{
  "type": "aura_cross_sectional_signal_v1",
  "operator": "weighted_sum",
  "inputs": ["signal", "noise"],
  "weights": {"signal": 1.0, "noise": 0.0},
  "outputs": ["score"]
}
```

Its `metadata.aura_smoke_nulls` request uses schema
`icarus-aura-smoke-request-v1`, the dataset ID and SHA-256 above, a deterministic
integer seed, 19–199 permutations, minimum effect between 0.05 and 1, and an
optional integer `embargo_seconds`. The worker executes this mechanism itself;
precomputed predictions and arbitrary candidate code are not accepted.

A passing smoke result describes only this synthetic association/null screen.
It is neither market performance nor out-of-sample validation, qualification,
an independence proof, or trading authority.
