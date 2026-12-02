# SCIENCE parallel continuation — 2026-12-02

Scope: promotion-event proof completeness, tape/replay asset identity, JSONL
candidate-ledger receipt identity, SQLite receipt integrity, and the
store-to-Brain server path. No execution, provider, workflow, UI, `main`,
deployment or merge change. Code head `e8d5cba7`.

Three disjoint lanes ran in parallel after the prior slice completed at
`d8bed1e4`. The continuation session is
`science-20261202-parallel-continuation`. Three independent auditor passes
were run; the fixes below respond to their concrete findings.

## Findings and fixes

### C1. Promotion could claim two reviewers with one proof

`build_shadow_promotion_event` accepted a status with two reviewer names but
only one `independent_verification` receipt. The event also accepted the same
receipt id across multiple gates, collapsing its evidence list. It now requires:

- the canonical `REQUIRED_CANDIDATE_GATES` set and one passing latest receipt
  per gate;
- unique receipt ids across those gates;
- a dedicated `independent_receipts` list with one passing receipt for every
  listed reviewer;
- distinct reviewer ids and distinct independent receipt ids; and
- the independent gate receipt may match one reviewer receipt, but no other
  gate's receipt.

`candidate_status` returns `independent_receipts`, and the event records
`independent_reviewers` plus `independent_gate_receipts`. A full store proof
with two reviewers now emits 12 unique evidence entries (11 gates plus the
second reviewer); a one-reviewer proof and duplicate gate ids are rejected.

### C2. Tape rejected a mismatched asset but hid malformed-result evidence

`assess_port_windows` now rejects an engine replay whose returned `asset`
differs from the requested asset and clears all engine/structure flags. If the
engine result has no asset identity at all, the original structural failure
reason is preserved alongside the asset-boundary failure instead of being
overwritten. A regression covers both the different-asset and malformed-result
cases.

### C3. JSONL receipt ids were trusted after read

`candidate_qualification._read_raw` now rebuilds every row's canonical
semantic payload and requires `receipt_id == _hash(normalized payload)`. A
rewritten id therefore fails even if an attacker also recomputes the chain
hash.

### C4. SQLite receipt payloads were trusted after read

Audit 2 demonstrated the corresponding SQLite fail-open: changing a stored
`passed` value from `0` to `1` directly in the database made a failed gate
ready without changing its `receipt_id`. `QualificationReceiptStore` now
recomputes every row's semantic hash during `candidate_status`; mismatches
produce `receipt_errors` and a readiness blocker. A direct-SQLite tamper
regression proves readiness and promotion stay blocked.

### C5. The server promotion path had no end-to-end regression

A new command-center route test records a real candidate and all gate receipts
through `/admin/qualification-receipts/record`, then asserts the final response
promotes through `_qualification_sync` with both independent reviewers, 12
unique evidence entries, no receipt errors, and both authority flags false.

## Verification

```
/tmp/venv/bin/python -m pytest \
  tests_engine/test_candidate_qualification.py \
  tests_engine/test_operator_qualification.py \
  tests_engine/test_temporal_integrity.py \
  tests_engine/test_slots_2_4.py tests_engine/test_qualification_tape.py \
  tests_engine/test_causal_events.py tests_engine/test_audit.py \
  tests_engine/test_xgb_slot1.py tests_engine/test_deep_learning_challenger.py \
  tests_engine/test_data_integrity.py tests_engine/test_research.py \
  tests_engine/test_qualification_receipts.py tests_engine/test_events.py \
  tests_engine/test_command_center_routes.py
```

Result: **304 passed, 10 skipped**. The optional PyTorch deep-challenger cases
remain skipped because `torch` is absent; the remaining skips are existing
environment-gated route cases. The focused receipt/candidate/tape/server run is
**64 passed**. The earlier brain/command-center run was **183 passed, 2
skipped**.

The three audits also reproduced the clean real-store path, the SQLite tamper,
missing-second-reviewer rejection, duplicate-id rejection, malformed-tape
reason preservation, and deterministic shadow-only promotion.

## Limits and open items

- `build_shadow_promotion_event` still takes a status mapping. It cannot prove
  those receipt ids exist in a database; the server obtains the status from
  `QualificationReceiptStore`, and the new route test covers that path. A
  store-bound proof object remains a design improvement, not a demonstrated
  server exploit.
- The tape check remains a post-replay asset-boundary validation, not a
  re-derivation of declared exchange-tape evidence.
- The 8 PyTorch deep-challenger cases remain unexecuted without `torch`.
- Remote bus publication is still unavailable because this environment has no
  GitHub write credential; the packet records are local copies.
- Still open from earlier slices: SCI-S4 cross-run multiple-testing control,
  CAN-02 nested candidate selection, and SCI-R2 declared replay authenticity.
