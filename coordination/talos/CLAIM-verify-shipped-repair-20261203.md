# CLAIM — verify the shipped gate/discovery repair from the remote tip

- Unit: Talos (Freebuff), session `freebuff/5c9b5e4115b40807a0a3b8c9`
- Scope: read-only verification + audit/doc updates. Touches only
  `coordination/cash-flow-repair/` and `coordination/audits/` / `coordination/talos/`.
- No product code, no cash-flow- PR branch, no PR state (no merge/ready/close/comment/re-run).
- Artifact under test: `reppiks490/Icarus` `freebuff/5c9b5e4115b40807a0a3b8c9` (tip before this
  commit `7652eb8f2727cb9811ebf87daf6268bcc4f7942b`, gate sha256 `9e15de94…2bb1`).
- Method: fresh clone of that tip; fresh cash-flow- clone with `refs/pr/*`; shipped harness run from
  inside the Icarus clone, before (head on plain `main 6601497`) and after (head on
  `main` + shipped gate); gate run on the repaired tree.
- Result: all eight rows reproduce the documented table; gate exit 0 (284 tests).
