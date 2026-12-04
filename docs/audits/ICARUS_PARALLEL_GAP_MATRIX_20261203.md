# ICARUS parallel gap and goal matrix — 2026-12-03

Status: **working-tree evidence map, not a completion or CI claim.** Branch
`freebuff/icarus-data-readiness-audit`, base `9ad65b94`, with uncommitted work.
The roadmap source is `docs/icarus_masterbuild/ROADMAP.md`; the maturity framing
is `docs/icarus_masterbuild/SYSTEM_ASSESSMENT.md`. Claims below are limited to
repository code/tests and recorded local runs; no provider or broker was
contacted.

This document maps the entire P0–P7 roadmap at a useful granularity. It does not
claim that every historical line has been re-audited or that current CI is green.
The last recorded whole-repository full-suite result was **4,285 passed, 210
skipped, 4,495 collected, exit 0** on audited commit `ea4a79d2`
(`docs/audits/ICARUS_WHOLE_REPO_AUDIT_20261202.md`). The current tree also has a
local full-suite exit 0 recorded for the OMNIVISION slice, but that predates the
parallel slices below. Neither result is a substitute for fresh CI on the final
tree.

## P0 — Restore clean qualification

| Goal | Current evidence | Genuinely missing | External blocker | Exact next bounded step |
|---|---|---|---|---|
| Current suite passes; Linux/Windows workflows confirmed; green baseline before architecture changes | `.github/workflows/test.yml` and the focused contract workflows exist; `docs/audits/2026-09-24-omnivision-v2-stage0-audit.md` records historical Linux/Windows and Python 3.10–3.13 success | No fresh CI run for this uncommitted tree; parallel slices are still being added | GitHub Actions execution and remote branch access are not available here; branch is local-only | After every parallel slice lands, run the exact local suite, compile, and focused contract tests; only a real workflow run may be called CI-green |

Do not modify `.github/workflows/test.yml`, `pyproject.toml`, `LICENSE.md` or
`README.md` while closing this item.

## P1 — Capability and provenance substrate

| Goal | Current evidence | Genuinely missing | External blocker | Exact next bounded step |
|---|---|---|---|---|
| Versioned capability, entitlement/auth/quota/freshness model, point-in-time envelope, cross-source reconciliation | `icarus_engine/omnivision/capabilities.py`, `provenance.py`, `control_store.py`, `gateway.py` (uncommitted); `icarus_engine/advisory.py`; `icarus_engine/omnivision/contracts.py`; `tests_engine/test_omnivision_*` | The governed gateway is not yet wired into a live provider adapter; reconciliation is represented through provenance/invalidation, not an automated source-conflict resolver; capability state is not projected into every legacy consumer | Provider credentials, entitlement, authentication and ToS remain external; the committed readiness snapshot has no credential-bearing collection lanes (`docs/audits/DATA_PROVIDER_READINESS_20261201.md`) | Pick one already-authorized adapter boundary and make it emit a `SourceCapability` plus governed `WorldEvent`; do not call a provider. Add a conflict test using two recorded fixtures with different upstream ancestry |

Provider readiness itself is implemented and substantially hardened:
`icarus_engine/discovery_registry/federation.py` (`ProviderFederator.readiness`),
`config/provider_licensing.json`, and `tests_engine/test_provider_readiness.py`
cover freshness, catalog binding, standby ownership, blockers and licensing
stance. `ready` is not authentication, entitlement or production authorization.

## P2 — Research validity layer

| Goal | Current evidence | Genuinely missing | External blocker | Exact next bounded step |
|---|---|---|---|---|
| Persistent attempt ledger; family search accounting; DSR; PBO/CSCV; bootstrap uncertainty; negative controls; neighborhood/regime stability | `icarus_engine/omnivision/trials.py` and `tests_engine/test_omnivision_trials.py` provide append-only trial/family records and search burden; `icarus_engine/advisory.py` carries evidence classes; new `icarus_engine/statistical_validity.py` adds deterministic DSR, CSCV/PBO, bootstrap, family burden, parameter-neighborhood stability, regime holdout, a label-permutation negative control and a `qualification_gate`; `icarus_engine/candidate_qualification.py` now requires a passed statistical-validity evidence object on new `multiple_testing` pass receipts | The binding covers the receipt-ledger candidate path, not every legacy promotion path; trial accounting is not yet bound to every search; the module is a research diagnostic, not forward evidence | None for the statistical implementation; it is pure offline Python. Promotion still cannot claim forward or production evidence | Extend the same receipt-evidence requirement to any remaining promotion path; keep holdout and licensing gates intact |

The omission is explicit in `docs/audits/2026-09-24-omnivision-v2-stage0-audit.md`
(lane 5: search-aware multiplicity remains Stage 1+ work).

## P3 — Execution truth

| Goal | Current evidence | Genuinely missing | External blocker | Exact next bounded step |
|---|---|---|---|---|
| Futures state machine; intent IDs; idempotency; partial fills; cancel/replace races; rejection taxonomy; restart/reconnect reconciliation; broker-vs-engine positions | `icarus_futures/orders.py` has deterministic intent IDs, transitions, partial fills and cancel/replace states; `engine.py` has recovery, ambiguity blocking, reconciliation and flatten; `venue.py` provides fault injection; `engine.py` now exposes an orchestrated `replace()` with journal/recovery semantics; `tests_engine/test_futures_execution.py` covers duplicates, partial fills, lost acks, cancellation/replace races and recovery | Venue-native coverage beyond the paper adapter is incomplete; no live venue evidence; adapters that silently lose a replace acknowledgement remain a reconciliation case | Live broker arming is disabled by owner direction; IBKR paper is the only venue transport and there is no LIVE authorization record. Do not reinterpret paper as live | Keep the replace path fail-closed; add venue-native paper coverage only when a real adapter is available. Do not add live connectivity |

`icarus_futures/ibkr_paper.py` is paper-only. `icarus_futures/__init__.py` keeps
`EXECUTION_AUTHORIZED=False`; no execution change may alter that.

## P4 — Portfolio risk

| Goal | Current evidence | Genuinely missing | External blocker | Exact next bounded step |
|---|---|---|---|---|
| Contract-value normalization; gross/net exposure; correlated clusters; vol targeting; daily/rolling loss; event/session budgets; global flatten | `icarus_futures/risk.py` normalizes full-size equivalents, notional, statically clustered gross exposure, gross notional, signed net asset/cluster/global exposure, daily/rolling P&L, drawdown, stale data, volatility shock, event blackout and session windows; `engine.py` evaluates risk before venue submission; `tests_engine/test_portfolio_risk.py` covers the core vetoes and net limits | Volatility is a shock veto, not a targeting/sizing policy; cluster correlation is a static mapping rather than estimated correlated risk; no portfolio-level live evidence | Broker position truth depends on the execution/reconciliation surface; no live broker state exists | Leave vol targeting for a separately reviewed sizing layer; do not loosen the reducing-position exception while adding it |

## P5 — Market microstructure expansion

| Goal | Current evidence | Genuinely missing | External blocker | Exact next bounded step |
|---|---|---|---|---|
| Separate trade-footprint and quote-book contracts; L1/L2 ingestion; sequencing/clock quality; queue models only with data | `icarus_engine/microstructure.py` implements strict trade-event aggregation, sequence-gap halt, duplicate detection, receipt-vs-event ordering and volume-at-price; new `icarus_engine/quote_book.py` adds a strict L1/L2 snapshot/delta contract and bounded builder with explicit no-aggressor/no-queue/no-imbalance contract flags; focused tests cover both | The quote-book contract is not connected to a live or fixture feed; no queue/latency model (correctly absent); adverse-selection diagnostics are not first-class | Licensed quote/book data and redistribution rights are external; no such feed is established in this repository | Connect the contract only behind an authorized, licensed fixture; keep it separate from trade footprint. Do not derive imbalance from aggressor-volume proxies |

## P6 — Audit and operations

| Goal | Current evidence | Genuinely missing | External blocker | Exact next bounded step |
|---|---|---|---|---|
| Decision traces; digest chaining; independent checkpoints; incident replay; fault injection; feed-gap/stale SLOs | `icarus_engine/code_provenance.py`; append-only hash chains in `icarus_engine/candidate_qualification.py` and `icarus_engine/commissioning.py`; execution journal/replay in `icarus_futures/journal.py`; `icarus_engine/feed_slo.py` projects recorded freshness/gap/completeness/latency SLOs with explicit no-liveness-proof flags; new `icarus_engine/decision_trace.py` composes research gate, feed SLO, risk decision, immutable intent, execution receipt and a labelled journal correlation into one strict hash chain; `ExecutionEngine` accepts an optional trace sink and emits pre-send decision plus post-send receipt evidence | Tracing is opt-in and not enabled by every execution path; post-send trace-write failure is surfaced as an alarm/`trace_error`, not transactional with the order; the journal hash is a correlation, not journal-content proof; local hash chains do not protect against privileged truncation/forks (`docs/icarus_masterbuild/FINDINGS_LEDGER.md` A-001); no independent/witnessed checkpoint; no consolidated incident-replay command | An external witness/anchor service is not configured; provider liveness is external | Reuse the opt-in trace in one bounded incident fixture and assert replay equivalence, tamper detection and concurrent-append integrity; decide separately whether default tracing is worth its fail-closed cost. Do not claim truncation resistance from a local chain alone |

## P7 — Scale

| Goal | Current evidence | Genuinely missing | External blocker | Exact next bounded step |
|---|---|---|---|---|
| Distributed studies; multi-asset portfolio research; content-addressed datasets; orchestration; compute-budget governance; larger empirical surfaces | Local deterministic tests and bounded builders exist; no distributed/HPC infrastructure is present | Batch orchestration, distributed experiment scheduling, content-addressed cache, compute budgets and large-scale empirical evidence | Compute/storage budget is external; no scale run is authorized | Do not start P7 implementation. First close P0 evidence and P2/P3/P4 correctness on the local deterministic surface |

## Parallel slices in this working tree

These slices are implemented and their focused tests pass on the current
uncommitted tree. That is not a final full-suite or CI claim.

1. **Statistical validity (P2):** `icarus_engine/statistical_validity.py` adds
   deterministic DSR, CSCV/PBO, bootstrap, family search burden,
   parameter-neighborhood stability, regime holdout and negative-control
   diagnostics plus a promotion-gate object. `candidate_qualification.py`
   rejects a new `multiple_testing` pass receipt unless it carries a passed
   statistical-validity evidence object.
2. **Execution replace (P3):** `ExecutionEngine.replace()` adds the missing
   orchestrated replace path with journal/recovery semantics, fail-closed
   ambiguous outcomes and reconciliation-aware working prices.
3. **Portfolio net risk (P4):** optional signed net asset/cluster/global limits
   sit alongside the existing gross/cluster/loss gates; reducing exposure still
   bypasses the new limits.
4. **Quote-book contract (P5):** `icarus_engine/quote_book.py` defines a strict
   L1/L2 snapshot/delta contract and bounded builder separate from trade
   footprint; it does not infer aggressor, queue or imbalance state.
5. **Feed SLOs (P6):** `icarus_engine/feed_slo.py` projects freshness, gap rate,
   completeness and latency percentiles from recorded receipts with explicit
   `liveness_proof=False` and `missing_data_inferred=False`.
6. **Cross-layer decision trace (P6):** `icarus_engine/decision_trace.py` stores
   one strict hash-chained record containing research evidence, the recorded
   feed SLO, the risk decision, the immutable intent, the execution receipt and
   the execution-journal hash. It rejects authority escalation (including
   tuple-normalized JSON), non-finite values, unknown layers, torn tails and
     every hash/digest mismatch, with one shared per-path append lock. `ExecutionEngine`
   accepts an optional trace sink: pre-send evidence and journaling are atomic
   with book insertion; post-send failures become an alarm and `trace_error`.
   `tests_engine/test_decision_trace.py` exercises a real statistical gate, real
   feed SLO, real risk governor and real SIM execution journal, including the
   execution-boundary sink, pre-send failure/retry, post-send failure visibility,
   forced journal failure/retry and eight concurrent appenders.
7. **This matrix:** read-only roadmap mapping; no code behavior change.

The existing uncommitted OMNIVISION Stage 1 gateway slice is separate from these
parallel slices and is documented in
`docs/handoffs/ICARUS_OMNIVISION_STAGE1_GATEWAY_CODEX_HANDOFF_20261203.md`.
It does not grant execution, provider or production authority.

## Focused verification on this tree

The following commands were run on the working tree; exit status is recorded,
not inferred from the absence of output:

- `pytest tests_engine/test_statistical_validity.py tests_engine/test_quote_book.py tests_engine/test_futures_execution.py tests_engine/test_portfolio_risk.py tests_engine/test_feed_slo.py -q`
  → exit 0, 96 focused tests across the five files.
- `pytest tests_engine/test_candidate_qualification.py -q` → exit 0, including
  the missing-statistical-evidence rejection.
- `pytest tests_engine/test_native_validation.py -q` → 17 passed, exit 0
  after the bounded worker default was raised from 2s to the allowed 5s; a cold
  Windows worker had timed out at 2.31s. The explicit near-zero timeout test
  still passes.
- `pytest tests_engine/test_decision_trace.py tests_engine/test_statistical_validity.py tests_engine/test_feed_slo.py tests_engine/test_futures_execution.py tests_engine/test_portfolio_risk.py -q`
  → **90 passed, exit 0**. The trace test uses the real statistical gate, feed
  SLO, risk governor and SIM execution journal, then verifies digest/replay,
  tamper refusal, atomic pre-send failure/retry, post-send failure visibility,
  forced journal failure/retry and concurrent append integrity.
- `pytest tests_engine/test_workspace_dashboard_browser.py -q` with real
  Playwright Chromium → **89 passed, exit 0** before the final consolidation.
  Two test assumptions were corrected for the actual cache capability and the
  canonical panel read; the workspace client now owns one bounded
  pre-admission retry helper used by both control and requestAdmin paths.
  Post-consolidation, three focused forced-409 regressions pass (including a
  negative different-409 case) plus 50 workspace client/UI cases. A fresh
  90-case full browser run stopped at 80% with pytest exit 120 when shared temp
  reached zero bytes; no assertion failed before the stop.
- `pytest tests_engine/test_workspace_power_browser.py -q` with real Chromium
  → **16 passed, exit 0** after two assertions were changed to wait for the
  worker boundary; they still require the boundary within five seconds.
- `compileall` over every new/changed Python file → exit 0.
- `git diff --check` → exit 0.

The first audit repair added regressions for durable unresolved-replace markers
through partial fills, monotonic quote ladders, positional `RiskConfig`
compatibility, zero-dispersion PBO rejection, terminal replace results, and
explicit feed-gap accounting. Re-run the focused command after these repairs;
the count above is the repaired tree.

A repository-wide suite was run after the parallel slices; it reached 91% and
failed only on two native worker-timeout tests and one timing-sensitive Yahoo
pacing test. The native timeout was repaired, all three affected tests passed
individually, and a second full-suite run on the pre-final tree completed with
**exit 0**. The Chromium-only dashboard suite was excluded from that run and was
run separately with real Playwright Chromium: **89 passed, exit 0** before the
final consolidation.

After the final client retry and power-test timing changes, a full-suite attempt
exposed two power-browser assertions that read the worker boundary before the
thread was scheduled; they now wait with a five-second bound and the power
module passes **16/16**. A subsequent full-suite attempt was stopped by shared
temp-volume exhaustion (`sqlite3.OperationalError: unable to open database
file`), so **no fresh full-suite green is claimed for the final tree**. No CI
workflow was run, so this is local evidence, not CI-green evidence.

## Do not do

- Do not call a provider, read/copy a credential, or treat credential presence as
  authentication, entitlement or freshness.
- Do not enable live broker arming, reinterpret paper/shadow connectivity as live
  authorization, or add an order-writing route.
- Do not claim current CI green, a production Sharpe, capacity, institutional
  readiness, or licensed-data rights from local tests or committed receipts.
- Do not add indicators or exotic transforms to satisfy an activity metric.
- Do not infer queue position, order-flow imbalance or quote-book state from
  trade-only data.
- Do not weaken, skip or delete tests to make a slice look complete.
- Do not modify `pyproject.toml`, `.github/workflows/test.yml`, `LICENSE.md` or
  `README.md` without owner authority.
- Do not overwrite another worker's files or the current OMNIVISION slice while
  parallel work is in progress.

## Bounded verification order

1. Each parallel slice runs its own focused tests and `compileall`.
2. Run the adjacent subsystem suite for each changed surface.
3. Run the exact full `tests_engine` plus provider-corpus suite on the final
   tree; preserve the exit status.
4. Re-run the focused suites after any repair; do not use an earlier result for a
   later tree.
5. Only an actual Linux/Windows workflow run may be reported as CI evidence.

Execution remains unauthorized; this matrix is evidence and planning, not an
authorization to trade, deploy, publish or merge.
