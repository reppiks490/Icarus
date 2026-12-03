# ICARUS whole-repository audit — Codex handoff

Status: **COMPLETE on an isolated local branch — LOCAL_MIRROR_ONLY, relay required.**
Audience: the Codex lead or any next ICARUS worker continuing from this audit.

## Start here

Read, in this order:

1. `AGENTS.md` — federation rules, provider ownership, execution boundary and
   the mandatory coordination bus.
2. `docs/audits/ICARUS_WHOLE_REPO_AUDIT_20261202.md` — the full audit record,
   subsystem coverage, every repair and the residual blockers.
3. `docs/audits/DATA_PROVIDER_READINESS_20261201.md` — the preceding DATA
   provider-readiness audit that this whole-repository pass builds on.
4. This handoff — exact state, access instructions, verification commands and
   the continuation checklist.
5. `coordination/bus/HANDOFF.md` — the relay digest and role-specific notes.
6. `coordination/bus/events/2026/12/20261202T055011Z-complete-whole-repo-audit.json`
   and `coordination/bus/summaries/freebuff-20261201-data-worker-1.json` —
   machine-readable completion evidence.

Canonical bus: `reppiks490/icarus-owner-actions`. It is **not writable from this
workspace**. Everything under `coordination/bus/` is a validated local mirror;
the lead must relay it. Do not present these records as already published to
the canonical bus.

## One-paragraph result

A three-pass, whole-repository audit of the ICARUS federation was completed from
creation history and architecture through data/evidence invariants and test
quality. The work preserved `EXECUTION_AUTHORIZED=False`,
`PRODUCTION_DECISION_AUTHORIZED=False`, the live-arming prohibition, provider
ownership, `STANDBY_PREFERRED_OWNER`, bounded failover and the no-credential-copy
rule. Concrete offline-testable defects were repaired at the bridge trust
boundary, the unauthenticated dashboard projection, Evidence Lab status/read
handling, GitHub-backed receipt readers, chart CSV ingestion, plant download
settlement, preview/admin body handling and Windows test portability. The final
run on the audited code commit is green: **4,285 passed, 210 skipped, 0 failed of 4,495
collected**, with only the optional Chromium-dependent browser file excluded.

## Exact repository state

| Item | Value |
| --- | --- |
| Worktree used for the audit | `C:/Users/tripl/.freebuff/worktrees/8253b774/1491c9d42fc1618e038950cf687d2b15dc96843cb2ac1f40` |
| Branch | `freebuff/icarus-data-readiness-audit` (never `main`) |
| Audit base | `47c1ab68` — `Reconcile collection receipts with catalog provenance` |
| First audit commit | `92e68e6f` — `Complete ICARUS data readiness audit hardening` |
| Final audited code commit | `ea4a79d2` — `Harden authenticated alert projection and dashboard escaping` |
| Full SHA of audited code | `ea4a79d2cf32b4bc6c550420b73ef9cd300f6682` |
| Documentation package commit | `a3742b29` — `Document the ICARUS audit and publish a Codex handoff` |
| Branch tip | run `git log -1 --oneline`; later evidence/export commits follow the documentation package |
| Transportable export | `docs/handoffs/icarus-whole-repo-audit-20261203.patch` — a single `git diff` from `47c1ab68`; apply with `git apply --index` in a clean checkout at that base |
| Remote | no Git remote is configured in this worktree; the branch is local and was not pushed or merged |
| Reserved files | `pyproject.toml`, `.github/workflows/test.yml`, `LICENSE.md`, `README.md` were not modified |
| Execution state | live arming disabled; no provider call, credential use, merge, push or canonical-bus write |

If Codex is running against this same workspace, use the worktree and branch
above. If it is running elsewhere, the export patch can be copied to a clean
checkout of `47c1ab68` and applied with
`git apply --index < icarus-whole-repo-audit-20261203.patch` after copying the
file to `docs/handoffs/icarus-whole-repo-audit-20261203.patch` in that checkout.
The patch preserves the audited content but not the commit objects; use the
branch in this worktree when commit history is required. The export patch does
not include itself. This handoff makes no claim that a remote contains the
branch; the audit did not authorize or perform a push.

## What was audited

- **Creation history and architecture:** 4,827 commits from `312ff258` on
  2026-09-20 through 2026-12-02; 6,062 files, 589 Python files and 165,615
  Python lines at audit start.
- **Pass 1, trust boundaries:** package boundaries, bridge HTTP/auth/journal
  paths, futures gates, plant/control surfaces, workspace routing, dashboards
  and remote-sync transports.
- **Pass 2, data and evidence:** provider ownership/standby behavior, corpus
  provenance, Evidence Lab receipts, run-status classification, CSV/chart
  ingestion and fail-closed evidence semantics.
- **Pass 3, tests and quality:** collected test inventory, focused regressions,
  Windows path portability, dashboard source checks and a final full-suite run.

`No change` in the audit record means the surface was inspected and no defect
worth a risky edit was confirmed in this pass. It is not a claim that no future
improvement exists.

## Repairs Codex should know about

Full defects, regressions and rationale are in the audit record. The bounded
changes are:

### Bridge trust boundary

- Malformed webhook bodies no longer log the supplied secret; only source,
  error text and body length are logged.
- Webhook, admin-simulation and preview bodies are capped at 1 MB (preview also
  rejects bad/negative/oversized `Content-Length`).
- Admin bearer parsing requires the strict `Bearer` scheme and uses
  `hmac.compare_digest`.
- Forwarded client headers are trusted only when the actual peer is loopback.
- JSON `event="text"` requires the configured webhook secret. Bare TradingView
  `alert()` text has no secret field; it is journaled for admin review but
  filtered from `/status/public`.
- Authentication provenance is persisted in the real
  `alerts.authenticated` column. Legacy/client `raw` metadata cannot promote an
  alert. Pre-migration text rows default to private.
- Public alert projection is one `Journal.recent_public_alerts` method shared by
  the bridge and preview. It pages through history, tolerates malformed
  metadata and handles non-positive limits.
- Default bind is loopback; non-loopback bind or an actually started tunnel is
  refused while placeholder secrets are configured.
- `Journal.update_order` accepts only a whitelist of mutable column names.

### Dashboard rendering

- Alert-, position-, quote- and order-derived fields are escaped before being
  interpolated into `innerHTML`; this covers the alert table, ladders, resting
  orders, paper orders, gap rows, position/exposure summary, quote keys and log
  levels. The dashboard stores an admin token in browser storage, so these were
  treated as security fixes, not cosmetic ones.

### Evidence and ingestion

- Evidence Lab: any `RUN_STATUS != RUN_PERSISTED`, including missing/failed
  heartbeat, degrades instead of showing green; remote receipts are capped at
  8 MB.
- Brain and Evolution remote reads are capped at 16 MB.
- Chart CSV reads are capped at 64 MB before decoding.
- Plant downloads apply the settle window only when it is positive, so a
  clock-ahead mtime does not skip a file with a zero settle window.
- Shared placeholder-secret detection backs the CLI, doctor and public status
  view.

### Portability and records

- Windows coordination-bus tests use POSIX-normalized relative paths and `/`
  index entries.
- Symlink-rejection tests skip only when the runner cannot create the fixture
  symlink; supported runners still exercise the behavior.
- Coordination records, this handoff, the audit document and the validated
  `LOCAL_MIRROR_ONLY` index were kept in sync.

## Verification evidence

Final full-suite command:

```bash
PYTHONTZPATH="$(pwd)/.venv/Lib/site-packages/tzdata/zoneinfo" \
  .venv/Scripts/python.exe -m pytest tests_engine tests/test_provider_corpus_intake.py \
  -q --ignore=tests_engine/test_workspace_dashboard_browser.py
```

Result on audited code commit `ea4a79d2`: **4,285 passed, 210 skipped, 0 failed;
4,495 collected; exit 0.** The preserved evidence at
`docs/audits/evidence/ICARUS_WHOLE_REPO_AUDIT_20261202_pytest_progress.txt`
contains 4,285 `.` markers and 210 `s` markers; the preserved
`..._collect_only.txt` independently sums to 4,495 test items. The COMPLETE
record keeps its historical timestamp; the
`20261203T013313Z-update-final-audit-evidence` event is the final verification
timestamp. The initial collection was 4,581 including the optional
88-item Playwright file; 4,581 - 88 = 4,493, and the final count includes two
added bridge regressions (4,493 + 2 = 4,495). The browser file was not run and
is not counted as passing. The documentation commit `a3742b29` changed no code;
after it, the focused bridge, dashboard-JavaScript and coordination-bus suites
were rerun green.

Additional checks:

- `compileall` passed for every changed first-party module and test.
- Focused bridge, dashboard-JavaScript and coordination-bus suites exited 0.
- The preview body-cap branch was source-reviewed; the committed admin
  `/admin/simulate` regression covers that endpoint, not the preview handler.
- `git diff --check` passed.
- Migration smoke check: opening a pre-column alerts database added
  `alerts.authenticated` with default `0`; a legacy text row remained private
  (`column 0 public []`).
- Environment: project `.venv` Python 3.11.9 with `.[dev,bridge,ml]`,
  `cryptography>=44,<47`, pandas and optional `databento 0.92.0`.
  `PYTHONTZPATH` points at the venv's `tzdata/zoneinfo` so the Python 3.10
  `-S` restart rehearsal can resolve `America/New_York`.

Reproduction:

```bash
cd C:/Users/tripl/.freebuff/worktrees/8253b774/1491c9d42fc1618e038950cf687d2b15dc96843cb2ac1f40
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

The full suite takes roughly 20 minutes on this machine. Its pytest progress
summary line may be absent in redirected output; use the exit status, the
marker counts and `--collect-only` as above, or rerun without redirection.

## Codex continuation checklist

1. Run `git status -sb`, `git log -1 --oneline` and `git rev-parse HEAD` in the
   worktree. Confirm the branch is
   `freebuff/icarus-data-readiness-audit`, then read the audit and
   documentation commits (`92e68e6f`, `ea4a79d2`, the docs package, and the
   final evidence/export commit at the tip).
2. Read the audit record and this handoff before touching code. Read the
   canonical-bus instructions and preserve `LOCAL_MIRROR_ONLY` while the bus is
   unwritable.
3. Do not reinterpret paper/shadow connectivity as live authorization. Do not
   arm live brokers, copy credentials, call providers or merge to `main` as
   part of reviewing this audit.
4. If relaying, copy the claim/complete events, `HANDOFF.md`, summary and the
   audit/handoff documents into the canonical bus under the lead's authority,
   then record the relay separately.
5. If changing any repaired surface, rerun the focused suite that owns it and
   then the full suite. If a new dashboard field is added, escape it before
   rendering; the dashboard is not a trusted HTML sink.
6. If changing the journal schema, preserve the additive migration pattern and
   keep pre-migration text alerts private unless an explicit, reviewed
   migration says otherwise.
7. Check the optional Playwright suite in an environment that actually has
   Chromium before claiming browser coverage.

## Explicit blockers and unverified surfaces

- Canonical coordination bus write is unavailable here; relay is required.
- External provider credentials, Intrinio authentication, vendor terms of
  service and Databento entitlement remain external. No provider was called.
- The optional Playwright dashboard suite was not executed (no Chromium), so
  browser-level interaction coverage is unverified.
- Unprivileged Windows symlink creation was unavailable; those tests skip only
  on that specific limitation.
- `provider_corpus.consume_context` trusts the caller-supplied
  `source_blob_sha`; the documented contract is that it comes from the
  authenticated repository transport. The API does not receive the bytes and
  therefore cannot independently re-hash them.
- Databento corpus manifest timestamp semantics are `bar_open_utc`; it is
  historical context, not a contract-level gap-free execution tape.
- `/status/public` intentionally exposes account, position and alert state for
  the local dashboard. It remains unauthenticated; use loopback and the tunnel
  secret guard.
- The branch is local-only and was not pushed. Codex must use the same worktree
  or obtain an owner-authorized export.

## Evidence map

| Path | Purpose |
| --- | --- |
| `docs/audits/ICARUS_WHOLE_REPO_AUDIT_20261202.md` | Main audit record: scope, coverage, repairs, residuals, reproduction |
| `docs/handoffs/ICARUS_WHOLE_REPO_AUDIT_CODEX_HANDOFF_20261202.md` | This Codex-facing state/access handoff |
| `coordination/bus/HANDOFF.md` | Relay digest and role notes |
| `coordination/bus/INDEX.json` | Validated local-mirror index |
| `coordination/bus/events/2026/12/20261202T041456Z-claim-icarus-whole-repo-audit.json` | Claim record |
| `coordination/bus/events/2026/12/20261202T055011Z-complete-whole-repo-audit.json` | Original completion record (keeps its original timestamp) |
| `coordination/bus/events/2026/12/20261203T013313Z-update-final-audit-evidence.json` | Post-completion UPDATE with final audited code commit, counts, reconciliation and export/file references |
| `docs/audits/evidence/ICARUS_WHOLE_REPO_AUDIT_20261202_pytest_progress.txt` | Raw final pytest progress: 4,285 `.` and 210 `s` markers |
| `docs/audits/evidence/ICARUS_WHOLE_REPO_AUDIT_20261202_collect_only.txt` | Independent collect-only sum: 4,495 items |
| `docs/audits/evidence/ICARUS_WHOLE_REPO_AUDIT_20261202_pytest_exit.txt` | Full-suite exit status `0` |
| `docs/handoffs/icarus-whole-repo-audit-20261203.patch` | Transportable single-diff export from base `47c1ab68` |
| `coordination/bus/summaries/freebuff-20261201-data-worker-1.json` | Machine-readable summary and blockers |
| `coordination/bus/sessions/freebuff-20261201-data-worker-1.json` | Session identity and capabilities |
| `tests_engine/test_bridge.py` | Bridge/auth/public/dashboard regressions |
| `tests_engine/test_evidence_lab_sync.py` | Evidence Lab status/read cap regressions |
| `tests_engine/test_brain_sync.py`, `tests_engine/test_evolution_sync.py` | Remote-read cap regressions |
| `tests_engine/test_bars.py` | Chart CSV bound regression |
| `tests_engine/test_plant.py` | Download settle-window regression |
| `tests_engine/test_coordination_bus_records.py` | Local-mirror schema/index validation |

Execution remains unauthorized. This handoff is evidence and access
documentation, not an instruction to trade, deploy, publish or merge.
