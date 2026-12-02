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
| H1 | CI (reserved) | `.github/workflows/test.yml` has no workflow-level `permissions:` and its `engine` / `engine-windows` jobs have no timeout. Its Windows job also runs a hand-maintained test-file list, so new tests silently do not run on Windows — including all nine added across both waves: `test_ingress_resource_guards.py`, `test_push_egress.py`, `test_plant_supervisor_recovery.py`, `test_workflow_hardening.py`, `test_relay_request_boundaries.py`, `test_engine_server_bounds.py`, `test_path_boundary_attacks.py`, `test_plant_recovery_edges.py`, `test_auth_boundary_failclosed.py`. | HANDOFF |
| H2 | Runtime recovery | `icarus_plant/supervisor.py` restarts a permanently failing service forever (capped 30 s backoff, `restarts` unbounded). Availability-friendly for a paper engine but it is an infinite crash-loop by design; a bounded "give up + status=CRASH_LOOP" policy needs owner intent. | HANDOFF |
| H3 | CI reliability | `live-engine-federation-gate.yml` persists to `main` under a workflow-level `concurrency` group with `cancel-in-progress: true`; a newer run can cancel an in-flight acceptance persist. Push is atomic and retried, so no corruption, but the receipt may not land. | HANDOFF |
| H4 | CI supply chain | All `uses:` references are major-version tags (`@v4`, `@v5`), not commit SHAs. The new contract test only forbids floating branches (`@main`/`@master`/`@latest`). Full SHA pinning is a separate, repo-wide decision. | HANDOFF |
| H5 | Resource guard | `icarus_engine/server.py` (`ResearchHTTPServer`) set a 30 s handler timeout but had no in-flight cap; the relay cap bounds tunnel traffic, not a local process or a second tunnel. Closed in the 2026-12-02 wave via the shared bounded server (default 64, constructor-overridable), preserving the non-daemon join-on-close behaviour. | FIXED (2026-12-02) |
| R10 | Security boundary | Phone relay forwarded the raw request target, so an absolute-form target (`GET http://evil/x`) reached the engine as a different request line than the one authorised; duplicate `Authorization` headers were validated on the first and forwarded as the last; `Content-Length`/`Transfer-Encoding` conflicts were normalised silently; `/status/public/../admin/...`, `%2e%2e`, `%2f`, `%5c` and dot-segment paths bypassed the public/bearer decision; malformed loopback Hosts (`127.0.0.1:8791@evil`, port `00000`/`99999`, trailing junk) passed; `Forwarded`/`X-Original-URL`-style headers leaked upstream. | FIXED (2026-12-02) |
| R11 | Resource guard | Engine ``ResearchHTTPServer`` had no in-flight cap (H5). | FIXED (2026-12-02) |
| R12 | Path boundary | `csv_access.list_csvs` followed a symlinked `.csv` inside the authorised root and listed an outside file as corpus; malformed roots (NUL byte, over-long name) raised instead of returning empty. | FIXED (2026-12-02) |
| R13 | Runtime recovery | Plant supervisor: no live-pidfile guard on `spawn` (a supervisor restart after a hard kill could start a second engine), two concurrent `reap_and_restart` calls could both spawn, and `icarus-plant stop` signalled a recorded PID without checking its birth token (a reused PID could be killed). | FIXED (2026-12-02) |
| R14 | Security boundary | Mobile session tokens accepted alternative base64 encodings of a valid signature (last-character unused bits, stripped non-alphabet characters); a non-ASCII `Authorization` raised `UnicodeEncodeError`; intelligence gateway matched only literal `Bearer ` and picked the first of duplicate headers. | FIXED (2026-12-02) |
| R15 | CI semantics | Hourly provider persistence failed the job on a no-op run (`git commit` with nothing staged); two multi-OS matrix gates used `fail-fast: true`, hiding one platform's failure behind the other; 15 `actions/checkout` steps on PR-reachable workflows persisted the token into `.git/config` before running repository code. | FIXED (2026-12-02) |
| R16 | Fail-closed robustness | A corrupt/missing `devices.json` raised `ValueError` out of the mobile gateway's session check, surfacing as a dropped connection and a handler traceback. | FIXED (2026-12-02) |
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

## 7. Parallel wave — 2026-12-02 (six independent workstreams)

After the first three audit passes, six disjoint workstreams ran in parallel against the same
branch. Each added its own regressions, and each fix was checked by removing it again and watching
the matching test fail. Total after both waves: **103 new tests across 9 files**.

### 7.1 Relay request boundaries (R10)

Measured pre-fix with raw sockets against a stub upstream (`tests_engine/test_relay_request_boundaries.py`,
23 tests; 12+ fail on the old module):

```
GET http://evil.example/x HTTP/1.1          -> upstream received: GET http://evil.example/x
Authorization: Bearer good + Bearer other   -> relay checked "good", upstream received "other"
Content-Length: 5 + Content-Length: 9       -> 200 (framing conflict silently normalised)
/status/public/../admin/secret              -> 200 without a bearer token
Host: 127.0.0.1:8791@evil                   -> accepted
Forwarded / X-Original-URL                  -> forwarded to engine
```

Fix: reject `Transfer-Encoding`, duplicate `Content-Length`/`Host`/`Authorization` and ambiguous
targets (`..`, `%2e%2e`, `%2f`, `%5c`) with `400` *before* the auth decision; forward only
origin-form `path?query`; strict loopback Host pattern (bracketed IPv6 still accepted); strip
`forwarded`, `x-forwarded-proto`, `x-original-url`, `x-rewrite-url`.

### 7.2 Engine in-flight cap (R11 / H5)

`ResearchHTTPServer` now uses `BoundedThreadingHTTPServer` (default 64 concurrent handlers,
constructor keyword for tests). Two held connections + cap 2 → third gets `HTTP/1.1 503`; after
release a normal authenticated request returns `200`. Non-daemon workers are now joined by
`server_close` (asserted with a 0.4 s handler), preserving the existing Windows/in-process reason
for `daemon_threads = bool(start)`.

### 7.3 CSV symlink escape (R12)

```
root/linked.csv -> ../outside/secret.csv
pre-fix  list_csvs(root) == ["linked.csv", "ok.csv"]
post-fix list_csvs(root) == ["ok.csv"]
```

`_contained()` now compares `realpath` containment per candidate. Malformed roots (NUL byte,
5000-char name, missing path, regular file) return `[]` instead of raising. Workspace ids were
probed separately (`..`, absolute paths, `cc5`, case/whitespace variants, NUL) and correctly
rejected; no change there.

### 7.4 Plant recovery edges (R13)

* Live pidfile now raises `AlreadyRunning` from `spawn`, and `reap_and_restart` defers 30 s instead
  of starting a second engine after a supervisor restart.
* `reap_and_restart` is serialised per plant: two concurrent reapers spawn exactly once.
* Pidfiles carry a `.birth` token; `stop_one` and `icarus-plant stop` refuse to signal a PID whose
  token does not match. A forged sidecar on a real `sleep` child leaves it alive (test), and the
  CLI guard removes the last unverified `_kill_pid` call.
* Crash loop stays rate-limited at 30 s but is still unbounded in attempts (H2 unchanged).
* `icarus-plant start` refuses a live pidfile with a clean message, stops only the services that
  call started (never the live one), and does not rewrite `run/feed.txt`, instead of letting
  `AlreadyRunning` escape as a traceback.
* Stop before start / twice / with corrupt pidfile, and a truncated `status.json`, are safe.

### 7.5 Token boundaries (R14 / R16)

* `SessionSigner` accepted two non-canonical encodings of a valid signature (`sig[:2] + "!!!!" +
  sig[2:]`, and a last-character variant); `_b64d` now uses `validate=True` and re-encodes.
* Non-ASCII `Authorization` was an unhandled `UnicodeEncodeError`; now `AuthError` (401).
* Intelligence gateway accepts RFC-7235 case-insensitive scheme, trims separator whitespace,
  rejects blank credentials and duplicate `Authorization` headers (401).
* Corrupt `devices.json`: pre-fix `RemoteDisconnected` + traceback; post-fix clean
  `503 {"detail": "mobile device store unavailable"}`.

### 7.6 CI semantics (R15)

* `provider-exhaustive-collection.yml` persist step now exits 0 when nothing was staged.
* `config-job-contract.yml` and `windows-background-contract.yml` matrices use `fail-fast: false`.
* 15 checkouts on 13 PR-reachable workflows set `persist-credentials: false`; the main-only
  `persist-acceptance` job keeps credentials because it pushes `HEAD:main`.
* Contract grew 7 → 14 tests: PR-reachable workflows cannot hold write scopes, matrix gates must
  not fail fast, PR checkouts must not persist credentials (self-destructing `test.yml` exemption),
  and main-writing workflows must guard empty diffs. The parser now also accepts scalar/list `on:`
  forms and treats `github.event_name == 'push'` or `contains(github.event_name, 'push')` as non-PR, so
  legitimate jobs are not flagged (audit findings).

### 7.7 Verification run for this wave

```
$ TZ=UTC .venv/bin/python -m pytest \
    tests_engine/test_relay_request_boundaries.py tests_engine/test_engine_server_bounds.py \
    tests_engine/test_path_boundary_attacks.py tests_engine/test_plant_recovery_edges.py \
    tests_engine/test_workflow_hardening.py tests_engine/test_auth_boundary_failclosed.py \
    tests_engine/test_ingress_resource_guards.py tests_engine/test_push_egress.py \
    tests_engine/test_plant_supervisor_recovery.py tests_engine/test_phone_access_proxy.py \
    tests_engine/test_mobile_gateway.py tests_engine/test_access_control.py \
    tests_engine/test_csv_access.py tests_engine/test_workspace_access.py \
    tests_engine/test_plant.py tests_engine/test_restart_persistence.py \
    tests_engine/test_restart_defaults.py -q
... 272 passed, 3 skipped
```

Adjacent engine/gateway suites (server construction, workspace API, command-center routes, config
jobs, all five intelligence-gateway suites): **290 passed, 2 skipped** in the consolidated run.
All 20 workflows still parse under PyYAML (validation-only).

Remaining follow-ups: H1 (reserved `test.yml`), H2 (bounded crash-loop policy), H3
(cancel-in-progress on acceptance persistence), H4 (action SHA pinning), cross-process plant lock
(the new lock is per process), legacy pidfiles without `.birth` remain trusted, and `test.yml`'s
Windows test list must include the nine files above.
