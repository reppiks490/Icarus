# RELIABILITY lane review — `3b5eb8b...360e9e78`

Selected test update: 95 tests passed at `6cd1a777`; the direct probe confirms
`_is_loopback("127.evil.example") is True`. See `RELIABILITY_TESTS.md` and
`RELIABILITY_DELTA.md`.

## Scope

- Repository: `reppiks490/Icarus`, worktree branch `freebuff/icarus-reliability-audit-and-claim`.
- Reviewed ref: `freebuff/icarus-reliability-audit-and-claim` at `360e9e785dce2dcb77902d12756ebde46983e276`.
- Base: `3b5eb8b`, the measured integration/lineage head.
- Diff: **14 commits, 100 files, +4,830 / −228**.
- Authors: `Buffy (Codebuff)` 8 commits, `reppiks490` 6 commits.
- Time range: 2026-12-01T18:36:22Z through 2026-12-01T23:16:01-06:00 (2026-12-02T05:16:01Z).
- Method: `git diff`, `git show`, `git log`, and source inspection only. **No lane checkout, test execution or process start was performed in this review.** All “test exists” statements are static mappings, not pass results.

## Commit groups

| # | Commit | Subject | Main change |
|---:|---|---|---|
| 1 | `ce8ec340b50d904da72a627902126589556d1742` | bound local ingress, harden push egress and CI job guards | Adds bounded phone/mobile handlers, push no-proxy/no-redirect opener, first ingress/workflow tests, lane coordination record |
| 2 | `4ea9e7b22d80f761ca1d7faa42294c69721d904e` | absorb relay client aborts and tighten the CI contract | Separates client disconnects from upstream failures; expands workflow hardening |
| 3 | `df61836ac55f83e2c94ff1a4b1e3a5f9f8242500` | one bounded server and a trustworthy CI contract test | Introduces reusable `bounded_http.py`; switches phone/mobile to it |
| 4 | `05b5a4fd16198784f65a4c2c3821edb93f6152f5` | separate client aborts from engine faults at the relay | Refines bounded worker release and relay response aborts |
| 5 | `c3b818436941b655380f6aecbd538b537a512141` | harden relay boundaries, paths, plant stop and token parsing | Host/path/framing/auth boundaries, engine bounded server, mobile auth canonicalization, plant PID ownership |
| 6 | `f07e944a5befe7135d57eeac39c980151cdad777` | keep the CI contract honest and the plant CLI clean | Plant CLI refusal handling, workflow parser/test corrections |
| 7 | `0a8f2a8af197a91bd9bd4c1f0589eda9b9f6ec30` | never stop the engine a refusal is protecting | Start refusal no longer stops the live service it did not start |
| 8 | `fb01bbf502e20db212985cae4b18e32d0e5c2404` | make a refused start side-effect free | Feed choice is written only after a successful start |
| 9 | `0a33513885d6fa0139988e41a560701d8cf8a5e4` | harden whole-repo boundaries found by triple analysis | 56-file sweep: text IO, assertions, SQL identifiers, feed validation, exception transparency |
| 10 | `e7a20bdab58fc8ff64d2bb8a82dbd3d050b2db74` | record the actual reliability branch in the outbox | Coordination/session branch correction |
| 11 | `eecf4d0c42b1753583532c2a7ee0d0981eba0688` | close the feed malformation contract and audit gaps | Feed row validation, malformed-row reporting, audit alignment |
| 12 | `f6dc8f8a86d1786843dff41cb7c06b521141ca0c` | docs: align the triple-analysis record with measured results | Documentation/coordination only |
| 13 | `4430b009f2b4eb1968324bdfa8462cff430b79fe` | weight a false event by P(true), not by p | Event claims use `1-p` confidence for a false stance |
| 14 | `360e9e785dce2dcb77902d12756ebde46983e276` | align feed validation with the canonical writer | Feed field validation and canonical row contracts |

No commit changes a broker, execution-authority flag, live-arming path, runtime restart, merge or provider collection. `git diff --name-only` contains **no** path matching `broker`, `execution`, `alpaca` or `order`; the only added `execution_authorized` text is false/authority context in coordination/docs.

## Path inventory

All 100 changed paths, grouped; counts sum to 100.

**Workflows — 16.** `.github/workflows/{ascendancy-foundry-evaluator-contract, ascendancy-mechanism-contribution-contract, atlas-diagnostic-pytest, config-job-contract, dashboard-scroll-browser, deep-learning-contract, engine-federation-consumer-contract, icarus-full-export, intelligence-feed-contract, live-engine-federation-gate, live-engine-historical-context-gate, provider-exhaustive-collection, source-data-contract, ui-visual-contract, windows-background-contract, workspace-performance}.yml`

**Coordination — 9.** `coordination/outbox/reliability-ultra-3-20261201/{README.md, session.json, events/20261201T182626Z-claim-reliability.json, events/20261201T190500Z-complete-reliability.json, events/20261201T190600Z-handoff-data.json, events/20261201T190700Z-handoff-science.json, events/20261201T190800Z-handoff-integration.json, events/20261202T043000Z-update-reliability-parallel.json, events/20261202T044040Z-update-reliability-triple.json}`

**Docs — 2.** `docs/reliability/ICARUS_TRIPLE_ANALYSIS_2026-12-02.md`, `docs/reliability/RELIABILITY_AUDIT_2026-12-01_ULTRA3.md`

**Engine — 41.** `icarus_engine/{account_connections.py, apex/store.py, ascendancy/autopilot.py, ascendancy/contribution.py, audit/run.py, bounded_http.py, brain_sync.py, cli.py, commissioning.py, corpus.py, csv_access.py, discovery_registry/store.py, engine_control.py, events/calendar.py, evidence_lab_sync.py, evolution_sync.py, failure/losers.py, feeds/__init__.py, feeds/bars.py, feeds/databento.py, feeds/events.py, feeds/fmp.py, feeds/vintage.py, intelligence_coordination.py, intelligence_feed.py, intelligence_gateway.py, intelligence_orchestration.py, learning_fabric.py, paper_workspaces.py, phone_access_proxy.py, possibility.py, process_identity.py, qualification/operator_duration.py, research_brain_sync.py, restart_defaults.py, runtime.py, server.py, system_audit.py, trainers/artifact.py, trainers/run.py, unzip_batches.py}`

**Mobile gateway — 4.** `icarus_mobile_gateway/{auth.py, proxy.py, push.py, server.py}`

**Bridge — 2.** `icarus_bridge/{cli.py, webhook.py}`

**Plant — 2.** `icarus_plant/{cli.py, supervisor.py}`

**Studies — 2.** `studies/2026-09-27-slot01/{posthoc_newey_west.py, run_study.py}`

**Tools — 2.** `tools/{build_provider_catalog.py, provider_exhaustive_collection.py}`

**Tests — 20.** `tests_engine/{test_auth_boundary_failclosed, test_code_hygiene, test_coverage_intelligence_coordination, test_coverage_intelligence_feed, test_coverage_intelligence_time, test_coverage_operator_duration, test_dashboard_js, test_engine_server_bounds, test_exception_transparency, test_feed_boundary_edges, test_ingress_resource_guards, test_path_boundary_attacks, test_plant_recovery_edges, test_plant_supervisor_recovery, test_push_egress, test_relay_request_boundaries, test_sql_identifier_boundaries, test_text_io_encoding, test_workflow_hardening, test_workspace_research_panels}.py`

## Behavior/security review

### 1. Ingress is now bounded, not just loopback

`icarus_engine/bounded_http.py` adds `BoundedThreadingHTTPServer`:

- `DEFAULT_MAX_INFLIGHT = 32`, `MAX_MAX_INFLIGHT = 256`, backlog 32.
- A non-blocking semaphore admits work; overflow receives a literal `503` with `Retry-After: 1` and `Connection: close`, then the socket is shut down.
- A worker releases the slot in a `finally`; if `Thread.start()` fails, the slot is released and the caller still receives 503.
- `daemon_threads` remains true for the service servers; non-daemon workers are tracked and joined by `server_close`.

`server.py` moves `ResearchHTTPServer` to the shared class with `_ENGINE_MAX_INFLIGHT = 64`; `phone_access_proxy.py` uses `PhoneRelayServer`; `icarus_mobile_gateway/server.py` uses `BoundedThreadingHTTPServer` with 32. Phone/mobile handlers set a 30-second idle timeout (clamped 0.1–120). This addresses connection floods and slowloris-style header retention on all three loopback surfaces.

**Tests:** `test_engine_server_bounds.py` imports `BoundedThreadingHTTPServer`, `_ENGINE_MAX_INFLIGHT` and `serve`; `test_ingress_resource_guards.py` imports `PhoneRelayServer`, `create_handler` and `make_server`. They test overflow 503, continued service, idle close, thread-exhaustion 503, and non-daemon join. These are direct behavioral targets, not name-only references.

### 2. Phone relay boundary is materially stricter

`phone_access_proxy.py` now rejects rather than guesses:

- Host must match a literal loopback address/localhost with a valid port; userinfo, wildcards, bad ports, extra text, `::2` and trailing-dot variants are rejected. `[::1]` is accepted.
- Duplicate `Content-Length`, any `Transfer-Encoding`, duplicate `Host` and duplicate `Authorization` are rejected before forwarding. `_SMUGGLING_SENSITIVE_HEADERS` is checked with `get_all`.
- Absolute-form targets are rewritten to origin-form; a target without a path is 400.
- `%2f`, decoded backslashes, and `.`/`..` path segments are rejected before the credential decision, so the relay cannot authorize one path and forward another.
- Forwarding headers (`Forwarded`, `X-Forwarded-*`, `X-Original-URL`, `X-Rewrite-URL`) are stripped from the loopback request.
- The default/weak token `"icarus"` is explicitly rejected with 428; protected paths still validate the bearer against `/_internal/access/validate` and fail closed (503) if the engine cannot answer.
- Upstream connection failures become 502; client aborts during a response are separated from engine faults and do not produce a traceback. Logging is command/path only, never query or headers.

**Residual gap:** the ambiguous-path check decodes once. A double-encoded `%252e%252e` is not rejected as ambiguous; whether this is exploitable depends on an upstream second decode. The tests cover common single-encoded variants, not double encoding.

**Tests:** `test_relay_request_boundaries.py` uses a real recording upstream and raw sockets for absolute-form, framing, duplicate auth/host, non-loopback Host, IPv6, ambiguous paths, forwarding-header stripping, and foreign-origin preflight. `test_ingress_resource_guards.py` covers idle/abort/overflow behavior. Both directly exercise the changed relay.

### 3. Credential and egress handling

- `icarus_mobile_gateway/auth.py` decodes signatures with strict base64 and re-encodes to require the single canonical form. This rejects alternative character encodings, ignored padding bits, re-added padding and truncation; non-ASCII token material becomes `AuthError` instead of `UnicodeEncodeError`.
- `intelligence_gateway._bearer_from_request` accepts exactly one Authorization value, case-insensitive Bearer, trims surrounding whitespace, and rejects duplicates/blank tokens. `create_intelligence_gateway_app` uses `Exception` rather than `BaseException` for recovery/operation guards, preserving task cancellation.
- `icarus_mobile_gateway/push.py` uses a no-proxy, no-redirect opener for Expo; `proxy.py` already had one for the local engine. The push access token cannot follow a redirect or ambient HTTP proxy.
- `icarus_mobile_gateway/server.py` maps corrupt device-store `OSError`/`ValueError` to a clean 503; snapshot callback failures are logged rather than silently swallowed.
- No new credential is added. The only added literal token is a synthetic `ExpoPushToken[...]` in a test. The Expo token remains environment-derived (`EXPO_ACCESS_TOKEN`).

**Tests:** `test_auth_boundary_failclosed.py` targets canonicalization, non-ASCII, duplicate bearer and corrupt-store 503; `test_push_egress.py` uses a local HTTP endpoint to prove redirect and proxy bypass. These tests would exercise the changed behavior if run.

### 4. Forecast projection now fails closed per row

`intelligence_feed.py`:

- `_malformed` validates the mapping shape, timestamps, required keys, non-empty text fields, target enum, positive integer horizon (≤31,536,000), bounded regime, evidence list, metadata mapping, finite `[0,1]` probabilities, class-label membership and target-specific prediction types.
- A bad row becomes `MALFORMED_FORECAST_ROW` in `feed.unprojected`; one truncated row no longer aborts the whole projection.
- `projected_prediction_count` now counts rows that produced claims, not `len(rows) - len(unprojected)`, so one row can fan out to multiple claims without inflating the row count.
- `as_of` filters returned claims to both observed and received time at or before the boundary, matching the spine's causality rule.
- Event forecasts use `confidence = p` for true and `1-p` for false, with a negative stance for false. This is the commit-13 fix: a false event is weighted by **P(true)**, not by `p` as if it were the false confidence.
- Numeric and unrepresentable targets remain explicitly unprojected, not silently converted.

**Residual gap:** validation is deliberately row-local; it does not prove the source ledger is authentic or that `probabilities` are calibrated. The feed still declares `source_identity_is_not_source_attestation` and `calibrated_confidence_established: false`.

**Tests:** `test_coverage_intelligence_feed.py` imports `forecast_spine` and covers direction/class/numeric, causal receipt, limits, malformed values, timestamp errors, event P(true), projected count and `as_of` boundary. This is direct behavioral coverage.

### 5. Plant refusal and PID ownership

`icarus_plant/supervisor.py` now:

- Writes a PID birth token (`<pidfile>.birth`) and checks it before signaling; a reused PID is not killed.
- Raises `AlreadyRunning` instead of spawning a second service when a live, owned pidfile exists.
- Serializes `reap_and_restart` with `_reap_lock`; a racing reaper cannot double-spawn.
- On `AlreadyRunning`, defers 30 seconds instead of duplicating a live owner.
- `stop_one` and `stop` tolerate missing/corrupt pid/identity files and remove both files.
- Startup/refusal logging is no longer silently swallowed.

`icarus_plant/cli.py`:

- `_spawn_services` stops only the services it started when a later service is already running; it never stops the live service that caused the refusal.
- `_start_plant` writes `run/feed.txt` only after the start is accepted; a refused start is side-effect free.
- `cmd_stop` refuses to signal a PID whose birth token does not match and never force-kills a potentially reused PID.

**Residual gap:** `_pid_owned` trusts legacy pidfiles without a birth token; that is deliberate backward compatibility but weaker than new pidfiles.

**Tests:** `test_plant_recovery_edges.py` covers live PID blocking, reaper deferral, concurrent single spawn, reused-PID stop refusal, corrupt state, CLI refusal and start-side-effect checks. `test_plant_supervisor_recovery.py` covers backoff, no-respawn-while-stopping and fresh-service behavior. Direct behavioral coverage.

### 6. Workflow hardening

All 16 changed workflows receive `timeout-minutes` where missing. Checkout steps in PR-reachable workflows add `persist-credentials: false`. `deep-learning-contract.yml` and `icarus-full-export.yml` add top-level `contents: read`; `config-job-contract.yml` and `windows-background-contract.yml` add `fail-fast: false`; `provider-exhaustive-collection.yml` exits cleanly when the generated diff is empty.

No trigger is added or changed to `pull_request_target`; no new write permission is introduced. Existing `contents: write` remains only on the provider collection (main push) and the main-only job in `live-engine-federation-gate.yml`; the latter already had it and now has a timeout. The workflow test is a parser over the repository files, not an Actions run.

**Tests:** `test_workflow_hardening.py` checks least-privilege declarations, write-token placement, PR reachability, checkout persistence, matrix fail-fast, empty-diff guards, job timeouts, `pull_request_target`, floating action refs, concurrency and trigger parsing. It directly exercises the changed YAML text.

### 7. Smaller whole-repo fixes

- Path/IO: `csv_access.py` resolves symlink targets and rejects paths outside the authorized root; `paper_workspaces.py` chains backup-conflict errors; `unzip_batches.py` adds a 600-second timeout and `--` before clone arguments; `process_identity.py` reads `/proc` with replacement for arbitrary `comm` bytes.
- SQL/assertions: `apex/store.py` fixes table/id allowlist pairs; `failure/losers.py` quotes SQLite identifiers; multiple `assert` statements are replaced with explicit `ValueError` for `python -O`.
- Time/qualification: `operator_duration.py` rejects non-finite/non-positive timeframes and keeps half-target horizons above the floor.
- Encoding/logging: `account_connections`, `audit`, `trainers`, `studies`, `tools` declare UTF-8; several background loops now log exception class instead of swallowing; `feeds/databento.py` preserves the original stop exception with `from`.
- `feeds/__init__.py` and `events/calendar.py` replace `assert`/late-binding row reads with explicit errors and bound row aliases.

## Test mapping

18 test files are **new** in this diff; 2 are modified. Static test-function count is 122 across the 18 new files; this is a collection count, not a pass count.

| Test file | Tests | Target of the changed behavior | Would exercise it? |
|---|---:|---|---|
| `test_auth_boundary_failclosed.py` | 10 | `auth.py`, `_bearer_from_request`, mobile corrupt store | Yes; direct imports and real server test |
| `test_code_hygiene.py` | 4 | static AST/text checks over production code | Yes as static checks; not runtime |
| `test_coverage_intelligence_coordination.py` | 9 | `intelligence_coordination.py` None/bounds | Yes |
| `test_coverage_intelligence_feed.py` | 12 | `intelligence_feed.py` validation/probability/as-of | Yes |
| `test_coverage_intelligence_time.py` | 5 | `intelligence_time` utilities used by the feed | Adjacent precondition; time module itself is not in this diff |
| `test_coverage_operator_duration.py` | 9 | `qualification/operator_duration.py` | Yes |
| `test_dashboard_js.py` | 46 | server `COMMANDS` regex | Adaptation only; one regex changed, no new runtime behavior |
| `test_engine_server_bounds.py` | 4 | `bounded_http.py` and `server.serve` | Yes; real server/overflow/join |
| `test_exception_transparency.py` | 2 | brain sync and gateway recovery logging | Yes; caplog |
| `test_feed_boundary_edges.py` | 3 | `feeds/__init__.py`, `events/calendar.py`, `runtime.py` | Yes |
| `test_ingress_resource_guards.py` | 9 | phone/mobile bounded servers, idle/abort | Yes; real HTTP sockets |
| `test_path_boundary_attacks.py` | 10 | `csv_access.py`, `paper_workspaces.py` | Yes |
| `test_plant_recovery_edges.py` | 10 | `plant/supervisor.py`, `plant/cli.py` | Yes; direct functions/subprocess CLI |
| `test_plant_supervisor_recovery.py` | 4 | reaper/backoff policy | Yes |
| `test_push_egress.py` | 2 | `push.py` no redirect/no proxy | Yes; local endpoint |
| `test_relay_request_boundaries.py` | 10 | `phone_access_proxy.py` boundaries | Yes; raw requests |
| `test_sql_identifier_boundaries.py` | 3 | `apex/store.py`, `failure/losers.py` | Yes |
| `test_text_io_encoding.py` | 2 | UTF-8 sites in engine/tools/studies | Yes as static/subprocess checks |
| `test_workflow_hardening.py` | 14 | all changed workflows | Yes as YAML text parser |
| `test_workspace_research_panels.py` | 6 | workspace symlink behavior | Modified test adds a Windows skip; not new coverage |

**Not verified:** no test was executed against `360e9e78`. The test files import the changed modules and many start real servers, so the mapping is strong, but a future merge must run the lane suite in the lane worktree before claiming green. `test_workspace_research_panels.py` can skip its symlink assertion on Windows without the symlink privilege; that is a platform-limited test, not a pass.

## Risks/limits

1. **Broad blast radius:** 41 engine files and 16 workflows, but most edits are small boundary/exception/encoding changes. The security core is `bounded_http.py`, `phone_access_proxy.py`, `auth.py`, `push.py`, `intelligence_gateway.py`, `server.py` and `plant/*`.
2. **No execution evidence:** the lane’s own tests were not run; CI was not run; no browser/Chromium or provider collection was performed.
3. **Parser-based workflow tests:** `test_workflow_hardening.py` validates YAML structure, not GitHub’s actual token semantics or action behavior. A green parser test is not a green Actions run.
4. **Residual proxy/path ambiguity:** single-decode path checks do not cover double-encoded traversal; duplicate-header handling depends on the HTTP parser’s `get_all` behavior.
5. **Legacy PID trust:** pidfiles without a birth token remain trusted for backward compatibility.
6. **Feed authority:** malformed-row handling is not source attestation; the feed still exposes raw, uncalibrated probabilities and explicitly rejects numeric/unsupported targets rather than projecting them.
7. **Modified tests:** `test_dashboard_js.py` only adapts a regex to the new server layout; `test_workspace_research_panels.py` adds a platform skip. Neither proves the lane’s production changes.
8. **No live authority change:** the lane does not arm a broker, bypass execution gates, restart the runtime, collect providers or merge. The review found no added secret literal beyond a synthetic test push token.

## Owner decision

Do **not** merge the lane wholesale on this evidence. Port/merge the security and boundary subset (`bounded_http`, phone relay, mobile auth/push/server, gateway duplicate-bearer handling, feed validation, plant PID/refusal handling) only after running the lane’s own tests in its worktree on Linux and Windows. Treat the workflow changes as a separate CI review; the parser test is not a substitute for an Actions run. Coordination/docs changes can be archived or merged independently. Preserve `execution_authorized=false` and do not reinterpret any of these changes as live-trading authorization.

VERDICT: **HOLD FOR LANE TEST EXECUTION — PORT THE SECURITY/BOUNDARY CORE, NOT THE WHOLE BRANCH.**
