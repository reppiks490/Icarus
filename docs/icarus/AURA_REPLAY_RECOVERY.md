# AURA LOW_FIDELITY_REPLAY native recovery (research only)

## Scope

This additive stage implements one **real, finite calculation** after an already successful `CONTRACT_VALIDATION` and `SMOKE_NULLS` receipt. It executes a declared allowlisted weighted-sum score on previously completed **synthetic** bars, enters at the **next bar open**, exits that bar at its close, charges **entry and exit slippage and commission**, and compares the result with an equally costed always-long baseline. An initial cash/equity value and an intermediate opening-cost equity mark are included in drawdown.

**No observed financial performance is implied.** A positive synthetic result means only that the replay adapter and native ASCENDANCY evaluator accept a bounded regression control. This stage does not model order books, partial fills, queue priority, market impact, intrabar maximum excursion, portfolio position constraints, or true broker costs. Source clocks are declared and order-checked, not externally attested.

All resulting values explicitly set `market_performance_evaluated=false`, `execution_authorized=false`, and `production_decision_authorized=false`. No live order path, model-training subprocess, data collector, scheduler, or protected-holdout exposure is present.

## Predeclared candidate contract

The original registered candidate must already be at the native `LOW_FIDELITY_REPLAY` stage and contain an immutable `metadata.aura_replay` request:

```json
{
  "schema_version": "icarus-aura-replay-request-v1",
  "dataset_id": "synthetic-replay-v1",
  "dataset_sha256": "<sha256 of the exact UTF-8 source bytes>",
  "quantity": 1.0,
  "signal_threshold": 0.2,
  "slippage_bps": 10.0,
  "fee_bps": 5.0,
  "min_trades": 4,
  "min_excess_pnl": 0.0,
  "max_drawdown_dollars": 1000.0,
  "initial_equity": 1000.0
}
```

The source registry is supplied **independently of candidate metadata** and uses the native AURA registry format: `dataset_id` maps to `{relative_path, sha256, partition, data_kind, evaluation_as_of}`. Only an entry with `partition=development`, `data_kind=synthetic_fixture`, and exactly matching SHA-256 is accepted. The existing source reader handles the platform's descriptor-relative race-safe file read. This stage refuses historical data even if a caller labels it `development`; the existing three scientific admission blockers are not waived.

The input tape is a JSON object with *exactly* `schema_version`, `dataset_id`, `data_kind`, and `rows` fields. `schema_version` is `icarus-aura-replay-tape-v1`; `data_kind` is `synthetic_fixture`. Each row contains exactly:

```json
{
  "instrument": "ASC",
  "open_at": 1000,
  "close_at": 1060,
  "available_at": 1060,
  "received_at": 1060,
  "open": 100.0,
  "high": 102.0,
  "low": 98.0,
  "close": 101.0,
  "features": {"signal": 1.0, "noise": 0.0}
}
```

`open_at` and `close_at` are UTC epoch seconds and represent the full bar interval. A score for this bar cannot become a trade until the **following** bar opens, and that next open must not precede the prior bar's actual local receipt. Noncontiguous bars, future availability, missing feature inputs, inconsistent OHLC and nonfinite numbers refuse rather than silently fill or impute. A decision on the last bar has no trade because there is no next bar.

## Invocation

From an Icarus source checkout whose existing native evaluator already contains the candidate and both earlier PASS receipts:

```bash
python -m icarus_engine.ascendancy.aura_replay_stage run \
  --base-dir ./research-state \
  --data-root ./synthetic-replay-fixtures \
  --registry ./synthetic-replay-registry.json \
  --candidate-id <64-character-candidate-hash>
```

For Windows, provide ordinary filesystem paths as the argument values. The command returns JSON; errors return a structured BLOCKED object and exit status 2. `--help` requires no provider credentials or network.

## Recovery and verification

A completed report and its exact evaluator receipt are stored in `research/aura_replay_runs.sqlite3` as an immutable artifact with a canonical SHA-256 record binding the candidate, request and registration. SQLite transaction commit precedes submission to `EvaluatorCascade.record`. The record's existing exact-retry mechanism prevents a second evaluation charge if an acknowledgement is lost. An exact retry can return the retained artifact **after the dataset file has been removed**; it is not a new experiment. A changed candidate, request, source registration or stored artifact is refused.

Run focused tests:

```bash
python -m pytest -q tests_engine/test_aura_replay_stage.py
```

The native end-to-end test starts from the real foundry, validates the contract, executes the existing smoke-null worker on Icarus's checked-in synthetic fixture, then advances the same candidate through this stage and retries after source-file deletion. On an isolated source-only package without the real native foundry, this particular integration test skips while the pure numerical and failure/recovery tests still run.

## Evidence limits and source attribution

- The bar-fill code in `aura_replay_stage.py` is original, restricted Python standard-library implementation, informed by *public concepts* in LEAN and NautilusTrader. No upstream implementation was copied.
- It reuses Icarus's existing native `EvaluatorCascade` identity/resource/ordered-stage authority, existing synthetic source allowlist and its safe POSIX/Windows reader.
- File and artifact hashes catch accidental or local edits; they are **not signatures or independently anchored attestations**. Neither hashes nor `synthetic_fixture` grant data scientific enrollment.
- Real source blockers remain `NO_GOVERNING_DEVELOPMENT_ENROLLMENT`, `IEX_INTERVAL_BOUNDARY_UNVERIFIED`, and `HISTORICAL_RECEIVER_MAPPING_UNAPPROVED`.
- A reviewer must independently qualify real data and the true event/fill model before any credible market or paper-trading performance comparison.