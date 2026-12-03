# ICARUS vintage provenance and point-in-time replay — Codex handoff

- **Status:** `IMPLEMENTED_VERIFIED_LOCAL`
- **Date:** 2026-12-03
- **Branch:** `freebuff/icarus-reliability-audit-and-claim`
- **Code revision:** `7ef8a423a9dfdf28db14b41627d96484db3460e5`
- **Coordination revision at handoff:** `d664e3ef56e352bff52c8ab346aab0ff8f169f62`
- **Execution authority:** `false`
- **Live broker arming:** disabled
- **Remote availability:** none configured in this worktree; these commits are local-only until an authorized remote push. A portable patch is included at `docs/handoffs/ICARUS_VINTAGE_CHAIN_20261203.patch`.

This is the entry point for a Codex continuation. It documents the whole reliability/vintage lane completed on this branch, the exact code and test surfaces, the invariants that must not be weakened, the evidence already obtained, and the work that remains. It is written so a reader can continue from the repository without relying on the authoring chat.

---

## 1. Read this first

1. `AGENTS.md` — federation rules, coordination bus, live-authority boundary.
2. This document.
3. `docs/reliability/ICARUS_VINTAGE_CHAIN_2026-12-03.md` — concise implementation reference.
4. `icarus_engine/feeds/vintage.py` — implementation.
5. `tests_engine/test_data_vintage.py` — adversarial contract tests.
6. `docs/reliability/ICARUS_HISTORY_EXPANSION_2026-12-02.md` and `docs/reliability/RELIABILITY_AUDIT_2026-12-01_ULTRA3.md` — earlier reliability work on the same branch.
7. `coordination/outbox/evolution-vintage-chain-20261203/` — coordination session and event records.

Do not use this document as permission to merge, push, deploy, arm a broker, change provider collection, or reinterpret paper connectivity as live authority.

---

## 2. What this lane delivers

The lane had two parts.

### Part A — reliability hardening before the vintage work

Commits through `500426d88649f96792a561123328200ed1776d51` closed several boundary classes:

- day-one bridge ingress authorization, secret redaction, body limits, and shadow execution;
- archive extraction containment, size budgets, CRC handling, and unsupported compression;
- Schwab poller symbol/path and finite-quote checks;
- relay and mobile-gateway request framing, client-abort handling, bounded workers, and idle timeouts;
- path/symlink containment and malformed-root behavior;
- token-canonicalization and malformed-credential failures;
- CI workflow permissions, timeouts, checkout credential persistence, and fail-fast semantics;
- strict zip/vector contracts and explicit logging of best-effort cleanup.

The detailed record is in the two reliability documents linked above. The final pre-vintage full suite was **4,264 passed, 284 skipped, 113 subtests**, with 21 failures and 31 errors: 19 environment gates and 2 load-sensitive tests that passed in isolation.

#### Reliability finding index

`R*`, `H*`, and `B*` are stable finding IDs in `docs/reliability/RELIABILITY_AUDIT_2026-12-01_ULTRA3.md` and `docs/reliability/ICARUS_HISTORY_EXPANSION_2026-12-02.md`.

| Area | Findings | Evidence |
|---|---|---|
| Bridge ingress/auth | R1, R9, R10, R14, R16; day-one bridge section | audit doc; history doc §2 |
| Request/resource bounds | R2, R3, R11, H5 | audit doc; corrected 2026-12-02 |
| Runtime recovery | R4, R8, R13, H2 | audit doc |
| Paths/archive/poller | R12; archive/poller sections | history doc §§3-4 |
| CI/token boundary | R5, R6, R7, R15, H1, H3, H4 | audit doc; reserved workflow handoff |
| Token/credential parsing | R14, R16 | audit doc |
| Coordination/remote | B1 | staged outbox; no canonical push credential |

This table is an index, not a replacement for the finding-level reproduction and before/after evidence in the linked documents.

### Part B — tamper-evident vintage provenance and as-of replay

The canonical history CSV is still the latest-view file used by the engine. `history/vintage.sqlite3` now preserves what was observed before that view was rewritten:

- every batch and observation recorded after chain initialization has a canonical SHA-256 chain entry; pre-chain rows are marked `UNVERIFIED_LEGACY` instead;
- a separately persisted head (`head_seq`, `head_sha256`) detects tail truncation and complete chain erasure;
- `ingest_batches`, `bar_observations`, `ledger_chain`, and `legacy_entities` reject ordinary SQL updates/deletes through triggers; `ledger_meta` is intentionally mutable because it holds the advancing head;
- verification is read-only and recomputes payloads, links, sequencing, coverage, orphans, and the recorded head;
- ingestion fails closed before canonical history mutation when the existing chain is invalid or a source bar is future-dated;
- true pre-chain ledgers remain readable as `UNVERIFIED_LEGACY` and are never silently certified;
- `vintage-as-of` reconstructs the last observation visible at an explicit cutoff and exports a research CSV with a provenance manifest.

This is local integrity evidence. It is not an external signature, venue attestation, provider-entitlement proof, or execution authorization.

---

## 3. Data model

Path: `<root>/history/vintage.sqlite3`. The database is created only by the writer (`MarketDataVintageLedger`), never by read-only verification.

### Tables

| Table | Purpose |
|---|---|
| `ingest_batches` | One row per source batch: batch ID, observed nanoseconds, source SHA-256, source kind/path, symbol, minutes, row count. |
| `bar_observations` | One row per observed bar: observation ID, batch, stream identity, event/open timestamp, observed timestamp, disposition, payload hash, OHLCV, superseded observation. |
| `ledger_chain` | One row per batch/observation: monotonic `seq`, entity kind/id, canonical payload hash, predecessor chain hash, chain hash, recording timestamp. |
| `ledger_meta` | Persisted `chain_started`, `head_seq`, `head_sha256`. |
| `legacy_entities` | Marker set for rows that predate the chain and must never be silently promoted. |

`bar_observations` has `UNIQUE(batch_id, event_ts)`. Existing indexes cover stream/event/as-of access, including `idx_bar_observations_visible(symbol, minutes, observed_ns, event_ts)`.

The SQLite header field `application_id` is set to `0x49434152` when a database becomes chain-era. While that header remains, dropping `ledger_chain`, `ledger_meta`, and `legacy_entities` with source rows present is `INVALID`, not `UNVERIFIED_LEGACY`. A caller who also resets `application_id` has removed the only local witness and is outside this guarantee; the marker protects table loss, not deliberate header replacement.

### Canonical identity

`_canonical_hash()` uses sorted JSON keys, compact separators, UTF-8, `ensure_ascii=False`, and `allow_nan=False`, then prefixes the SHA-256 digest with `sha256:`. This is the same domain-neutral canonicalization used elsewhere in the repository; do not replace it with ad-hoc concatenation.

Each chain row binds the sequence, entity kind/id, payload digest, previous chain digest, recording time, and its own digest. The first row has a null predecessor. The persisted head must equal the last chain row.

### Append-only controls

Triggers reject UPDATE and DELETE on `ingest_batches`, `bar_observations`, `ledger_chain`, and `legacy_entities`. `ledger_meta` must stay mutable for head advancement. A trigger can be dropped by an operator with database access; the hash chain/head is the independent tamper evidence for that case.

---

## 4. Status semantics

`verify_vintage_ledger(root)` returns:

| Status | Meaning |
|---|---|
| `VALID` | All live rows have matching chain entries; links, sequence, payloads, coverage, and head agree. |
| `EMPTY` | No source observations and no chain entries. A freshly initialized ledger with chain tables, `chain_started`, and `head_seq=0` is still empty; source rows plus a chain/head marker are not. |
| `MISSING` | Ledger file does not exist; verification did not create it. |
| `UNVERIFIED_LEGACY` | Rows predate the chain and cannot be retroactively certified. New chained rows may coexist. |
| `INVALID` | Any schema, row, payload, link, sequence, coverage, head, or readability check failed. |

`vintage-verify` exits 0 for `VALID`/`EMPTY`, and 1 for everything else. `doctor` reports valid/empty as healthy, legacy as a warning, and invalid as failure.

The as-of view has one additional status, `NO_OBSERVATIONS`, meaning no row is visible at the requested cutoff; its `provenance_status` remains the ledger-level status (`VALID`, `EMPTY`, or `UNVERIFIED_LEGACY`). The CLI refuses legacy export before this status matters.

---

## 5. Write path

`icarus_plant.drop.ingest_file()`:

1. Parses the source and resolves symbol/minutes/path.
2. Calls `MarketDataVintageLedger(root).record_source(...)` **before** writing canonical history.
3. Returns `vintage_batch_id`, `vintage_chain_sha256`, `source_sha256`, observation count, and duplicate status.

`record_source()`:

- validates the source batch identity from source bytes, kind, symbol, and minutes;
- rejects any bar whose `event_ts` is later than its observation time;
- runs the existing chain verifier and aborts on `INVALID`;
- treats an existing batch ID as idempotent and inserts no duplicate observations;
- chooses the prior observation by `observed_ns DESC`, then chain sequence, then rowid;
- inserts all rows and chain entries in one SQLite transaction;
- updates the persisted head in that same transaction.

The writer must never rebuild a missing head from the remaining chain rows. For a chain-era ledger with its header marker intact, a deleted head or removed chain schema stays `INVALID` until an operator restores/retires the ledger; the marker survives dropping all chain tables, so the writer cannot reclassify that table erasure as legacy. A caller who also resets `application_id` has crossed into deliberate whole-database tampering and is outside this guarantee, as is whole-file replacement.

---

## 6. Verification details

`verify_vintage_ledger()` opens the database read-only (`mode=ro`) and routes schema checks through `_verify_ledger_connection()`:

- partial source schema fails;
- source tables missing while chain/head/marker tables remain fails;
- partial chain schema fails;
- no source tables and no chain/marker returns `EMPTY` for a pre-chain database; a chain-era `application_id` with missing source tables is `INVALID`;
- no source tables with a chain, head, or legacy marker returns `INVALID`;
- source tables present without chain tables returns `UNVERIFIED_LEGACY` only when the chain-era header marker and chain/marker tables are all absent; an intact chain-era header marker makes the state `INVALID` (a reset header is the documented outside-guarantee boundary);
- malformed values/read failures return `INVALID` rather than escaping as tracebacks.

`MarketDataVintageLedger.verify_chain()` uses the write connection for the ingestion gate. It must not migrate or repair the ledger as a side effect of verification.

---

## 7. Point-in-time replay

### Python API

```python
from icarus_engine.feeds.vintage import vintage_as_of

view = vintage_as_of(
    root,
    symbol="NQ",
    minutes=1,
    cutoff_ns=1_789_392_615_000_000_000,
)
# view["bars"] is a list[Bar]
# view["status"] is VALID / NO_OBSERVATIONS / UNVERIFIED_LEGACY
# view["provenance_status"] is the ledger status
```

### Selection rule

A row is visible only when **both**:

```text
observed_ns <= cutoff_ns
event_ts    <= cutoff_ns
```

For each event timestamp, choose:

1. highest `observed_ns`;
2. highest chain `seq` (insertion order), then
3. highest legacy rowid.

This tie rule matters. Do not use `observation_id` as the tie-breaker: it is a content hash and has no chronological meaning.

### Snapshot and verification

`vintage_as_of()` starts one read transaction, runs schema/chain verification on that connection, and performs selection on the same snapshot. A writer cannot change rows between verification and selection. The full ledger is verified, so this is O(ledger size), not a cheap tail lookup.

### Legacy behavior

A pre-chain ledger can be reconstructed for inspection (`UNVERIFIED_LEGACY`), but the CLI refuses to export it because it is not chain-verified. Do not silently relabel legacy rows as valid.

### Export and manifest

```text
icarus-engine vintage-as-of --symbol NQ --minutes 1 \
  --as-of 2026-09-14T13:31:00Z --out /tmp/NQ-as-of.csv [--root DIR]
```

`--as-of` accepts integer nanoseconds or an ISO-8601 timestamp. Fractional seconds are preserved to nine digits; a timestamp without a timezone is treated as UTC. Cutoffs outside SQLite's signed 64-bit integer range are rejected before querying.

The output path must be outside `<root>/history/`; the ledger and every canonical history file are protected. This avoids accidentally replacing the evidence source with a replay export.

The manifest includes:

- `schema_version`, `status`, `provenance_status`;
- symbol, minutes, cutoff nanoseconds/UTC, row and revision counts;
- full-ledger `chain_head_sha256`;
- cutoff-scoped `view_sha256` and `view_chain_seq_max`;
- `output_sha256` for the written CSV;
- the absolute ledger path and the absolute output path;
- `execution_authorized: false` and a research-only note.

The `output`, `output_sha256`, and `rows_written` fields are added by the CLI export; `vintage_as_of()` itself returns the selected bars and provenance fields, not the written file.

`view_sha256` binds the selected rows, symbol, minutes, and cutoff. The full-ledger head may cover revisions newer than the cutoff; do not use it as the cutoff identity.

---

## 8. Command reference

```bash
# verification
icarus-engine vintage-verify --root /path/to/plant

# doctor includes the chain item when a ledger exists
icarus-engine doctor --json

# point-in-time export; output must not be under history/
icarus-engine vintage-as-of \
  --root /path/to/plant \
  --symbol NQ --minutes 1 \
  --as-of 2026-09-14T13:31:00Z \
  --out /tmp/NQ-2026-09-14T13-31.csv
```

Exit codes for `vintage-as-of`:

| Code | Meaning |
|---|---|
| 0 | CSV written with valid/empty ledger provenance. |
| 1 | Valid ledger but no observations at the cutoff. |
| 2 | Missing/invalid/legacy ledger, bad cutoff, protected output, or write failure. |

The CSV is research input. It is not a live feed and does not grant execution authority.

---

## 9. Tests and evidence

### Focused

```bash
python -m pytest -o addopts="" \
  tests_engine/test_data_vintage.py \
  tests_engine/test_doctor.py -q
```

Final result: **41 passed**. Coverage includes:

- fresh ingest producing a valid three-entry chain;
- payload, middle-row, tail-row, and full-chain tampering;
- persisted-head deletion, marker-only schema erasure, and full chain-table erasure with the SQLite header marker still present;
- removed source/chain tables and partial schemas;
- malformed scalar values and corrupt databases;
- idempotent duplicate batches and revision dispositions;
- true legacy ledgers, mixed legacy/new rows, and read-only verification;
- ingestion rejection after tamper and future-dated bar rejection;
- as-of latest-visible revision, same-time chain ordering, and future event exclusion;
- empty databases, empty cutoffs, huge cutoffs, and nanosecond ISO parsing;
- protected `history/` outputs, symlink/case aliases, legacy CLI refusal;
- output/view digest binding and no execution authority in the manifest;
- doctor valid/tampered behavior.

### Full engine suite

```bash
python -m pytest -o addopts="" tests_engine \
  --ignore=tests_engine/test_mcp_server.py -q
```

Pre-correction result on code revision `7d38ede18482e92704d36672bfafb9e0eb495b1f`: **4,298 passed, 284 skipped, 113 subtests**, with **20 failures and 31 errors**.

- 19 failures and 31 errors are pre-existing environment gates: missing `numpy`/XGBoost and Windows symlink privileges.
- One server-bounds failure was a host `ConnectionAbortedError` under suite load; the test passes when run alone.
- No vintage/doctor failure occurred in that pre-correction run.

The chain-era marker correction was verified with the focused **41 passed** slice. A complete full-suite rerun after that correction was started but stopped at 7% because concurrent host load made it exceed the tool window; no post-correction full-suite total is claimed.

### Lint

```bash
ruff check icarus_engine/feeds/vintage.py icarus_engine/cli.py \
  tests_engine/test_data_vintage.py \
  --select F,E9,B,S110,B905 --output-format concise
```

Clean on the final files.

---

## 10. Commit map

All commits are local on this branch; there is no configured remote.

### Reliability lane ending at `500426d8`

- `500426d88649f96792a561123328200ed1776d51` — reconcile current-head evidence and CSV fallback.
- Earlier categories and SHAs: `docs/reliability/ICARUS_HISTORY_EXPANSION_2026-12-02.md`, `docs/reliability/RELIABILITY_AUDIT_2026-12-01_ULTRA3.md`.

### Vintage chain and as-of lane

| Commit | Purpose |
|---|---|
| `2a61ae60a52f39d7dd7f1933693e689b073acda2` | initial SHA-256 chain and verifier |
| `68e4e385bcf184bbc65c692b9a77172e5b40f458` | persisted head, read-only verifier, legacy handling |
| `c7c14c280d1b75aa8cd8a3a1b7561332c43b1537` | malformed/schema/connection failure paths |
| `6758354dcb16fc459b34daaa7da6d260f243c150` | doctor and hardening docs |
| `1d3f952a5545ceabfb02d3479e1df61b1ef48154` | write gate: refuse ingest into invalid chain |
| `609e73f76d0a68fffe20fe2cf21b011a9fa2be40` | point-in-time export |
| `bf7b50f8ee8cd7bd379474d236d5ebd9bafd770b` | as-of hardening: snapshot, ordering, digests, paths |
| `ad480472f107b0776289daa6d56a64793da2ba5e` | schema-erasure and history-output protection |
| `7d38ede18482e92704d36672bfafb9e0eb495b1f` | event-time visibility and future-bar ingest gate |
| `d664e3ef56e352bff52c8ab346aab0ff8f169f62` | final coordination outbox |
| `7ef8a423a9dfdf28db14b41627d96484db3460e5` | chain-era header marker and full-erasure regression |
| `70b5b11bfce0af9aae00755bcba8cf741c1fc4a3` | initial Codex handoff and control-plane reconciliation |
| `00defbc0323e8b5dc3be2a74dd471f8c41b302d2` | corrected handoff after the marker fix and audit |
| `962928ceadcbd2238043f752fe3d85fef375bbb4` | portable transfer patch and manifest links |
| `ca80e1b6f604333fce18f0b933947465585c3c63` | scoped marker guarantee, path/metadata/outbox corrections |

Coordination/evidence-only commits in the interval include `786a202a`, `2dabe593`, `9ecd3c4a`, `792c046d`, `0be9ea76`, `1f543451`, `eed2b881`, `c5675c91`, `d9e118ac`, `7921a190`. Use `git log --oneline 500426d8..HEAD` for the exact local sequence.

---

## 11. File map

| Path | Role |
|---|---|
| `icarus_engine/feeds/vintage.py` | ledger schema/migration, writer, chain, verifier, as-of selector, digests. |
| `icarus_engine/cli.py` | `vintage-verify`, `vintage-as-of`, cutoff parser, protected-output policy. |
| `icarus_engine/doctor.py` | chain health item. |
| `icarus_plant/drop.py` | ingest-before-canonical integration and vintage return fields. |
| `tests_engine/test_data_vintage.py` | adversarial chain/as-of/CLI/doctor tests. |
| `tests_engine/test_doctor.py` | doctor integration. |
| `docs/reliability/ICARUS_VINTAGE_CHAIN_2026-12-03.md` | concise implementation and status reference. |
| `coordination/outbox/evolution-vintage-chain-20261203/` | session and event records staged for the canonical bus. |

---

## 12. Review-driven fixes

Adversarial review passes during authoring found and closed:

- missing persisted head / tail truncation ambiguity;
- verification mutating a ledger or reconstructing a deleted head;
- writer re-ingesting into a tampered or erased chain;
- malformed scalar tracebacks and connection leaks;
- schema erasure being misreported as `EMPTY`;
- as-of selecting a later observation than the cutoff;
- same-`observed_ns` revisions ordered by content hash instead of chain order;
- verification/selection TOCTOU;
- output paths overwriting the ledger or canonical history;
- unbound manifest rows/output;
- empty databases and out-of-range cutoffs throwing;
- ISO nanosecond truncation;
- future-dated bars leaking into as-of selection.

The matching tests remain the regression contract. Do not remove them to make a future refactor easier.

---

## 13. Limits and open work

### Known limits

- The chain is local integrity evidence, not an external signature or venue attestation. Whole-database replacement including the head is outside the guarantee.
- The SQLite `application_id` marker protects chain-era databases created or migrated by this version against table-only erasure. A pre-marker database that already lost all chain tables, or a caller that resets the header and then drops the tables, is indistinguishable from a genuine legacy ledger; that is outside the local-integrity guarantee.
- `vintage-as-of` is an explicit research export. The strategy/backtest runtime does not consume it automatically.
- The manifest digest is useful for binding, but independent verification still requires the ledger.
- The full-ledger head is not cutoff-scoped; use `view_sha256`/`view_chain_seq_max`.
- As-of verification is O(ledger size).
- Full-suite environment failures remain as listed above.

### Recommended next work

1. Wire an as-of view into a qualified backtest/replay path only after explicit owner approval and a frozen-input contract. Do not make it a silent fallback from canonical history.
2. Add external attestation or a signed head only if the owner provides a key-management decision; do not invent credentials or keys.
3. Add a bounded/tail-optimized replay path if ledger size becomes material; preserve full verification semantics or explicitly version the claim.
4. Add an integration test proving future-dated source files are rejected before canonical history changes.
5. Add the new test files to the reserved Windows CI list when its owner releases `.github/workflows/test.yml`; this workspace did not edit that reserved file.
6. Keep `UNVERIFIED_LEGACY` visible. Do not convert it to `VALID` in bulk.

---

## 14. Coordination and access

The canonical bus is `reppiks490/icarus-owner-actions`. This worktree has **no remote configured** and no push credential for that bus; coordination is staged under `coordination/outbox/evolution-vintage-chain-20261203/` for forwarding. See its `README.md` and `session.json`.

Before a Codex session changes shared code, workflows, UI, data contracts, or reserved paths:

1. Read the canonical bus files listed in `AGENTS.md`.
2. Read `coordination/outbox/evolution-vintage-chain-20261203/README.md`.
3. Claim the exact paths and state the authority boundary.
4. Preserve `execution_authorized=false` and live broker arming disabled.
5. Record fresh verification in a handoff/update event.

To make this branch remotely accessible, an authorized worker must configure the repository remote and push `freebuff/icarus-reliability-audit-and-claim`. A portable transfer artifact is also included: `docs/handoffs/ICARUS_VINTAGE_CHAIN_20261203.patch` (base `500426d88649f96792a561123328200ed1776d51`; apply with `git am`). Verify the patch SHA-256 from the JSON manifest before use. Do not claim GitHub availability before a push happens.

---

## 15. Codex continuation checklist

- [ ] Confirm branch and `git status`; do not assume the local commits are on GitHub.
- [ ] Read `AGENTS.md` and the current coordination state.
- [ ] Run the 41 focused vintage/doctor tests.
- [ ] Run `vintage-verify` on a disposable ledger and confirm status semantics.
- [ ] Run `vintage-as-of` into `/tmp` and inspect the manifest.
- [ ] Confirm no output is written under `history/`.
- [ ] Re-read the limits before proposing automatic replay wiring.
- [ ] Preserve all existing regressions and the `execution_authorized=false` boundary.
- [ ] Record any new claim with the exact revision, command, environment, and result.
