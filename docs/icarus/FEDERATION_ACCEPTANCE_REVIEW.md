# Reviewing a federation acceptance

Run **Review pinned federation acceptance** on main with a completed **live-engine-federation-gate** run ID and attempt. Select the run that produced the candidate under review. The bilateral job must have passed. The overall gate may still report that publication is pending.

Download the two files in the resulting review artifact. The source receipt and candidate must still be available in the original run. To propose publication, include both files under `automation_intelligence/federation/` in a pull request. The review workflow reads the proposed bytes and reproduces them using the base revision. A different packet, missing source artifact, altered candidate, or validator outside the base history fails the check.

For a local replay, use a full main checkout and an authenticated GitHub CLI with read access to Actions.

```sh
python -m tools.federation_acceptance_review --prepare /tmp/icarus-review --run-id RUN_ID --attempt 1
python -m tools.federation_acceptance_review --verify /tmp/icarus-review
```

This check establishes what a specific run observed. The live gate separately evaluates the current peer packet and whether it matches the published acceptance. A later heartbeat can still require review. Scheduled delivery is measured independently by the Engine monitor.
