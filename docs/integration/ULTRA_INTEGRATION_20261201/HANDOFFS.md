# Handoffs — what each lane owes the campaign

Status clock: `2026-12-01T19:55Z`. Base `main` `368ca57f`. Nothing here grants authority.

## To the lead (`codex-20261025-icarus-completion` role)

| # | Handoff | State | Evidence / acceptance |
|---|---|---|---|
| L1 | Relay this packet and the three lanes' records to the canonical bus | **blocked, two causes** | no write credential, and the canonical tree currently fails its own validator on 33 legacy records so its maintenance workflow would reject the push; relay recipe is measured (plan §3.7, OWNER_ACTIONS A1) |
| L2 | Regenerate the mirror index at merge time | **required before merge** | `python -m icarus_control.integration_audit index --mirror coordination/bus --out coordination/bus/INDEX.json`; emits v2 with `sessions[]` and `handoff_digest` |
| L3 | Apply the three test widenings in plan §6 | **required, DATA's file** | measured `3 failed / 3 passed` → `6 passed` in a scratch tree; not applied to the repository |
| L4 | Close only with four receipts, or decide explicitly to close without SCIENCE | **owner decision** | SCIENCE is `ABSENT`; DATA, RELIABILITY and INTEGRATION are terminal |
| L5 | Authorize any merge of the DATA (`7509fbe`) or RELIABILITY (`05b5a4fd`) branches onto `main` `f4a239dc` | **not authorized here** | 234 and the reliability regression set reproduced; new main verified as `368ca57f` + one catalog receipt; this branch merges cleanly into it; review remains the lead's gate |
| L6 | Decide the `max_inflight=32` / `request_timeout=30` phone-ingress bounds | **owner/lead decision** | RELIABILITY handoff; normal flows unchanged, only failure boundaries |

## To SCIENCE

| # | Ask | Why | Acceptance |
|---|---|---|---|
| S1 | Publish `session`, `CLAIM`/`UPDATE`/`COMPLETE` events and a `summary` in the v2 schema | no SCIENCE branch or record exists anywhere reachable | records validate with `icarus_control.integration_audit validate` and collide with no reserved path |
| S2 | Treat standby/blocked provider lanes as unavailable evidence, not zero observations | DATA's handoff; a zero silently trains on absence | explicit `ABSENT`/`BLOCKED_EXTERNAL` wherever the lane would otherwise be numeric |
| S3 | Name the exact revision on every evidence line | DATA's own count moved `178 → 213 → 234` as its branch advanced; each was correct at its head | each evidence line reads `<branch>@<sha>` plus the command |

## To RELIABILITY (delivered, for lead relay only)

| # | Item | State |
|---|---|---|
| R1 | Ingress bounds: idle close, `max_inflight=32`, `503 + Retry-After` on relay and gateway | delivered and handed to INTEGRATION |
| R2 | Push egress: no redirects, no ambient proxies, fail-closed | delivered; proven before/after |
| R3 | Workflow hardening: bounded timeouts, `contents: read`, no floating refs | delivered; `test_workflow_hardening.py` |
| R4 | Supervisor recovery: backoff 2/4/8/16/30 s with a 30 s ceiling | delivered; pinned by test |
| R5 | Five findings handed off because they sit in reserved or owner-scoped paths (`test.yml`, crash-loop policy, cancel-in-progress, SHA pinning, engine in-flight cap) | lead/owner decision |

## To DATA (delivered, for confirmation only)

| # | Item | State |
|---|---|---|
| D1 | Provider readiness, licensing ledger, registry repairs and `HANDOFF.md` | delivered |
| D2 | `234 passed` on `7509fbe` with its four-target command | independently reproduced here |
| D3 | External blockers kept explicit (nine missing credentials, intrinio auth, ToS, Databento entitlement) | confirmed unchanged |
| D4 | Bus-test compatibility with additional lanes | **three assertions need widening** (plan §6); measured, not assumed |

## To MOBILE and DESKTOP

No request and no edit from this lane. RELIABILITY did change `icarus_mobile_gateway/{server,push}.py` and `icarus_engine/phone_access_proxy.py` under its own claim; that is its handoff, not this lane's work. This lane did not read, build, start, restart or test the phone, the mobile app or the desktop dashboards, and did not duplicate either lane's work. `docs/PHONE_ACCESS.md`, `mobile/` and the runtime launch paths are untouched here; the only dashboard-related datum is the 88-id test-execution caveat.
