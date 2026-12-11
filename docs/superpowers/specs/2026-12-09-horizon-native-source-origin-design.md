# ICARUS Horizon — Native Frozen Research Origin

Date: 2026-12-09. Proposed/implemented in isolated native integration branch `chatgpt/horizon-native-evidence-20261209` from post-#609 main.

## Intent

The owner requested that Horizon evidence verification **exist inside the actual ICARUS dashboard**, not merely as an offline proposal or standalone library. Add a visible, interactive source-origin inspector on Main and CC1–CC4 that uses **existing** owner-authenticated native Blackbox read API to inspect frozen original synthetic research releases. Every equity observation remains explicitly `UNLINKED_OBSERVATION` unless an independent decision-to-equity relationship exists. That relationship is **not** in the current receipts.

## Approaches and tradeoffs

1. Guess research linkage from similar dates, equity fluctuations or a synthetic replay: rejected because fabricated provenance would be misleading.
2. Create a second HTTP server or modify the reserved `server.py`/`dashboard.html` routes: unnecessary, collision-prone and larger attack surface; rejected.
3. **Chosen:** extend the merged native `experience-ui.js`/`.css` and the existing explicit `IcarusClient.shared` allowlist to read `GET /api/blackbox-research` only on user click. Pin the reviewed fixture receipt identities and exact known research-only fields; rely on the existing backend's immutable raw-file SHA validation and authorization; show the source lineage and explicit missing link.

This is the user's ongoing execute-now directive, so implementation defaults to option 3 without a new question round.

## Facts from inspected source

- Main `55b73b8a3fa2f4b06f952706de96a736204a6570` includes merged Horizon visual PR #609 and the `IcarusHorizon` selection source, which already carries workspace, equity epoch, config revision, selected time and an explicit unlinked event.
- The existing `/api/blackbox-research` route checks `_auth()` and `_owner()` and refuses selectors. The response comes from `blackbox.snapshot()` and `blackbox_horizon.horizon_snapshot()`, which verify pinned bytes of the source files and parent receipt ancestry, with research and execution authority false.
- Exact reviewed original fixture IDs: Blackbox parent `703e6d52a6d31404803405d9f3d1e41f220a06f95e91102ef9c59512c68ddf0b`; Horizon child `5f9f76559e3d4d082f7d7f26b4850992e701b009b1211f73c708e5dcf73b5777`. Digest of the compact deterministic JSON mapping of both IDs: `08c21b704788ea816f1f6523f7cc5bb5a12fd24bde55e6402ff9ba965ba92255`.
- Raw Python source serializes `3.0` as a float, while JSON parsed and reserialized in JavaScript becomes `3`. The browser must **not** pretend to reproduce Python's raw-file pin by rehashing parsed JSON. The backend performs byte authentication; the frontend compares a versioned original fixture ID pair and visible field guards.

## User experience

An inset **RESEARCH / PROVENANCE** card is mounted in Horizon's native Observation panel in both desktop and responsive layouts. Before verification it says “Unlinked to observation” and presents an explicit “Verify frozen source” button. On click it performs exactly one existing authenticated GET via the selected `IcarusClient.shared` transport; no automatic provider fetch, background refresh, replay or engine mutation. A qualified synthetic fixture displays the fixed source and child receipt prefixes, five structural families and paired bounds `[-1/4, +1/4]`. It always says **“Unlinked to observation”** and never gives research-to-trade authority. Unavailable/unauthorized/mismatched data shows a clear unavailable state with no retained stale receipt. Focus, mobile and reduced-motion support are built into CSS.

## Architecture and ownership

- Native UI: append a single bounded controller/module to `icarus_engine/experience-ui.js` *after* the existing `IcarusHorizon` module, preserving all existing UI exports.
- Request routing: whitelist `/api/blackbox-research` for read-only `IcarusClient.shared()` in `icarus_engine/workspace-client.js`, preserving exact main/CC selection, bearer and immutable server scopes. Do not change server routes.
- Styling: append a small `hz-origin-*` namespace to `icarus_engine/experience-ui.css`.
- Source reference/test: `icarus_engine/horizon-evidence-origin-ui.js` is an exact standalone copy of the appended production module to allow test-first Node execution and parity. Test prevents drift. This reference file is NOT a separately-served asset and must never be requested by the browser. Future agent can deduplicate after server route ownership clears.
- Verification: Node tests execute the module and actual native route client; Python wrapper routes Node through existing research verification chunk; a separate test passes the real pinned `blackbox.snapshot()` through the production client code to detect Python/JS mismatch. No market/provider source, secrets or private screenshots.

## Security and negative cases

- This is **source-origin visibility**, not a production decision evidence producer; source hash and fixture labels are not claims that an equity observation was caused by a research decision.
- The owner-authenticated **server** remains the source authority for original release bytes. Client pins an exact fixture pair only; may not authenticate backend/server transport on its own. No query selectors, writes, credentials in artifacts or original `.env` discovery.
- Any invalid JSON, unknown source fixture, stale workspace/epoch/revision/time, changed credential, unauthorized owner response, missing crypto, page navigation or out-of-order result produces an unlinked/unavailable state; no stale verified source can survive invalidation.
- No broker arming, order operations, provider collection/spend, live training, data-backfill or deployment.
- Active investigation session owns `server.py`, `dashboard.html`, `blackbox*.py`, frozen traces and tests. These paths remain unchanged; this feature is an independent native observation panel that is not a substitute for that session's graphics.

## Acceptance

A source PR from post-#609 main with only non-conflicting changes, original native UI visibly wired, bundled source readback, no false decision relationship, focused tests (including actual snapshot parity), full CI with results reported honestly, review/coordination handoff, no owner-PC deployment claim. Exact hosted CI and owner-PC readback may remain external blockers.
