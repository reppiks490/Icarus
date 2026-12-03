# ICARUS Market-Data Vintage Chain — 2026-12-03

> Codex continuation entry point: `docs/handoffs/ICARUS_VINTAGE_CHAIN_CODEX_HANDOFF_20261203.md`.
> That handoff includes the exact revisions, command/test evidence, limits, and the
> no-remote access blocker. This note remains the concise implementation reference.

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
continuity, entity coverage, and the absence of orphan references. A separately
persisted `head_seq`/`head_sha256` marker makes deletion of a tail row or the entire
chain detectable: the remaining entries cannot agree with the recorded head. The SQLite
header `application_id` is set when a database enters the chain era; it survives
dropping all chain tables, so a table-only erasure with source rows still present is
`INVALID` and cannot be reclassified as a legal legacy ledger. It does not survive a
deliberate header reset or a whole-file replacement; those remove the local witness
and are outside this guarantee.

## Verification

```text
icarus-engine vintage-verify [--root DIR]
```

The command prints JSON and returns. `icarus-engine doctor` also reports the chain
when a ledger exists: `VALID`/`EMPTY` is healthy, legacy is a warning, and any
`INVALID` status fails the doctor.

| Status | Meaning | Exit |
|---|---|---|
| `VALID` | Every live row has one matching chain entry and the chain is continuous. | 0 |
| `EMPTY` | The ledger exists but has no source observations or chain entries; a freshly initialized ledger with head 0 is empty. | 0 |
| `MISSING` | No ledger exists; verification does not create one. | 1 |
| `UNVERIFIED_LEGACY` | Rows predate the chain and cannot be retroactively certified; newly chained rows may still be valid. | 1 |
| `INVALID` | A row, chain link, sequence, payload, coverage or recorded-head check failed, including tail truncation or chain erasure. | 1 |

`UNVERIFIED_LEGACY` is deliberate. When an older ledger is first opened for writing,
its existing batch and observation IDs are recorded in `legacy_entities`; they remain
readable but are never silently promoted to chain-verified evidence. New writes append
normal chain rows. The CLI verifies through a read-only SQLite connection, so it does
not create chain tables or legacy markers in an existing ledger.

Before every ingest writes provenance, `ingest_file()` runs the full chain verifier
and aborts on `INVALID`. A writer never reconstructs a deleted head or reclassifies a
removed chain as legacy; those states remain fail-closed until an operator restores or
explicitly retires the ledger. Recorded errors take precedence over `EMPTY`, so
deleting every source and chain row is `INVALID`, not healthy.

## Point-in-time replay

```text
icarus-engine vintage-as-of --symbol NQ --minutes 1 \
  --as-of 2026-09-14T13:31:00Z --out replay.csv [--root DIR]
```

`vintage_as_of()` selects, for each event timestamp, the latest observation whose
`observed_ns` is at or before the cutoff. It verifies the chain in the same read
snapshot as the reconstruction, so a writer cannot change rows between verification
and query. The CLI refuses `INVALID` and `UNVERIFIED_LEGACY` provenance and never
writes the canonical history path implicitly; the output is an explicit research CSV.

Selection is deterministic: only rows with both `observed_ns <= cutoff` and
`event_ts <= cutoff` are visible; for each event timestamp the latest visible
`observed_ns` wins, with ties by chain sequence, then the legacy rowid. New ingest
also rejects a bar whose event timestamp is later than its observation time, so a
future-dated source cannot enter the chain in the first place. The manifest
reports the cutoff, row and revision counts, full-ledger head, selected chain-sequence
maximum, `view_sha256` over the selected rows and cutoff, `output_sha256` over the
written CSV, `provenance_status`, and `execution_authorized: false`. It refuses any
output path under `history/`, plus the ledger and its case/symlink aliases, so no
canonical history file can be overwritten accidentally. The CSV can be passed to a
backtest by the operator; this
command does not alter live state or grant replay-derived authority.

## Integration

`icarus_plant.drop.ingest_file()` records provenance before mutating canonical
history, as before, and now returns `vintage_chain_sha256` for that batch's chain
entry. A failed ledger transaction still aborts ingestion.

## Evidence

Focused tests cover:

- a fresh ingest producing a valid three-entry chain,
- direct payload tampering being detected,
- deletion of a middle or tail chain entry, full row erasure, and full chain-table erasure with the header marker still present, being detected,
- revisions remaining distinguishable and duplicate source batches being idempotent,
- legacy rows reporting `UNVERIFIED_LEGACY` rather than `VALID`,
- a true legacy ledger remaining unmodified during verification,
- mixed legacy/new rows remaining `UNVERIFIED_LEGACY` with a valid new sub-chain,
- partial chain schema, removed chain tables and missing source tables failing closed,
- malformed scalar values returning `INVALID` instead of raising,
- re-ingest and writer reopen refusing a tampered, headless or removed chain,
- deletion of every source and chain row remaining `INVALID` rather than `EMPTY`,
- as-of replay selecting the last visible revision, not a later one,
- a bar whose event timestamp is later than the cutoff being excluded even when a
  pre-chain row was observed earlier,
- new ingest rejecting a bar timestamped after its observation time,
- same-`observed_ns` revisions selecting by chain order, not observation hash,
- as-of replay refusing tampering and rejecting legacy rows at the CLI,
- an empty cutoff returning `NO_OBSERVATIONS` without writing a CSV,
- an existing empty database refusing cleanly instead of raising `OperationalError`,
- a cutoff outside SQLite's integer range being rejected before querying,
- every output path under history/ (including the ledger and all canonical streams) refusing to overwrite,
- ISO cutoffs preserving all nine fractional-second digits,
- the manifest carrying a view digest and the output file digest,
- missing ledgers remaining absent during verification,
- the CLI returning zero for a valid ledger and nonzero for tampering or a corrupt database,
- the doctor surfacing valid and tampered ledger states.

Full engine suite before the chain-era marker correction (`pytest -o addopts=""
tests_engine --ignore=tests_engine/test_mcp_server.py -q`): **4,298 passed,
284 skipped, 113 subtests**, with 20 failures and 31 errors. Nineteen failures
and all errors are the existing optional-dependency/platform gates (missing
`numpy`/XGBoost, Windows symlink privileges); the additional server-bounds
failure is a host connection abort that passes when rerun alone. The corrected
vintage/doctor slice is **41 passed**. A complete post-correction full run was
stopped at 7% because concurrent host load made it exceed the tool window, so no
post-correction full-suite total is claimed.

## Limits

The chain is local integrity evidence, not an external signature or a venue
attestation. An attacker who can replace the entire SQLite file, including the
chain and its head marker, is outside this guarantee. The SQLite `application_id`
marker protects chain-era databases against table-only erasure while the header is
intact; a caller that resets the header and drops the tables, or a pre-marker database
that already lost its chain, is indistinguishable from a genuine legacy ledger. The
chain detects ordinary row edits,
middle/tail deletion and chain erasure while the head remains, but it does not prove
provider entitlement, venue publication, or execution authority; `execution_authorized`
remains false everywhere.

The as-of view is a manual research export, not automatic point-in-time consumption
by the strategy runtime. Canonical history remains latest-only for live/replay code
that reads the CSV directly; using an older vintage requires the explicit export and
reviewed wiring rather than silent fallback. The manifest's full-ledger head covers
observations that may be newer than the cutoff; `view_sha256` and
`view_chain_seq_max` are the cutoff-scoped identity. The command still verifies the
whole ledger, so it is O(ledger size), not a cheap tail lookup.
