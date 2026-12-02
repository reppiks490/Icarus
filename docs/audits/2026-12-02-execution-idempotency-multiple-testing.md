# Execution idempotency and family significance — 2026-12-02

Scope: durable paper/shadow fill idempotency in the bridge and a reusable
family-level multiple-testing control for research evidence. Live execution
remains disabled. No provider, deployment, `main`, or merge change.

## Durable fill claims

- `icarus_bridge/journal.py` stores a SHA-256 identity of each alert signature,
  never the raw user-controlled key. A migration backfills legacy `_dedup_key`
  payloads and normalizes any earlier stored form.
- `claim_fill` uses `BEGIN IMMEDIATE` plus a unique `execution_claims` primary
  key. Two bridge processes sharing the database cannot both claim one fill.
- `ExecutionEngine` reserves the claim after paused/risk checks and before the
  `processing` alert. Exact fill replays are rejected after restart; stop
  updates remain repeatable; admin `simulated=True` remains an explicit bypass.
- `release_fill_claim` atomically marks a `processing`/`error` alert as released
  and removes the claim. Executed/partial fills cannot be released. Operators can
  inspect and release through `icarus-bridge fill-claims`,
  `icarus-bridge release-fill <key>`, `GET /admin/fill-claims`, and
  `POST /admin/fill-claims/release` with the admin token. A successful fill
  retires its claim; uncertain errors leave it held for broker reconciliation.

## Family multiple testing

`icarus_engine/multiple_testing.py` implements Holm step-down adjusted p-values
and decisions that control the family-wise error rate under arbitrary dependence.
`TrialLedger.family_multiple_testing` applies it to every durable trial in a
hypothesis family and refuses to silently drop a trial missing the declared
metric. Results are research evidence only (`execution_authorized=false`,
`production_decision_authorized=false`). The capability is exposed through
`icarus-engine trials --db ... --family ...` (and the `omnivision` package
exports) so it is an operator workflow, not only an internal helper.

## Verification

```text
py_compile changed bridge, plant, Schwab, and multiple-testing modules
pytest tests_engine/test_bridge.py tests_engine/test_bridge_security.py
pytest tests_engine/test_multiple_testing.py tests_engine/test_omnivision_trials.py
```

The bridge focus passes, including a >256-character signature, a restarted
engine with the short dedup window disabled, a legacy database replay, a
two-connection claim race, and the claim-release lifecycle. The multiple-testing
focus passes pure Holm checks, complete-family adjustment, missing-metric refusal,
empty-family behavior, the `icarus-engine trials` CLI, CLI digest round-tripping,
and the admin inspect/release route. The broader bridge/omnivision/multiple-testing
set passes **188 tests** in one run. The complete repository suite was not rerun;
the prior round's broad chunks and targeted suites remain the last recorded
complete-suite evidence.

## Limits

- A claim held after a crash or uncertain broker error requires an operator to
  confirm the broker state before release; the bridge does not guess.
- Holm is a conservative family-wise control, not a full DSR/PBO/CSCV pipeline.
- Cross-run research must still supply the complete family; the ledger cannot
  infer an unrecorded search path.