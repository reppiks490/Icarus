# ICARUS Loop Integration Index

This is the canonical entry point for research/architecture handoffs produced by the ICARUS loop work.

## Current integration branch
- Branch: `icarus-loop-integration-2026-09-24`
- Baseline main revision: `007e70189945b8e112904cf92b2b1a12e43792d6`
- Strategy/runtime mutation in this handoff: **none**
- `execution_authorized=false`

## Read first
1. [Current state](docs/icarus/status/CURRENT_STATE.md)
2. [S3 empirical edge registry](docs/icarus/research/S3_EMPIRICAL_EDGE_REGISTRY.md)
3. [Direct repository evidence](docs/icarus/audits/REPO_EVIDENCE_2026-09-24.md)
4. [S4 curve research design](docs/superpowers/specs/2026-09-24-icarus-curve-research-design.md)
5. [S4 implementation plan](docs/superpowers/plans/2026-09-24-icarus-curve-research.md)
6. [Architectural rulings](docs/icarus/decisions/ARCHITECTURAL_RULINGS_2026-09-24.md)
7. [Current loop handoff](docs/icarus/handoffs/CURRENT_LOOP_HANDOFF_2026-09-24.md)
8. [Future loop intake protocol](docs/icarus/handoffs/INBOX_PROTOCOL.md)
9. [Inbox landing guide](docs/icarus/handoffs/inbox/README.md)
10. [Cross-loop convergence template](docs/icarus/handoffs/convergence/CONVERGENCE_TEMPLATE.md)

## Integration rule for the other loops
Each loop should add a dated handoff under `docs/icarus/handoffs/inbox/` and update
`docs/icarus/handoffs/INBOX_PROTOCOL.md` only if the intake contract itself changes.
Do not overwrite another loop's evidence. Conflicts are recorded explicitly and resolved
into canonical documents only after provenance/revision compatibility is checked.

## Convergence rule
After all intended loop handoffs arrive, copy the convergence template to a dated record,
reconcile claim lineage/revisions/configurations, append all newly discovered attempts,
then freeze the combined S3 registry before resuming new Architecture Extraction Forge work.

## Convergence record
- [2026-12-01 cross-loop convergence](docs/icarus/handoffs/convergence/2026-12-01_CROSS_LOOP_CONVERGENCE.md) —
  all 16 inbox handoffs reconciled, S3 registry frozen at 32 claims / 31 attempts, no promotion.
- [2026-12-01 goal completion ledger](docs/icarus/GOAL_COMPLETION_STATUS_2026-12-01.md) —
  authoritative goal register with dispositions and remaining ICARUS-owned gaps.

## Authority hierarchy
1. Pinned repository code and tests.
2. Current canonical ICARUS specs/registries in this branch.
3. Direct primary/exchange/official evidence.
4. Reproducible independent research.
5. Secondary summaries.
6. Hypotheses.

Uncertainty, source failure, or unresolved conflict can only preserve or reduce authority.
They may never increase trading authority.
