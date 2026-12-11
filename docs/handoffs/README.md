# Codex handoffs

Read `AGENTS.md` first for federation, coordination, and authority rules.

- [ChatGPT continuation handoff — 2026-12-05](CHATGPT_HANDOFF_20261205.md) — exhaustive transfer of the CI requalification, the install-path audit and the ranked next work, with a 2026-12-11 current-state overlay; read this first to resume without redoing the dependency work.
- [Whole-repository hardening — 2026-12-04](WHOLE_REPO_HARDENING_CODEX_HANDOFF_20261204.md) — current entry point for the completed hardening lane: repairs, final 22-shard local evidence, environment-gated skips, remaining static findings and the authority boundary.
- [ICARUS vintage provenance and point-in-time replay — 2026-12-03](ICARUS_VINTAGE_CHAIN_CODEX_HANDOFF_20261203.md) — current reliability/vintage lane; machine manifest: [JSON](ICARUS_VINTAGE_CHAIN_CODEX_HANDOFF_20261203.json); portable transfer: [patch](ICARUS_VINTAGE_CHAIN_20261203.patch).
- [Market Nocturne — Codex handoff](MARKET_NOCTURNE_CODEX.md) — prior lane retained for context.

Remote availability must be verified per branch; do not assume a push occurred
from the existence of a handoff. The vintage-lane portable patch is generated
from base `500426d88649f96792a561123328200ed1776d51` and can be applied with
`git am`; verify its SHA-256 from the JSON manifest before use.
