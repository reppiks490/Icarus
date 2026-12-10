# Compare local Verify coverage

Run the same Verify chunk in two checkouts and keep each chunk receipt. For example, run
`python -m icarus_engine.verify --chunk engine --receipt-dir .verify` in each checkout.
Use the comparison from either checkout that contains this module.

```text
python -m icarus_engine.verify_compare baseline/receipt-engine.json candidate/receipt-engine.json
```

The comparison uses the native Verify receipt digest, source revision, operating system and
Python version. Results include the routed files, those with executed tests, missing files,
and files whose cases all skipped. Different chunks, platforms, Python versions, or dirty
working trees display both receipts without a coverage delta. Different clean revisions in
the same cohort can be compared. A failed or timed-out command may omit JUnit evidence.
When either receipt lacks JUnit, the comparison reports routing changes and leaves execution
coverage changes unknown.

Full file coverage means every routed file had at least one passed or failed test and no extra
file appeared in the execution evidence. Check the separate Verify status for the test result.
The command exits successfully when it renders a valid comparison, including when it reports
gaps. It reads local receipts and does not execute tests or publish command output.
