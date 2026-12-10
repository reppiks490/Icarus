# Audit an MFFU readback copy pair

The offline audit compares raw lifecycle receipts, normalized observations, and broker facts for one exact Simulation connection and account. It detects partial persistence before a retry closes the gap. Its JSON output contains counts and reason codes. History completeness, strategy-ledger reconciliation, and execution authorization stay false.

Use a private directory containing two distinct, closed SQLite copies from the same quiescent capture of the raw readback and normalized bridge stores. Include committed changes from the source WAL when creating each copy, and establish that the raw account scope represents only the selected connection for the capture cohort. Source files from independently timed exports or a mix of connections can produce apparent gaps. The tool requires the capture assertion and checks the supplied digests. The person preparing the copies supplies the cross-file provenance.

Place a private JSON manifest beside the two copies. Set `schema_version` to `icarus-mffu-readback-copy-pair-v1`, `capture` to `QUIESCENT_PAIRED_COPIES`, and `single_connection_cohort` to `true` only when the capture meets that condition. Supply the exact `account_name` and `connection_id`. Set `raw` and `normalized` to objects containing a file basename in the same directory and the lowercase `sha256` of that complete SQLite copy. Keep the manifest private.

```sh
python -m icarus_engine.mffu_readback_store_audit path/to/private/pair.json
```

The CLI returns 0 for `MATCHED`, 1 for `DISCREPANCIES` or `EMPTY_SCOPE`, and 2 for `INDETERMINATE`. Matched means all observed IDs in that scope have a receipt, matching normalized observation digest, and compatible fact type. Receipt-only, observation without fact, fact without observation, normalized rows without a receipt, and digest or type conflicts remain separate counts. The output contains no account labels, event IDs, payloads, or source paths.

The reader opens validated copies in immutable read-only mode, rejects SQLite sidecars, and checks both digests before and after reading. The normalized copy must carry the current `account_session_hash_v1` marker. A copy with missing or unsupported metadata returns `INDETERMINATE` and `NORMALIZED_SESSION_FORMAT_UNSUPPORTED`. Malformed event IDs, digests and fact types also yield `INDETERMINATE`. The audit leaves both copies untouched. It caps the manifest at 16 KiB, each store at 1 GiB, and the selected cohort at 100,000 event IDs.
