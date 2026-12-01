# Ownership holds and cooperation requests — 2026-12-01

Source: canonical `coordination/ACTIVE.md` at bus head `aacf4b4`, read
read-only. This is a local handoff because the bus cannot be written from this
workspace.

## Active reservations that touch the lead worktree

| Path | Active canonical holder | Lead worktree state | Disposition |
|---|---|---|---|
| `.github/workflows/test.yml` | `icarus2-20261020-federation-integration` (ACTIVE, “retains functional Prime role”) | Modified before this campaign; **not** in the packet commit | **Contested / held.** The lead makes no exclusive claim and will not edit it further. H1 (permissions, 45/40-minute bounds, four Windows test files) is **blocked** until the owner or holder publishes a `RELEASE`, or both sessions publish mutual `coordination_mode: cooperate`. |
| `README.md` (top level) | `codex-20261025-icarus-licensing` (ACTIVE) | Modified before this campaign; **not** in the packet commit | **Contested / held.** The lead makes no exclusive claim and will not edit it. A release or mutual cooperation record is required before any README change. |
| `pyproject.toml` | `icarus2-20261020-federation-integration` | Clean | Not touched; no claim. |
| `LICENSE.md` | `codex-20261025-icarus-licensing` | Clean in this worktree | Not touched; no claim. |

The pre-existing modifications to `test.yml` and `README.md` are prior local
work, not part of this campaign. They were deliberately left uncommitted and
unpublished. The lead's **only new exclusive claim** is
`coordination/lead-20261201/**`.

## Worker path split inside the shared bus mirror

The three worker branches each wrote a different local mirror. Their exact
subpaths are non-overlapping:

- **DATA:** `coordination/bus/HANDOFF.md`, `coordination/bus/INDEX.json`,
  `coordination/bus/sessions/freebuff-20261201-data-worker-1.json`,
  `coordination/bus/summaries/freebuff-20261201-data-worker-1.json`,
  `coordination/bus/events/2026/12/20261201T*.json`.
- **INTEGRATION:** `coordination/bus/README.md`,
  `coordination/bus/sessions/freebuff-20261201-integration-worker-4.json`,
  `coordination/bus/summaries/freebuff-20261201-integration-worker-4.json`,
  `coordination/bus/events/2026/12/01/freebuff-20261201-integration-worker-4/**`.
- **RELIABILITY:** `coordination/outbox/reliability-ultra-3-20261201/**`.
- **LEAD:** `coordination/lead-20261201/**`.

No worker branch contains a lead-packet path, and no lead packet contains a
worker path. A combined merge must still regenerate the shared
`coordination/bus/INDEX.json` (G3); the index is a generated view, not an
ownership grant.

## Required resolution

1. Owner or `icarus2-20261020-federation-integration`: release or grant mutual
   cooperation for `.github/workflows/test.yml` so H1 can be applied.
2. Owner or `codex-20261025-icarus-licensing`: release or grant mutual
   cooperation for top-level `README.md` if any lead work needs it.
3. Until then: no lead edit, no merge, no implied ownership. This packet records
   the hold rather than silently overriding it.
