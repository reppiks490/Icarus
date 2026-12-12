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

## Reading the live review status

For non-PR runs on main, the gate uploads the immutable candidate before comparing packets. When the comparator succeeds or fails, download `live-review-status.json` from the separate `federation-live-review-status-<attempt>` artifact for that run. The artifact retains only the JSON for 14 days. Keep it out of publication pull requests.

Pull requests skip this job. Earlier failures such as a rejected baseline or missing Engine history can also prevent comparison. A missing report leaves the comparison unverified, even if the candidate is available. Check the step outcomes and the final workflow conclusion.

`reviewed_acceptance.packet_integrity_status` records verification of the reviewed packet in Engine history. Read it separately from the published acceptance status and `live_packet.integrity_status` to identify which packet failed verification.

The comparator emits a versioned `icarus-federation-live-review-status-v1` object. Its `comparison_policy` is `federation-heartbeat-compare-v1`; this is separate from the published acceptance's `validation_contract_version`. The status report does not modify the canonical acceptance.

- `reviewed_acceptance` describes the immutable published pin: its validation status, accepted validator commit, packet ID/blob/source identity, historical freshness-at-acceptance fields, and SHA-256 digests of the canonical acceptance, source record, and original receipt.
- `live_packet` describes only the exact packet validated by this workflow run. Integrity, receipt, freshness, and ancestry statuses are separate. It records packet ID/blob/source, Engine and validator commits, observation and validation times, the receipt's reported age, age recomputed from the exact packet observation at validation time, configured freshness limits, per-edge ancestry results, and the workflow run ID/attempt. Receipt age is historical receipt input; it is not reused as the comparator's validation-time age.
- `review_state` is `MATCHED_PIN` when packet ID, blob, and source commit exactly match the published pin; `EQUIVALENT_HEARTBEAT` when the existing comparator accepts a heartbeat-only identity rotation; `VERIFIED_EVIDENCE_REFRESH` when the existing verified durability or historical-collection projection allowlist accepts a refresh; `PENDING_REVIEW` for substantive changes outside that allowlist; or `INVALID` when receipt, integrity, freshness, ancestry, or comparison validation fails.

The comparator policy preserves the existing refresh allowlist. `EQUIVALENT_HEARTBEAT` and `VERIFIED_EVIDENCE_REFRESH` mean the live packet passed that named comparison policy; they do not mean the canonical acceptance has been rewritten to name the live packet. The report includes both identities so reviewers can see that distinction. `PENDING_REVIEW` and `INVALID` emit structured JSON and leave the comparator step nonzero. Do not interpret an earlier candidate artifact as a publication or as acceptance of later peer evidence.

The report classifies invocation as `NATIVE_SCHEDULE`, `CLOCK_FALLBACK`, `MANUAL_DISPATCH`, `PUSH`, or `PULL_REQUEST`. A clock fallback is classified only when the event is `workflow_dispatch`, the origin is `gate-clock`, the actor is `github-actions[bot]`, and both parent run ID and attempt are present as decimal values. An unlinked or differently attributed clock-origin dispatch is `UNKNOWN`; it does not receive fallback credit. Native `schedule` is distinct from a manual run and from the clock workflow's `workflow_dispatch` fallback. For fallback, the clock passes its run ID and attempt to the child; the child reports those values as request provenance, not proof of terminal parent success. The running comparator step cannot know its workflow's final conclusion or completion time. Scheduled-delivery terminal status and cadence completeness are assessed separately by the Engine monitor. A manual success or successful clock child is not native scheduled-delivery credit.

The step summary is produced on both comparator success and failure. It shows the immutable pin, the exact live packet, comparison state, workflow event/actor/run identity, and clock-parent linkage status. Candidate generation remains a review artifact only. `execution_authorized` and `production_decision_authorized` remain false.
