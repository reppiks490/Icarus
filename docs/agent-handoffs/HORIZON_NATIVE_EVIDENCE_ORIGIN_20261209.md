# ICARUS native Horizon research-origin inspector — agent handoff

**Owner request:** “Make it exist @Superpowers”. **Date:** 2026-12-09.
**Source branch:** `chatgpt/horizon-native-evidence-20261209`, based on merged Horizon visual main `55b73b8a3fa2f4b06f952706de96a736204a6570`.
**Coordination:** `reppiks490/icarus-owner-actions`, session `chatgpt-20261209-investigation-evidence-gate-2136`, with narrow UPDATE/PLAN events. The other investigation workstream `chatgpt-20261209-superpowers-investigation-2108` owns `server.py`, `dashboard.html`, `blackbox*.py`, trace and graphics files; this change does not touch them.

## What exists

A native Observation panel called **RESEARCH / PROVENANCE**, appended to the merged Horizon UI. Press **Verify frozen source** to request the existing **owner-authenticated, read-only** `GET /api/blackbox-research` endpoint through `IcarusClient.shared`. Main and CC1–CC4 use their own client workspace identity and bearer. Successful server-pinned synthetic original research returns a research receipt lineage, fixed experiment and Horizon IDs, five structural families, and paired sharp bounds of `-1/4` to `+1/4`. It **never** asserts that the selected equity observation was created by the source research; all results remain `UNLINKED_OBSERVATION`, `execution_authorized=false`, `production_decision_authorized=false`. The native dashboard shows an explicit unlinked state before verification and on missing/untrusted responses.

Python originals `blackbox.snapshot()` and `blackbox_horizon.horizon_snapshot()` validate immutable original release file SHA-256 bytes and the original parent relationship. This frontend verifies a pinned known release-pair ID and expected synthetic schema but **does not cryptographically verify server provenance or rehash original Python bytes**. JS parses `3.0` as `3`, so client raw rehashing would cause false negatives. Backend/transport remain authority. Do not promote synthetic fixture to independent historical validation, link admission or trade execution.

## Changes

- `icarus_engine/experience-ui.js`: append installed source inspector after existing `IcarusHorizon`, no change to its public API or equity logic.
- `icarus_engine/experience-ui.css`: add standalone glowing but accessible `.hz-origin-*` panel styles.
- `icarus_engine/workspace-client.js`: exact read-only `sharedPaths` admission of `/api/blackbox-research` (does not route CC via generic module panel).
- `icarus_engine/horizon-evidence-origin-ui.js`: byte-identical standalone module reference for source-parity tests; **not** a public script route. A later agent may deduplicate only after reserved route owners coordinate.
- `tests_engine/test_horizon_evidence_origin_ui.cjs`: native behavioral tests and actual transport routing in all 5 workspaces; disabled crypto, tamper, owner failure, changed session and async races.
- `tests_engine/test_research_horizon_evidence_origin.py`: existing research-chunk pytest wrapper around Node suite and exact real native Python release snapshot parity to JS.
- `docs/superpowers/specs/2026-12-09-horizon-native-source-origin-design.md`: intent, design constraints and alternative comparison.
- `docs/superpowers/plans/2026-12-09-horizon-native-source-origin.md`: test-first implementation evidence and remaining gates.

## Exact source evidence

- Merged UI base: [PR #609](https://github.com/reppiks490/Icarus/pull/609), combined main SHA `55b73b8a3fa2f4b06f952706de96a736204a6570`.
- Parent original frozen experiment `703e6d52a6d31404803405d9f3d1e41f220a06f95e91102ef9c59512c68ddf0b` and Horizon child `5f9f76559e3d4d082f7d7f26b4850992e701b009b1211f73c708e5dcf73b5777`; only display as a **synthetic research fixture**.
- Prior [evidence gate PR #614](https://github.com/reppiks490/Icarus/pull/614) is a separate offline claim-check module and remains draft. It is NOT an authenticated producer of observation-to-decision relationships; claim-producer work is tracked at [issue #617](https://github.com/reppiks490/Icarus/issues/617).

## Commands for next agents

```sh
node --check icarus_engine/experience-ui.js
node --check icarus_engine/horizon-evidence-origin-ui.js
node --test tests_engine/test_horizon_evidence_origin_ui.cjs
python -m pytest -q tests_engine/test_research_horizon_evidence_origin.py
python -m icarus_engine.verify --coverage-audit
python -m icarus_engine.source_integrity --check
```

After exact branch tests, inspect hosted Linux/Windows/full native browser CI; verify the local owner dashboard's actual assets and authentication on its own controlled PC before claiming deployment. No owner-PC access, engine restart, provider spend, broker arming or live order action was performed. No screenshots were uploaded to public GitHub. Preserve all existing world themes and responsive layout.

## Next source-authority upgrade

Actual decision-to-equity provenance requires a **separate, source-qualified producer** that records the relation within independently verified immutable research evidence and a backend owner-authenticated issuer. The current receipts do not contain that link. Only then can the separate PR #614 admission contract legitimately display `LINKED_RESEARCH_ONLY`. Never compute a trusted claim digest from the same browser-submitted claim or from temporal coincidence. Coordinate with the reserved Blackbox/server owner before adding a new route.

## Verification status

At drafting time the isolated JavaScript module tests passed and the live legacy source was not mounted locally; exact-head hosted integration test and owner-PC readback were not yet complete. Update this line with actual logs/CI IDs, not assumptions, when available. A GitHub merge is source adoption, not an automatic deployment to the running private PC.
