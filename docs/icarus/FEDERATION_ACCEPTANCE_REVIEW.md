# Reviewing a federation acceptance

Run **Review pinned federation acceptance** on main with a completed **live-engine-federation-gate** run ID and attempt. Select the run that produced the candidate under review. The bilateral job must have passed. The overall gate may still report that publication is pending.

Download the three files in the resulting review artifact. The source receipt and candidate must still be available in the original run. To propose publication, include all three files under `automation_intelligence/federation/` in a pull request. The review workflow reads the proposed bytes and reproduces them using the base revision. A different packet, missing source artifact, altered candidate, or validator outside the base history fails the check.

For a local replay, use a full main checkout and an authenticated GitHub CLI with read access to Actions.

```sh
python -m tools.federation_acceptance_review --prepare /tmp/icarus-review --run-id RUN_ID --attempt 1
python -m tools.federation_acceptance_review --verify /tmp/icarus-review
```

This check establishes what a specific run observed. The live gate separately evaluates the current peer packet and whether it matches the published acceptance. A later heartbeat can still require review. Scheduled delivery is measured independently by the Engine monitor.

The review artifact also provides the original bilateral receipt. Include it with the acceptance and source record. Keeping the original receipt makes verification possible after the workflow artifacts expire.

The live gate verifies a fresh packet and compares it with the reviewed packet from Engine history. Both receipts identify their exact Git blobs and source commits. A heartbeat can inherit the reviewed contract when the rest of its packet is identical. The gate records a separate outcome when the bilateral check verifies renewed durability receipts or observational collection snapshots under the same contract. It compares lane identities, source paths, schema, eligibility, and all substantive research evidence. A changed acknowledgment must identify the published acceptance. Changes to the reviewed contract or substantive research evidence require a new publication.
