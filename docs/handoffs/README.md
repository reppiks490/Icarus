# Codex handoffs

Read `AGENTS.md` first for federation, coordination, and authority rules.

- [ICARUS vintage provenance and point-in-time replay — 2026-12-03](ICARUS_VINTAGE_CHAIN_CODEX_HANDOFF_20261203.md) — current reliability/vintage lane; machine manifest: [JSON](ICARUS_VINTAGE_CHAIN_CODEX_HANDOFF_20261203.json); portable transfer: [patch](ICARUS_VINTAGE_CHAIN_20261203.patch).
- [Market Nocturne — Codex handoff](MARKET_NOCTURNE_CODEX.md) — prior lane retained for context.

The current branch is local-only because this worktree has no configured git remote. Do not assume a GitHub push occurred. The portable patch is generated from base `500426d88649f96792a561123328200ed1776d51` and can be applied with `git am`; verify its SHA-256 from the JSON manifest before use.
