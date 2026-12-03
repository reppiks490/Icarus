# ICARUS whole-repository audit — 2026-12-02

Status: **complete on the isolated branch** (`freebuff/icarus-data-readiness-audit`).
Audited code commit: `ea4a79d2cf32b4bc6c550420b73ef9cd300f6682` (first audit
commit `92e68e6f`; base `47c1ab68`). Codex-facing handoff:
`docs/handoffs/ICARUS_WHOLE_REPO_AUDIT_CODEX_HANDOFF_20261202.md`.
This is an offline, read-mostly audit plus bounded hardening. It is not a claim
that every historical line was read sequentially; it is a claim that every major
surface was inventoried, the high-risk boundaries were opened and traced, and
every changed behavior has an executable regression except the explicitly noted
preview body-cap branch, which was source-reviewed only.

## Scope and method

The repository was treated as the single source-qualified federation described
by `AGENTS.md`, not as a collection of unrelated packages.

- Creation history: 4,827 commits, first commit `312ff258` on 2026-09-20
  ("Astra: Icarus engine, tests, bridge"), then the paper-plant, federation,
  intelligence, evidence, discovery-registry and readiness eras through
  2026-12-02. The audit started from the current branch tip and read the
  repository instructions, `START_HERE`, `SPEC`, `GOAL`,
  `GITHUB_NATIVE_DATA_FEDERATION.md`, `docs/AI_DATA_ACCESS.md`, the Engine
  manifests, and the prior DATA audit.
- Inventory: 6,062 files, 589 Python files, 165,615 Python lines at the audit
  start. The package map covers the engine, bridge, futures, plant, control,
  mobile gateway, agent, plant/federation tools, schemas, dashboards, studies,
  and both test trees.
- Pass 1 — history, architecture and trust boundaries: package boundaries,
  bridge HTTP/auth/journal paths, futures execution gates, plant/control
  surfaces, workspace routing, dashboards, and remote-sync transports.
- Pass 2 — data, evidence and invariants: provider ownership and standby
  behavior, corpus provenance, Evidence Lab receipts, run-status
  classification, CSV/chart ingestion, and fail-closed evidence semantics.
- Pass 3 — tests and code quality: 4,581 test items collected across
  `tests_engine` and `tests/test_provider_corpus_intake.py`, a pre-change
  behavioral baseline, Windows path portability, focused regressions, and a
  final 4,495-item run. The initial 4,581 collection included the optional
  88-item Playwright file (4,581 - 88 = 4,493); the final run excludes that
  file and includes two added bridge regressions (4,493 + 2 = 4,495). This
  machine has no Chromium, so the browser file is not counted as passing.

No provider request, credential read, live arming, merge, or canonical-bus
write was performed. Reserved files (`pyproject.toml`,
`.github/workflows/test.yml`, `LICENSE.md`, `README.md`) were not modified.

### Subsystem coverage

`No change` means the surface was inspected and no defect worth a risky edit
was confirmed in this pass; it is not an assertion that no future improvement
exists.

| Surface | Coverage | Result |
| --- | --- | --- |
| `icarus_engine` runtime, feeds, evidence/federation, workspace routes | inventory, targeted trace, tests | bounded remote reads, Evidence Lab status, chart CSV cap; no change to execution gates |
| `icarus_bridge` HTTP, auth, journal, dashboard, preview | full trust-boundary trace | webhook/auth/body/journal/dashboard hardening; default-secret consistency and preview body cap added after audit |
| `icarus_futures` execution core | order/risk/recovery and governance trace | no change; `EXECUTION_AUTHORIZED=False`, LIVE fails closed without a governance record |
| `icarus_plant` downloads/drop/plant | lifecycle and ingest trace | clock-ahead mtime guard; no provider contact |
| `icarus_control`, `icarus_agent`, `icarus_mobile_gateway` | route/CLI inventory | no confirmed defect in this pass; no live arming |
| `tools/`, discovery registry, corpus intake | provenance and admission trace | no change beyond existing fail-closed behavior; external credential/ToS blockers retained |
| Dashboards and browser surfaces | source/Node checks | bridge alert-field XSS escaped; optional Playwright suite excluded (no Chromium) |

## What already holds

- `icarus_futures.EXECUTION_AUTHORIZED` and
  `PRODUCTION_DECISION_AUTHORIZED` remain `False`; LIVE construction requires a
  LIVE venue and a separate production-governance record, and no such record
  ships in the repository.
- Provider ownership and `STANDBY_PREFERRED_OWNER` behavior are enforced in the
  discovery/readiness federation; mutation operations are excluded from
  discovery lineage and readiness requires a fresh linked evidence receipt.
- Evidence consumers preserve `execution_authorized=false` and
  `production_decision_authorized=false`; blocked or standby providers remain
  unavailable evidence rather than zero-valued observations.
- The Engine loopback server validates Host and bearer identity, and workspace
  calls are context-scoped.

## Repairs in this pass

| Area | Defect found | Repair | Regression |
| --- | --- | --- | --- |
| Bridge webhook | A malformed webhook body was logged, including a supplied `secret`, and `/status/public` exposes the recent log. | Parse errors log only source, error text and body length. | `test_webhook_parse_errors_never_log_the_secret` |
| Bridge webhook | The request body was read without a bound. | Reads stop at 1,000,000 bytes; declared or streamed oversize bodies return 413. | `test_webhook_rejects_oversized_bodies` |
| Bridge auth | Admin bearer parsing accepted malformed schemes and used a non-constant-time comparison. | Strict `Bearer` scheme and `hmac.compare_digest`. | `test_admin_auth_uses_strict_bearer_scheme_and_constant_time_check` |
| Bridge allowlist | `X-Forwarded-For`/`CF-Connecting-IP` were trusted from any peer. | Forwarded headers are honored only when the actual peer is loopback (the tunnel/proxy case). | `test_webhook_allowlist_ignores_spoofed_forwarded_ip` |
| Bridge parsing | JSON `event="text"` bypassed secret validation and could inject dashboard content. | JSON events all require the configured secret; bare TradingView `alert()` text keeps its legacy journal path but is now filtered from `/status/public` (admin views still show it) because it has no field for a secret. | `test_json_text_events_require_a_secret_but_bare_alert_text_stays_legacy` |
| Bridge bind | The default bind was `0.0.0.0`; known placeholder tokens could be exposed. | Default is `127.0.0.1`; a non-loopback bind or an actually started tunnel is refused while placeholder secrets are configured. | `test_settings_defaults_to_loopback_bind`, `test_serve_refuses_non_loopback_bind_with_default_secrets` |
| Bridge journal | `update_order(**fields)` interpolated arbitrary keyword names into SQL. | Mutable columns are whitelisted; unknown names raise before SQL is built. | `test_journal_update_order_rejects_unknown_column_names` |
| Bridge dashboard | Alert-, position-, quote- and order-derived fields were interpolated into `innerHTML` without escaping, including ladder metadata, gap rows and position/quote summaries. | Every externally sourced display field in those projections is escaped before rendering; alert authentication is serialized once with the alert rather than hand-injected. | Dashboard JavaScript suite, source regression |
| Bridge public status | A bare plain-text `alert()` has no secret field and was visible on `/status/public`. | It remains journaled for admin review but is filtered from the public projection by one guarded `Journal.recent_public_alerts` method used by both the bridge and preview. Authentication provenance is persisted in the `alerts.authenticated` column, written only by the bridge's insert path; client or legacy `raw` metadata cannot promote an alert. The method pages through journal history so older public alerts are not hidden by a run of private text rows. Authenticated JSON text remains public. Pre-migration text rows default to private; this is the deliberate secure default, recoverable through the admin view. | `test_bare_text_is_journaled_but_not_exposed_on_public_status` |
| Bridge public status | A malformed historical `raw` value was a string, so the public filter could raise and return 500. | The projection treats non-dict/malformed metadata as unauthenticated instead of dereferencing it. | `test_bare_text_is_journaled_but_not_exposed_on_public_status` |
| Evidence Lab | Any `RUN_STATUS` other than `RUN_PERSISTED` became `green`; a missing or `FAILED` heartbeat was treated as durable. | Non-persisted or missing status now degrades with an explicit error. | `test_evidence_lab_failed_run_status_is_not_green` |
| Evidence Lab | Remote receipt reads were unbounded. | An 8 MB cap is enforced before JSON/blob processing. | `test_evidence_lab_remote_receipt_read_is_bounded` |
| Brain/Evolution sync | The two GitHub-backed readers had the same unbounded-read pattern. | Both now cap remote responses at 16 MB and fail with a clear error. | `test_brain_remote_read_is_bounded`, `test_evolution_remote_read_is_bounded` |
| Chart ingestion | An operator-selected CSV could be read without a bound. | Text reads stop at 64 MB before decoding. | `test_read_text_csv_rejects_oversized_exports_before_decoding` |
| Plant downloads | A file with an mtime slightly ahead of the clock was skipped even when the settle window was zero. | Apply the settle window only when it is positive. | `test_ingest_downloads_zero_settle_accepts_clock_ahead_mtime` |
| Bridge config | `public_dict()` failed to recognize `replace-me` placeholders; the CLI and doctor had duplicate lists. | One shared placeholder set and `uses_default_secrets()` back the guard and status view. | `test_public_dict_recognizes_every_placeholder_secret` |
| Bridge admin simulation | `/admin/simulate` and the preview demo read bodies without the new bound. | Both use the 1 MB cap; preview also rejects bad/negative/oversize content lengths. The cited regression exercises the admin endpoint; the preview branch was source-reviewed but not independently regression-tested here. | `test_admin_simulate_rejects_oversized_bodies` |
| Coordination bus tests | Relative paths were compared with OS separators; Windows failed on a valid record. | Compare POSIX-normalized relative paths and write new index entries with `/`. | `test_coordination_bus_records.py` |
| Test portability | Symlink rejection tests failed on Windows without `SeCreateSymbolicLinkPrivilege`. | Skip only when the runner cannot create the fixture symlink; supported runners still exercise it. | focused workspace/intake tests |

## Residual risks and explicit blockers

These are recorded rather than silently repaired because they are external,
architectural, or need a policy decision:

1. The canonical coordination bus `reppiks490/icarus-owner-actions` is not
   writable from this workspace. The records here are a validated
   `LOCAL_MIRROR_ONLY` mirror; the lead must relay them.
2. External provider credentials, Intrinio authentication, vendor terms of
   service, and Databento entitlement remain external. No provider was called.
3. A bare plain-text TradingView `alert()` message cannot carry a secret field.
   It remains journaled for operator/admin review but is filtered from
   `/status/public`; an exposed bridge should still use
   `ENFORCE_IP_ALLOWLIST`/the tunnel and must not use placeholder secrets. The
   dashboard is escaped, so this path does not become script execution.
4. `provider_corpus.consume_context` trusts its caller-supplied
   `source_blob_sha`; the documented contract is that it comes from the
   authenticated repository transport. The API does not independently re-hash
   the bytes because it does not receive them.
5. The Databento corpus manifest declares `timestamp_semantics=bar_open_utc`
   but does not claim contract-level gap-free completeness. Treat its CSVs as
   historical context, not as a complete execution tape.
6. `/status/public` intentionally exposes account, position and alert state for
   the local dashboard. The loopback default and the tunnel secret guard bound
   that exposure; it is not an authenticated endpoint.
7. The optional Playwright dashboard suite was not executed here because no
   Chromium binary is installed; it is excluded from the green total rather
   than reported as passing.

## Verification

- `compileall` passed for every changed first-party module and test.
- Focused suites passed: bridge, Evidence Lab, bars, Brain/Evolution sync,
  plant, dashboard JavaScript, workspace research panels, corpus intake, and
  coordination-bus validation.
- Final full suite on audited commit
  `ea4a79d2cf32b4bc6c550420b73ef9cd300f6682`: **4,285 passed, 210 skipped, 0
  failed** of 4,495 collected, exit 0. Preserved evidence:
  `docs/audits/evidence/ICARUS_WHOLE_REPO_AUDIT_20261202_pytest_progress.txt`
  (4,285 `.` and 210 `s` markers),
  `..._collect_only.txt` (independent 4,495-item sum) and
  `..._pytest_exit.txt` (`0`). The only excluded file is the optional 88-item
  `tests_engine/test_workspace_dashboard_browser.py` (no Chromium binary on
  this machine); it is not counted as a pass.
- A separate migration smoke check opened a pre-`authenticated` alerts database:
  the column was added with default `0`, and its legacy text row stayed private
  (`column 0 public []`).
- Environment prerequisites for the final run: the optional Databento extra is
  installed; `PYTHONTZPATH` points at the venv's `tzdata/zoneinfo` so the
  Python 3.10 `-S` restart rehearsal can resolve `America/New_York`. Those are
  environment prerequisites, not code changes.
- No network/provider call, credential use, live broker arming, merge, or
  canonical-bus write occurred.

## Reproduction

```bash
.venv/Scripts/python.exe -m compileall -q icarus_bridge icarus_engine tests_engine
.venv/Scripts/python.exe -m pytest \
  tests_engine/test_bridge.py \
  tests_engine/test_evidence_lab_sync.py \
  tests_engine/test_bars.py \
  tests_engine/test_brain_sync.py \
  tests_engine/test_evolution_sync.py \
  tests_engine/test_dashboard_js.py \
  tests_engine/test_coordination_bus_records.py -q
PYTHONTZPATH="$(pwd)/.venv/Lib/site-packages/tzdata/zoneinfo" \
  .venv/Scripts/python.exe -m pytest tests_engine tests/test_provider_corpus_intake.py \
  --ignore=tests_engine/test_workspace_dashboard_browser.py -q
```
