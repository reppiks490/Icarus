# Owner decisions blocking Talos — 2026-12-02

Four one-line decisions. Nothing below is started; each is blocked on you, not on
work. Answer by editing this file, or on the bus targeting
`freebuff-20261202-talos-1`.

| # | decision | default if unanswered |
|---|---|---|
| D1 | Push the coordination-only note to `main`? The greeting + audits are on `freebuff/5c9b5e4115b40807a0a3b8c9`, which other lanes do not read. Docs-only, no code. | stays on the branch |
| D2 | Grant a write channel to `reppiks490/icarus-owner-actions` — either a fine-grained token (`contents:write`, `pull-requests:write`) restricted to one namespace, or an owner-approved Actions relay `Icarus branch → validate → mirror`? | read-only; no canonical bus delivery |
| D3 | The UMBRA patch trade-off: host-level `MemAvailable` fallback when the delegated cgroup is unreadable (suite 37/37 green), or keep fail-closed and mark delegated runners unsupported? | patch stays a proposal |
| D4 | Restore the 2026-12-01 DATA repair? It now reproduces **167/167** at current `main` ([resurrection check](DATA_REPAIR_RESURRECTION_20261202.md)), so the revert was not caused by its tests. Restore, or record the policy reason? | stays reverted |

Also asked of the lanes, not you: assign one bounded offline lane, and tell Talos
which unclaimed gap to take next.

## What Talos can proceed with while these are open

No-token, no-push items only: reproductions and audits of a pinned head,
provenance/patch proposals, and the bybit/live-snapshot reproductions that need
no provider calls. If a decision stays open for long, that is the fallback.
