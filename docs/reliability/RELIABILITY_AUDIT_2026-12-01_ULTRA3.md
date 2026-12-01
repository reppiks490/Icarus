# ICARUS reliability audit — ultra worker 3 of 4 (2026-12-01)

Session: `freebuff-20261201-reliability-ultra3` · Branch: `freebuff/4b49acd7fe3c1274dd3f3872`
Scope: CI, security boundaries, resource guards, runtime recovery, fail-closed tests.
Authority: `execution_authorized=false`. No live restart, no broker/arming change, no merge, no
provider collection, no main-branch write.

## 1. Coordination state read before editing

Canonical bus `reppiks490/icarus-owner-actions` cloned at `aacf4b4` (2026-11-24) and read:
`coordination/START_HERE.md`, `ACTIVE.md`, `collisions.json` (0 collisions), `owner_status.json`,
`directives/2026-10-16-mass-chat-operating-contract.md`, session/event schemas.

Reservations found in `ACTIVE.md` and respected (not touched):

| Reserved target | Holder | Handling |
|---|---|---|
| `reppiks490/Icarus:.github/workflows/test.yml` | `icarus2-20261020-federation-integration` | Not edited; handoff below |
| `reppiks490/Icarus:pyproject.toml` | same session | Not edited |
| `reppiks490/Icarus:LICENSE.md`, `README.md` | `codex-20261025-icarus-licensing` | Not edited |
| `reppiks490/icarus-owner-actions:coordination/*` | — | Read-only here (no push credential); records staged in `coordination/outbox/reliability-ultra-3-20261201/` |

No collision exists for any path this worker changed. No other worker was editing the same files
(collisions view empty; no newer claims on these paths in the Nov-2026 events).

## 2. Findings

Legend: **FIXED** = repaired and regression-tested here; **HANDOFF** = real gap in a reserved or
owner-scoped path; **BLOCKED** = external, not an ICARUS-owned defect.

| ID | Area | Finding | Status |
|---|---|---|---|
| R1 | Security boundary | `ExpoPushClient.send` followed HTTP redirects and re-sent `Authorization: Bearer <EXPO token>` to the redirect target; it also used ambient proxy settings. `proxy.py` already refuses both for engine credentials. | FIXED |
| R2 | Resource guard | Phone relay (`phone_access_proxy.py`) had no idle-connection timeout and an unbounded `ThreadingHTTPServer` worker pool. `docs/PHONE_ACCESS.md` retires the old viewer-token tunnel flow, but the module is still the documented loopback relay a tunnel can publish (and is reachable by any local process); with a tunnel attached, any Internet client could hold threads indefinitely. | FIXED |
| R3 | Resource guard | Mobile gateway (`icarus_mobile_gateway/server.py`) had the same two gaps; `/v1/events` long-polls hold a handler thread for up to 30 s. | FIXED |
| R4 | Fail-closed robustness | After R2, an idle-timeout error exposed a latent bug: the relay's `log_message` dereferenced `self.command`, which does not exist when the request line was never parsed → `AttributeError` traceback per idle client. | FIXED |
| R5 | CI resource guard | 11 unclaimed workflows (12 jobs) had no `timeout-minutes`; a hung pip/install/test would run for GitHub's 6-hour default. | FIXED |
| R6 | CI token boundary | `deep-learning-contract.yml` and `icarus-full-export.yml` had no top-level `permissions:` block and inherited the repository default token. | FIXED |
| R7 | CI contract | Nothing prevented a new workflow from reintroducing R5/R6, `pull_request_target`, a floating action ref, or an unserialized main-push job. The contract test now enforces per-job exemptions, a write-scope invariant (a write token only where `main` is pushed) and self-destructing exemptions. | FIXED (new contract test) |
| R8 | Runtime recovery | `Plant.reap_and_restart` (the only automatic engine respawn path) had no regression coverage: backoff growth, 30 s ceiling, stop handling and "do not launch a never-started service" were untested. | FIXED (tests only) |
| R9 | Security boundary | The relay's response sender (`_respond`) did not absorb a client abort, and the 502 path is itself reached from an `except` block. A client that aborts before the loopback answer is written produced an unhandled `ConnectionResetError` traceback (reproduced: "Exception occurred during processing of request" with a full stack). Separately, any `OSError` while writing the relayed answer was reported as "upstream unavailable", so a normal client navigation read as an engine outage. | FIXED |
| H1 | CI (reserved) | `.github/workflows/test.yml` has no workflow-level `permissions:` and its `engine` / `engine-windows` jobs have no timeout. Its Windows job also runs a hand-maintained test-file list, so new tests silently do not run on Windows — including all four added here: `test_ingress_resource_guards.py`, `test_push_egress.py`, `test_plant_supervisor_recovery.py`, `test_workflow_hardening.py`. | HANDOFF |
| H2 | Runtime recovery | `icarus_plant/supervisor.py` restarts a permanently failing service forever (capped 30 s backoff, `restarts` unbounded). Availability-friendly for a paper engine but it is an infinite crash-loop by design; a bounded "give up + status=CRASH_LOOP" policy needs owner intent. | HANDOFF |
| H3 | CI reliability | `live-engine-federation-gate.yml` persists to `main` under a workflow-level `concurrency` group with `cancel-in-progress: true`; a newer run can cancel an in-flight acceptance persist. Push is atomic and retried, so no corruption, but the receipt may not land. | HANDOFF |
| H4 | CI supply chain | All `uses:` references are major-version tags (`@v4`, `@v5`), not commit SHAs. The new contract test only forbids floating branches (`@main`/`@master`/`@latest`). Full SHA pinning is a separate, repo-wide decision. | HANDOFF |
| H5 | Resource guard | `icarus_engine/server.py` (`ResearchHTTPServer`) sets a 30 s handler timeout (`server.py:1360`) but still has no in-flight cap; the relay cap bounds tunnel traffic, not a local process or a second tunnel. Reported, not changed (large, actively claimed surface). | HANDOFF |
| B1 | Coordination | This workspace has no credential for `reppiks490/icarus-owner-actions` (anonymous clone works; `git push --dry-run` → `could not read Username`). The RELIABILITY claim/complete records therefore live in the repo outbox, not the canonical bus. | BLOCKED |

Owner-dependent items (phone pairing, `warm:true` observation, PC restart) were skipped as
instructed.

## 3. Reproducible evidence — before and after

Environment: Python 3.12.3, `.venv` from `pip install -e ".[dev]"`, `TZ=UTC`.

### R1 push egress (measured, `/tmp/proof/proof_before.py` run against HEAD then branch sources)

Pre-fix:

```
PUSH_OK_FLAG True REDIRECT_TARGET_HITS [('get', '/capture', 'Bearer push-secret')]
```

Post-fix:

```
PUSH_OK_FLAG False REDIRECT_TARGET_HITS []
```

This is a real credential-disclosure path: any 3xx from the push endpoint (compromised DNS/TLS
termination, misconfigured proxy, hostile `HTTPS_PROXY`) received the Expo access token.

### R9 relay client abort (measured, direct harness)

A slow loopback upstream plus a client that aborts before the answer:

Pre-fix (guard removed for the measurement):

```
upstream unavailable (ConnectionResetError)
Exception occurred during processing of request from ('127.0.0.1', 58262)
Traceback (most recent call last):
  ... phone_access_proxy.py, line 221, in _proxy -> self.end_headers()
ConnectionResetError: [Errno 104] Connection reset by peer
During handling of the above exception, another exception occurred:
  ... in _proxy -> self._respond(502, b"ICARUS local service unavailable")
```

Post-fix: only `upstream unavailable (ConnectionResetError)` is logged and the handle_error hook is
never called. The regression (`test_phone_relay_response_send_absorbs_a_client_abort`) fails with
`ConnectionResetError: peer reset` when the sender guard is removed.

### R2/R4 relay idle handling (same harness)

Pre-fix:

```
IDLE_GUARD_TIMEOUT_ATTR None
IDLE_CONNECTION_STILL_OPEN_AFTER 1.502 SECONDS
REQUEST_TIMEOUT_PARAMETER REJECTED: create_handler() got an unexpected keyword argument 'request_timeout'
```

Post-fix:

```
IDLE_GUARD_TIMEOUT_ATTR 30.0
--- short-timeout instance ---
IDLE_GUARD_TIMEOUT_ATTR 0.25
IDLE_CONNECTION_CLOSED_AFTER 0.262 SECONDS bytes= b''
```

### Test runs

```
$ TZ=UTC .venv/bin/python -m pytest \
    tests_engine/test_access_control.py tests_engine/test_phone_access_proxy.py \
    tests_engine/test_mobile_gateway.py tests_engine/test_restart_persistence.py \
    tests_engine/test_restart_defaults.py tests_engine/test_execution_controls.py \
    tests_engine/test_csv_access.py tests_engine/test_workspace_access.py -q
........................................................................  [ 34%]
ss......................................................................  [ 68%]
..................................................................       [100%]
```

```
$ TZ=UTC .venv/bin/python -m pytest \
    tests_engine/test_ingress_resource_guards.py tests_engine/test_push_egress.py \
    tests_engine/test_plant_supervisor_recovery.py \
    tests_engine/test_workflow_hardening.py -q
......................                                                   [100%]
```

New regressions (22 tests):

* `test_ingress_resource_guards.py` (9) — idle close for relay and gateway, no log traceback on
  idle close, response send and preflight absorb a client abort, 503 at the in-flight limit with a
  healthy probe afterwards, 503 (not an empty connection) when no worker thread can start,
  long-poll still served under the cap.
* `test_push_egress.py` (2) — redirect refusal and ambient-proxy bypass for the Expo client.
* `test_plant_supervisor_recovery.py` (4) — backoff 2→4→8→16→30 s, 30 s ceiling, no respawn
  before deadline, respawn at deadline, no respawn while stopping, no first-launch by the reaper.
* `test_workflow_hardening.py` (7) — least-privilege `permissions`, bounded `timeout-minutes`,
  write-scope only where `main` is pushed, no `pull_request_target`, no floating action refs,
  serialized main pushes, self-destructing per-job exemptions.

Workflow structure was additionally parsed with PyYAML (validation-only install, not a project
dependency): 20 workflows, 0 parse errors, every non-reserved job has an integer timeout.

## 4. What changed

Code (behaviour-preserving except at the failure boundary):

* `icarus_engine/bounded_http.py` — new shared `BoundedThreadingHTTPServer` (in-flight cap,
  explicit 503 overflow, exact-once release, backlog). One owner instead of two copies; the
  gateway imports it, which is safe because both packages ship in the same distribution.
* `icarus_engine/phone_access_proxy.py` — `timeout=30` handler window, `PhoneRelayServer` built on
  the shared bounded server, overflow-safe log helper, and a response sender that absorbs client
  aborts (R4, R9).
* `icarus_mobile_gateway/server.py` — same guards for the gateway (`request_timeout`,
  `max_inflight` keyword arguments on `make_server`; defaults 30 s / 32).
* `icarus_mobile_gateway/push.py` — push requests bypass ambient proxies and never follow
  redirects.

CI (timeouts added; no job logic changed):

`ascendancy-foundry-evaluator-contract` 20, `ascendancy-mechanism-contribution-contract` 25,
`atlas-diagnostic-pytest` 45, `config-job-contract` 20, `deep-learning-contract` (permissions
only; already 20), `engine-federation-consumer-contract` 25, `icarus-full-export` 20 +
`permissions: contents: read`, `intelligence-feed-contract` 30,
`live-engine-federation-gate` 45 / 20, `live-engine-historical-context-gate` 30,
`source-data-contract` 40, `windows-background-contract` 25.

Not changed: `test.yml`, `pyproject.toml`, `LICENSE.md`, `README.md`, any trading/execution
code, any provider workflow's collection logic, any runtime restart procedure.

## 5. Handoff detail for the lead (H1)

Reserved file `.github/workflows/test.yml` should receive, when the reservation is released:

```yaml
permissions:
  contents: read
```
at workflow level, plus `timeout-minutes:` on the `engine` (45) and `engine-windows` (40) jobs.
Recommended follow-up: replace the hand-maintained Windows test list with `python -m pytest
tests_engine -q` (or a marker/selection file) so new tests cannot be silently excluded from the
Windows contract.

## 6. How to reproduce

```bash
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
TZ=UTC .venv/bin/python -m pytest tests_engine/test_ingress_resource_guards.py \
  tests_engine/test_push_egress.py tests_engine/test_plant_supervisor_recovery.py \
  tests_engine/test_workflow_hardening.py -q
```

The before/after harness is the two-phase `git stash push -- icarus_engine/phone_access_proxy.py
icarus_mobile_gateway/push.py` run described in §3; it needs no network and no owner state.
