# ICARUS Market-Data Vintage Chain — 2026-12-03

## Why this exists

`icarus_engine/feeds/vintage.py` preserves owner-observed OHLCV batches before the
latest-view history CSV is rewritten. Its SQLite tables were already append-only by
trigger, but a trigger can be removed, a row can be edited directly, or an evidence
file can be replaced without leaving a detectable trace. That made the previous
`vintage.sqlite3` a useful record, not a tamper-evident one.

This slice adds a per-row SHA-256 chain over every ingest batch, bar observation and
the order in which they were recorded. It addresses the structural part of Finding
027 (market-data revision/vintage integrity) and the "stronger cryptographic
verification pending" note for the point-in-time ledger.

## What is chained

Each `ledger_chain` row binds:

- monotonically increasing `seq`,
- `entity_kind` (`BATCH` or `OBSERVATION`) and stable `entity_id`,
- a canonical SHA-256 of the full referenced row,
- the previous chain digest (null only for the first row),
- the recording timestamp,
- its own canonical chain digest.

The chain and source tables are protected by immutable triggers. Verification
recomputes every payload digest, every chain digest, predecessor links, sequence
continuity, entity coverage, and the absence of orphan references.

## Verification

```text
icarus-engine vintage-verify [--root DIR]
```

The command prints JSON and returns:

| Status | Meaning | Exit |
|---|---|---|
| `VALID` | Every live row has one matching chain entry and the chain is continuous. | 0 |
| `EMPTY` | The ledger exists but has no observations. | 0 |
| `MISSING` | No ledger exists; verification does not create one. | 1 |
| `UNVERIFIED_LEGACY` | Rows predate the chain and cannot be retroactively certified; newly chained rows may still be valid. | 1 |
| `INVALID` | A row, chain link, sequence, payload or coverage check failed. | 1 |

`UNVERIFIED_LEGACY` is deliberate. Opening an older ledger records its existing
batch and observation IDs in `legacy_entities`; they remain readable but are never
silently promoted to chain-verified evidence. New writes append normal chain rows.

## Integration

`icarus_plant.drop.ingest_file()` records provenance before mutating canonical
history, as before, and now returns `vintage_chain_sha256` for the last chain entry
history, as before, and now returns `vintage_chain_sha256` for that batch's chain
entry. A failed ledger transaction still aborts ingestion.

## Evidence

Focused tests cover:

- a fresh ingest producing a valid three-entry chain,
- direct payload tampering being detected,
- deletion of a chain entry being detected,
- revisions remaining distinguishable and duplicate source batches being idempotent,
- legacy rows reporting `UNVERIFIED_LEGACY` rather than `VALID`,
- missing ledgers remaining absent during verification,
- the CLI returning zero for a valid ledger and nonzero for tampering.

## Limits

The chain is local integrity evidence, not an external signature or a venue
attestation. An attacker who can replace the entire SQLite file, including the
chain, is outside this guarantee. The chain also does not prove provider
entitlement, venue publication, or execution authority; `execution_authorized`
remains false everywhere.
