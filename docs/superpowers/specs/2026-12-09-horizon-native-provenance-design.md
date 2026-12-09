# Native Horizon frozen-source provenance — design

Date: 2026-12-09. Owner request: **Make it exist**. This is the continuation of [draft evidence admission PR #614](https://github.com/reppiks490/Icarus/pull/614) and [issue #617](https://github.com/reppiks490/Icarus/issues/617).

## Intent

Make provenance visible and usable inside the *existing merged native Horizon observation deck*, not merely as an unwired library or proposal. Provide a meaningful **Verify frozen source** action that reads the owner-authenticated native Blackbox research resource, checks the strict pinned research-only lineage, and displays exactly what has and has not been proven.

The existing source chain is explicitly **synthetic research**. It is not decision-to-equity evidence. The deck must always preserve **Unlinked to observation** for the selected Main/CC observation unless a separately validated source actually provides a direct relation. The previously published Python claim-admission library in PR #614 is kept as an independent future trust gate; this feature does not fabricate an issuer.

## Code and data architecture

- Existing merged `icarus_engine/experience-ui.js` is already served at `/experience-ui.js` and contains `IcarusHorizon`, `IcarusExperience`, and its `#hzObservationPanel`. Add a small self-contained source-origin controller at the end of this already-served asset, avoiding new server/static routes and avoiding files reserved by the separate investigation session.
- The existing native `GET /api/blackbox-research` is already a **read-only, owner-authenticated endpoint**, and `blackbox.snapshot()` verifies frozen SHA-256-pinned source files, experiments, and Horizon parent receipt ancestry before returning AVAILABLE. Do not modify `server.py` or `blackbox.py`.
- Add `/api/blackbox-research` to `workspace-client.js`'s exact shared-read allowlist. All Main/CC1–CC4 workspaces then use the same owner-authenticated endpoint via `IcarusClient.shared(path)`, preserving standard bearer token and page client lifecycle/cancellation. No direct `fetch`, credentials, or provider requests in the panel.
- Render a small native provenance inspection surface inside `#hzObservationPanel` with controlled text-only DOM, clear verification button, receipt fingerprints, paired bounds, evidence-grade disclaimer and explicit observation unlinkage. Style using `experience-ui.css`, preserving the existing Horizon layout and mobile responsiveness.
- The browser is not a receipt signer: JavaScript re-serialization loses Python's integer/floating number distinction (`3.0` becomes `3`), so **do not** re-hash parsed original research payload as though it were the source bytes. The backend verifies exact bytes and original receipt IDs; the client validates schema/authority/risk flags, the independent predeclared pair of known synthetic receipt IDs, ancestry, bounded geometry and an independent digest pin of the **receipt ID pair**. This does not cryptographically authenticate a source other than the server.
- Use a generation-token controller so changed workspaces, epochs, configurations, cursors, page hide, failed authentication and out-of-order replies cannot leave a stale 'verified' display.

## Evidence anchor

At `reppiks490/Icarus` main `55b73b8a3fa2f4b06f952706de96a736204a6570`:
- Original Blackbox transfer fixture receipt `703e6d52a6d31404803405d9f3d1e41f220a06f95e91102ef9c59512c68ddf0b`.
- Horizon release receipt `5f9f76559e3d4d082f7d7f26b4850992e701b009b1211f73c708e5dcf73b5777`.
- SHA-256 of sorted canonical JSON `{"experiment":"<original>","horizon":"<horizon>"}` is `08c21b704788ea816f1f6523f7cc5bb5a12fd24bde55e6402ff9ba965ba92255`.
- The existing Horizon source_transfer includes `parent_receipt_id` equal to the original receipt; its synthetic structural families are 5 / nominal cases 12; paired bounds [-1/4, 1/4] with ambiguous sign. It has no execution authority.

## Alternatives and selection

1. Add an entirely new server/API or dashboard page: duplicates routes and collides with active reservations; rejected.
2. Treat matching timestamps/equity samples as proof of research decisions: unjustified provenance; rejected.
3. **Selected:** read-only, owner-authenticated provenance panel embedded in already-served native Horizon source. Shows verified frozen source, but honest *unlinked observation*, with no new backend operations.

Owner explicitly asked immediate construction, opting out of further design questions. The selected approach is an implementation choice, not asserted as prior detailed owner agreement.

## Constraints / acceptance gates

- Preserve broker-off, research-only, synthetic evidence grade, no training, no provider/paid calls, no credentials, no owner-PC changes, no private screenshot publication.
- No direct historical decision linkage based on chart data. No fabricated claim issuer.
- Must be visible in existing merged native Horizon card without editing `server.py`, `dashboard.html`, or Blackbox modules reserved elsewhere.
- Test native wrapper mounting and read-only route, strict pinned receipts, source tampering, missing crypto, wrong scope, invalid response, stale async completion, unauthorized requester, and read-only unknown-grade/authority claims.
- Run Node and Python tests locally; hosted exact-head CI and full Linux/Windows suite determine merge qualification separately. Source PR merge does not deploy private owner-PC engine.
