# ICARUS agent handoff — Horizon evidence admission

**Date:** 2026-12-09 UTC. **Session:** `chatgpt-20261209-investigation-evidence-gate-2136`.
**Repository:** `reppiks490/Icarus`. **Branch:** `chatgpt/investigation-evidence-gate-20261209`.
**Base at creation:** `4f4acd840ffd6aa4e38cc0ce7625779744f41d7f` (main, provider preflight PR #611 already merged). **Phase:** additive research UI support; *not* server-integrated or deployed.

## Executive handoff

This branch provides independent, offline, fail-closed evidence admission to eventually let the Horizon dashboard display a relationship between a selected portfolio observation and a research decision, **only if a backend independently attests that exact relationship**. It does not infer a join from equity values, charts, timestamps or matching research names. The JS adapter cannot mint an evidence link. The Python library evaluates candidate claims but does not authenticate a source producer.

Linked means `LINKED_RESEARCH_ONLY`. Both modules always emit `execution_authorized=false` and `production_decision_authorized=false`. No provider, broker, secret, live execution, scheduler, market feed, PC engine or mobile runtime was touched. No private screenshot is included.

## Files and responsibility

| File | Purpose |
| --- | --- |
| `icarus_engine/research_evidence_admission.py` | Bounded exact schema, SHA-256 canonicalization, decision time/context/TTL checks and independently trusted whole-claim digest comparison. |
| `icarus_engine/evidence-admission.js` | Standalone browser/Node WebCrypto digest, read-only backend verdict projection, and request-generation controller (`createEvidenceAdmissionSession`) that clears stale asynchronous replies; **not injected into existing HTML**. |
| `tests_engine/test_research_evidence_admission.py` | Pytest: unlinked, trusted synthetic, tampered, context, time, malformed and cross-runtime hash parity. |
| `tests_engine/test_evidence_admission_js.cjs` | Node native tests: deterministic hash, UI projection, six stale-context dimensions, incomplete/malformed verdict, missing crypto, out-of-order requests, invalidation, closed session, errors and changed in-flight observation. |
| `docs/superpowers/specs/2026-12-09-horizon-evidence-admission-design.md` | Evidence contract and trust boundaries. |
| `docs/superpowers/plans/2026-12-09-horizon-evidence-admission.md` | TDD implementation plan and independent integration gates. |
| This document | Source, verification, ownership boundaries and next-agent pickup. |

## Local verification record

Focused commands on the isolated source tree **before publication**:

```sh
python -m pytest -q tests_engine/test_research_evidence_admission.py
# 38 passed (includes Node contract exercised through native pytest routing when Node is present)
node --test tests_engine/test_evidence_admission_js.cjs
# 12 passed, 0 failed
node --check icarus_engine/evidence-admission.js
python -m compileall -q icarus_engine
```

Test-first RED/GREEN: Python initial missing-module ImportError; then 4 tests exposed use of nonexistent `hashlib.compare_digest`, corrected to `hmac.compare_digest`, followed by 38/38 (the latest increment runs the Node suite through a Python test when Node is available). Node initially failed with the missing module; removing the request controller yielded 7 passed / 5 failed, and restoring it yielded 12/12 passed. The full upstream ICARUS test suite **was not run**: this container does not have the complete repository checkout and cannot reach github.com from its shell. Inspect hosted CI on the exact new PR head before merging.

## Integration landscape at inspection

- [Horizon visual PR #609](https://github.com/reppiks490/Icarus/pull/609): open at `b5534631b9df9d6a384d80976130b552bf72bfce`, controls `icarus_engine/experience-ui.js`, `.css`, dashboard browser tests and UI docs. Hosted checks were still running at inspection. It is a frontend observation view, not proof of historical decision linkage.
- [Unified ecosystem PR #602](https://github.com/reppiks490/Icarus/pull/602): open draft at `563d644211882c86bdf69be6ad57805b50ae820a`, synthetic replay/research inventory, not production inference.
- Session `chatgpt-20261209-superpowers-investigation-2108`: active reservation for `investigation-*`, Blackbox Horizon graphics/trace and server/dashboard integration, with related tests/docs. Its named branch `chatgpt/investigation-horizon-20261209` was not available remotely when checked. Prior locally reported tests/screenshots are **not** GitHub publication proof. Coordinate rather than overwrite its paths.
- `reppiks490/icarus-owner-actions` bus: [START_HERE](https://github.com/reppiks490/icarus-owner-actions/blob/main/coordination/START_HERE.md), [ACTIVE](https://github.com/reppiks490/icarus-owner-actions/blob/main/coordination/ACTIVE.md), [collisions](https://github.com/reppiks490/icarus-owner-actions/blob/main/coordination/collisions.json), and this session's event at `coordination/events/2026/12/09/chatgpt-20261209-investigation-evidence-gate-2136/`.
- Other PR branches are not merged or deployed merely because this additive branch exists.

## Trust boundary / producer-to-consumer contract

1. **An independent producer/verifier is still required.** Backend must validate an actual native research receipt, its source ancestry, decision ID, ownership and release evidence. Only the backend may supply `trusted_claim_sha256`, the hash of the complete claim from trusted backend state. **Never calculate a trusted digest from the same user-supplied claim** or browser state. This library is not a signature verifier.
2. Scope each relation to `workspace`, `engine_epoch`, `configuration_sha256`, `session_scope_sha256` and `cursor_ms`. `equity_observation_sha256` is authenticated via the whole `observation_sha256`. Never hash or publish a bearer token to identify session scope.
3. Python use: `evaluate(observation, claim, trusted_claim_sha256=independent_digest, now_ms=backend_clock_ms)`. `UNVERIFIED_CANDIDATE` means no independent digest; `UNLINKED_OBSERVATION` means no claim; mismatches/expiry/unknown fail closed.
4. JS use: after an owner-authenticated read-only route returns the verdict, call `await IcarusEvidenceAdmission.projectEvidenceAdmission(currentObservation, backendVerdict)`. Render the research relation only on `LINKED_RESEARCH_ONLY`; otherwise explicitly unlinked. The adapter's digest comparison is **presentation consistency, not cryptographic authentication of a remote source**.
5. Browser async races: use `const session = IcarusEvidenceAdmission.createEvidenceAdmissionSession(loadQualifiedOwnerVerdict, paintProjection); await session.select(currentObservation)`. It invalidates earlier generations on newer selections, `session.invalidate()` for auth/session/config/engine/cursor changes, and `session.close()` on unmount/logout; each selection publishes `UNLINKED_OBSERVATION` before loading and compares a frozen snapshot before/after the asynchronous projection. **The actual integration must call invalidate on every relevant external context change; the library cannot auto-observe host state and remains unwired.**
6. Never promote synthetic fixtures or research-only provenance to a trading signal, strategy decision, statistical proof, broker readiness or execution permission.

## Independent parallel next-agent work packets

- **Source receipt producer/verifier:** Implement independently from the active `blackbox_horizon_trace.py` reservation, with exact release/receipt lineage and tamper tests. No claim issuer exists yet.
- **Owner-authenticated API:** After `server.py`/Blackbox ownership clears or an explicit cooperation event, add read-only verification route. Missing/untrusted evidence must yield unlinked.
- **Dashboard view:** After PR #609 and the investigation UI session coordinate, load `evidence-admission.js`, request a backend verdict on selection, and invalidate on context changes. Keep `UNLINKED` visually distinct from `LINKED_RESEARCH_ONLY`.
- **Verification/release:** Run native verify/source integrity, Main + CC1–CC4 desktop/mobile browser checks, stale async response, cross-platform LF and authenticated owner-PC readback. Review on exact GitHub head. Merge is not PC deployment.

## Limits and blockers

- No independently verified receipt producer, no demonstrated historical decision-to-equity linkage, no owner-PC readback, no broker enablement.
- No full upstream Linux/Windows suite verified in this execution environment. CI results for this branch must be checked separately on its latest exact head; do not borrow green checks from #609. The self-contained local verification added Node tests under the normal pytest test-routed entry point where Node is available.
- No private screenshot was uploaded to public GitHub. Existing user dashboard screenshots previously encountered an upload review rejection; preserve that decision and do not bypass it.

## Agent pickup

Read `AGENTS.md` and latest owner-actions coordination before changes; create/resume a unique session and scoped PLAN. Verify this branch head and exact test command output. Inspect currently reserved files. Work only on independent interfaces until cooperative scope is declared. When verification is available, publish the exact SHA, workflow runs, risks and non-deployment state as a HANDOFF (not unearned COMPLETE).
## Post-publication hardening receipt — 2026-12-09

- Independently exercised a TDD RED case for the five new session-control behaviors: removing the controller left **7 passed / 5 failed**, then the completed implementation passed **12 Node tests / 0 failed**.
- Exact local command: `python -m pytest -q tests_engine/test_research_evidence_admission.py` → **38 passed**. `node --test tests_engine/test_evidence_admission_js.cjs` → **12 passed**. `node --check icarus_engine/evidence-admission.js` and `python -m compileall -q icarus_engine` exit 0.
- Verified published Git blob identities for the latest JS implementation (`831685af6e212e8ea1f0c9b3812489fb8ebb47d3`) and JS test (`7081fd42b62166a52ade7f9e70fbbaa1e785bfc9`) against locally tested source. Other branch commits can change; always recheck `HEAD`.
- [Dependency follow-up #617](https://github.com/reppiks490/Icarus/issues/617) is the explicit interface for future agents to establish independent receipt provenance and an owner-authenticated read route. No such authority is delivered by this library.
- Source-integrity, full `tests`, and chunked `verify` status must be read fresh on the **newest branch head**. Older green results do not transfer to subsequent code commits. This draft PR remains not deployed and does not enable live execution.
