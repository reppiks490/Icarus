# Horizon evidence admission — offline, fail-closed contract

Status: scoped additive implementation, independent of active UI and research work. Date: 2026-12-09.

## Intent

Allow the native Horizon/Blackbox investigation UI to display a **read-only, source-qualified relationship** between a selected Main/CC observation and a research decision **only when** an independently verified claim actually names that exact observation. Ordinary equity or cursor data must never be inferred to belong to a research receipt. Consumers can render an explicitly unlinked observation without a research relation.

This is a **library and contract**, not an endpoint, service, signer, dashboard replacement, provider integration, broker action, CI rollout, or runtime deployment. Other active sessions own the dashboard, Blackbox graphics, frozen trace, server routes and existing research authority. The new code does not modify any of those reserved assets.

## Approaches considered

1. **Join by timestamps or equity proximity:** small interface, but invents provenance; rejected.
2. **Trust a browser-supplied JSON claim:** easy to wire but lets arbitrary inputs declare a research match; rejected.
3. **Exact observation hash + independent trusted claim digest (chosen):** pure Python validation and unprivileged JS display projection. Requires a later server-side provenance producer/verifier; guarantees presentation cannot promote itself to authority.

The owner requested immediate continuation; implementation uses option 3 without waiting for another design round. This is a deliberate implementation choice, not a previously owner-approved detailed architecture.

## Data contract

Observation version `icarus-observation-v1` carries **exactly**: `version`, `workspace` (`Main` or `CC1`-`CC4`), `engine_epoch` (bounded opaque non-secret revision), `configuration_sha256`, `session_scope_sha256` (digest of non-secret scope descriptor; never a bearer token), `cursor_ms` (bounded nonnegative integer), `equity_observation_sha256` (digest of the recorded observation envelope; this module does not obtain or validate prices). All digests are lowercase 64-character SHA-256 hex strings.

Claim version `icarus-research-link-v1` carries **exactly**: `version`, `observation_sha256`, the same workspace/epoch/config/session/cursor values, `research_receipt_sha256`, `research_repo` (`reppiks490/Icarus` or `reppiks490/Icarus-engine`), `research_commit` (40 hex characters), `decision_id` (bounded ASCII), `decision_ms`, `issued_ms`, `expires_ms`, `evidence_grade` (`SYNTHETIC_FIXTURE` or `SOURCE_QUALIFIED_HISTORICAL`). `decision_ms <= cursor_ms`; `issued_ms <= now_ms <= expires_ms`. `observation_sha256` is the digest of exact canonical JSON of the complete observation. A claim is not a source receipt: it is an assertion of relation that must itself be validated against its producer's independent evidence. No execution-authorizing evidence grade exists in this contract.

Canonical JSON: deterministic sorted UTF-8 keys, no ASCII escaping, compact separators, no non-finite values. Reject duplicate/extra keys when parsing a JSON text upstream; this library accepts Python dicts, so callers must enforce unique keys at their own deserialization boundary. Reject bool-as-int, unbounded fields, malformed digests, extra or missing fields, noncanonical encoded size > 4096 bytes, and clocks > `2**53-1`. The admitted claim digest is the SHA-256 of the **whole exact claim**, not a user-selected receipt id.

Python interface: `evaluate(observation, claim=None, *, trusted_claim_sha256=None, now_ms=None) -> dict`. If `claim` is missing, classify `UNLINKED_OBSERVATION`; invalid data is `INVALID_OBSERVATION` or `INVALID_CLAIM`; mismatches, future decision, future issue, expiration and absence/mismatch of trusted digest fail closed. Only a claim pinned by a caller-supplied *independently trustworthy* digest can return `LINKED_RESEARCH_ONLY`. `evaluation.execution_authorized` and `evaluation.production_decision_authorized` are always false.

The `trusted_claim_sha256` parameter is **not** a signature or authority system. It is meaningful only if supplied by a backend that independently validated the claim's exact receipt, signature/ancestry, access control and repo revision. Never populate it from browser state or from the same untrusted claim. Hash equality alone does not establish evidence provenance.

JavaScript interface: `projectEvidenceAdmission(observation, serverVerdict) -> Promise<projection>` computes an independent canonical SHA-256 of a validated local observation and returns a display-only `LINKED_RESEARCH_ONLY` status *only* if a trusted backend verdict names its exact digest and declares `LINKED_RESEARCH_ONLY`. Its projection is expressly non-authoritative, and missing/unavailable WebCrypto yields `UNLINKED_OBSERVATION`. Browser input never creates a trusted claim digest or verifies remote receipts.

## Goals and success conditions

- Unknown receipts, missing producer, stale session, changed configuration/engine/cursor, receipt tampering and clock ambiguity cannot yield a linked display.
- Both modules have tests for legitimate synthetic, unknown, mismatch, expiry and tampering; Python test-first RED/GREEN evidence is recorded.
- No financial, provider or private user data; no screenshot committed; no live engine or order operations.
- Durable spec, plan, source provenance and implementation handoff in GitHub, on an isolated branch/PR with checks reported honestly.

## Non-goals and anti-goals

- No order execution, broker arming, trading signal, strategy decision, production promotion, evaluation of real trading outcomes, raw market data collection, server route, or browser UI redesign.
- Never silently treat a correctly formatted hash or a claim submitted by a browser as a verified research receipt.
- Never invalidate or overwrite active changes in PR #609 or the `chatgpt-20261209-superpowers-investigation-2108` workstream.

## Future integration gate

The owner-authenticated server must create or verify claims from independently qualified native research receipts and issue a bounded verdict tied to a request-specific observation hash; the UI can then render it with the JS projection. Auth/session changes must zero the previous verdict; its backend must fail closed on unavailable evidence. Keep all routes read-only. Verify source on the exact PR head, review interaction against active UI branch, then optionally integrate as a separate PR after the other owners coordinate. Do not mistake merge for PC deployment.
