# Atlas case handoff

Make a portable Ledger checkpoint draft from one case in the qualified packaged Atlas release. Run both commands from an Icarus checkout.

```text
python -m icarus_engine.atlas_handoff export provider_latency:2 --output atlas-case.md
python -m icarus_engine.atlas_handoff reopen atlas-case.md
```

The first command creates a UTF-8 Markdown file containing the case and paired outcomes, exact Blackbox and Horizon receipt identities, the structural family signature, and the archived RIOS parent verdict when available. Each source points to the pinned GitHub revision and identifies its normalized SHA-256. Repeating the command with another output path produces the same bytes. Without `--output`, the command writes to stdout.

Reopening compares the draft with the qualified local receipts and accepts LF or CRLF line endings. It reports a missing case, changed parent, changed family, or missing archived audit separately and exits nonzero if the draft has been edited. Existing output files are preserved. The draft contains synthetic research evidence, reproduction steps, and a proposed reviewer action. The reviewer can add their job and chat provenance around the reviewed draft when saving a Ledger checkpoint.

This is the offline CLI slice of B08/I19 and I20. It exercises existing package admission and keeps the historic RIOS outcome scoped to the parent experiment. Atlas browser export and navigation capture remain separate integration work.
