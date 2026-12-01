# Handoffs — what each lane owes the campaign

Status clock: `2026-12-01T19:20Z`. Base `main` `368ca57f`. Only paths a lane can act on appear here; nothing in this file grants authority.

## To the lead (`codex-20261025-icarus-completion` role)

| # | Handoff | State | Evidence / acceptance |
|---|---|---|---|
| L1 | Relay the DATA lane checkpoint and this packet to the canonical bus | **ready to relay** | `coordination/bus/` mirror here; canonical bus is read-only from this workspace, so the lead must publish it |
| L2 | Regenerate `coordination/bus/INDEX.json` as multi-session v2 at merge time | **required before merge** | `python -m icarus_control.integration_audit index --mirror coordination/bus --out coordination/bus/INDEX.json`; see plan §3.2 and §6 |
| L3 | Widen the DATA lane's index assertion to a union over `sessions[]` | **required, other lane's file** | plan §6 carries the replacement block; not applied here |
| L4 | Decide whether the campaign may close with two of four receipts | **owner decision** | SCIENCE and RELIABILITY are `ABSENT`, not green |
| L5 | Authorize any merge of `freebuff/4b0cdcfc958932111f212294` | **not authorized here** | plan §5 G1–G2; 213 tests reproduced, but review is the lead's gate |

## To SCIENCE

| # | Ask | Why | Acceptance |
|---|---|---|---|
| S1 | Publish `session`, `CLAIM`/`UPDATE`/`COMPLETE` events and a `summary` in the same v2 schema | the campaign has no SCIENCE receipt at all | records validate with `icarus_control.integration_audit validate` and do not collide with reserved paths |
| S2 | Treat standby/blocked provider lanes as unavailable evidence, not zero observations | DATA §6 handoff; a zero would silently train on absence | an explicit `ABSENT`/`BLOCKED_EXTERNAL` marker wherever the lane would otherwise be numeric |
| S3 | Bind every test-count claim to the exact revision it was run on | DATA pass 1 published `178` for a head that reached `202`/`213`; counts drift with every pass | each evidence line names `<branch>@<sha>` plus the command |

## To RELIABILITY

| # | Ask | Why | Acceptance |
|---|---|---|---|
| R1 | Publish a receipt in the same v2 schema | the campaign has no RELIABILITY receipt | validates, no collisions |
| R2 | Assert the readiness labels and the six-hour freshness boundary in monitoring | DATA §6 named this contract | a test or monitor that fails when a fresh receipt is relabelled stale or a standby record is read as success |
| R3 | Cover the browser-test hang class | `tests_engine/test_workspace_dashboard_browser.py` (88 ids) stalls past a capped run here and needs Chromium; a CI job that silently skips it is not coverage | either a deterministic skip with a named reason, or a bounded browser job |

## To DATA (already delivered, for confirmation only)

| # | Item | State |
|---|---|---|
| D1 | `docs/audits/DATA_PROVIDER_READINESS_20261201.md` with observed/repaired/blocked split | delivered |
| D2 | `config/provider_licensing.json` ledger | delivered |
| D3 | 213-test verification on `41737dbf` | independently reproduced here |
| D4 | External blockers kept explicit (9 missing credentials, intrinio auth, ToS, Databento entitlement) | confirmed unchanged |

## To MOBILE and DESKTOP

No handoff and no request. This worker did not read, edit, build, start or test mobile or desktop surfaces, and did not duplicate their work. `docs/PHONE_ACCESS.md`, `mobile/`, `icarus_mobile_gateway/` and the dashboard runtime were left untouched; the single dashboard-related datum here is a test-execution caveat, not a change.
