# EVOLUTION bus outbox — 2026-12-03 (vintage chain)

The canonical cooperation bus is `reppiks490/icarus-owner-actions`. This workspace has no push
credential for it, so the session and events are recorded here for forwarding unchanged.

| File | Destination |
|---|---|
| `session.json` | `coordination/sessions/freebuff-20261203-vintage-chain.json` |
| `events/20261203T023000Z-claim-vintage-chain.json` | `coordination/events/2026/12/03/freebuff-20261203-vintage-chain/` |
| `events/20261203T030000Z-complete-vintage-chain.json` | same event directory |
| `events/20261203T040000Z-update-vintage-chain-hardened.json` | same event directory (head anchor + read-only hardening) |
| `events/20261203T050000Z-update-vintage-chain-write-gate.json` | same event directory (write gate + final hardening) |
| `events/20261203T060000Z-update-vintage-as-of.json` | same event directory (point-in-time export) |
| `events/20261203T070000Z-update-vintage-as-of-hardened.json` | same event directory (audit-hardened point-in-time export) |
| `events/20261203T080000Z-complete-vintage-as-of.json` | same event directory (completed as-of slice with future-bar gate) |
| `events/20261203T090000Z-update-codex-handoff-marker.json` | same event directory (full table-erasure fix and current Codex handoff evidence) |

## Scope reminders

* Live broker arming, trading-authority changes, runtime restarts, provider collection and merges
  are not requested.
* The reserved root `test.yml`, `pyproject.toml`, `LICENSE.md` and `README.md` were not modified.
* The implementation is in `icarus_engine/feeds/vintage.py`; operator-facing checks are
  `icarus-engine vintage-verify` and the explicit, research-only
  `icarus-engine vintage-as-of` export. The full continuation record is
  `docs/handoffs/ICARUS_VINTAGE_CHAIN_CODEX_HANDOFF_20261203.md`.
