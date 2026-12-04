# ICARUS parallel gap expansion — Codex handoff (2026-12-03)

Status: **implemented on `freebuff/icarus-data-readiness-audit`, committed and
pushed** (base `9ad65b94`). This handoff covers the parallel P2–P6 expansion
only; the separate OMNIVISION Stage 1 slice remains documented in
`docs/handoffs/ICARUS_OMNIVISION_STAGE1_GATEWAY_CODEX_HANDOFF_20261203.md`, and
the authority/journal slice plus the whole-repository verification is in
`docs/handoffs/ICARUS_CODEX_STOPPING_POINT_20261204.md`.

No provider, broker, live execution or deployment was performed. The push was
explicitly authorized by the owner at the end of the session.
`execution_authorized` and `production_decision_authorized` remain false in every
new result. Live arming remains disabled.

## Connection verification (2026-12-03)

- Local shell/filesystem are live in this worktree; host `NQMoney_Machine`,
  Python 3.11.9, Git worktree at base `9ad65b94`.
- `git ls-remote` resolves both `reppiks490/Icarus` and
  `reppiks490/icarus-owner-actions`; the canonical bus cloned successfully and
  its generated `ACTIVE.md` reports 0 collisions. The GitHub CLI is
authenticated with `repo` scope, but no canonical publication or branch push
was made from this workspace because the work is still uncommitted and
publication was not separately authorized.
- At the time of the first check, the running local engine answered at
  `http://127.0.0.1:8791/` with HTTP 200 and rendered `DIVINE PROVIDENCE: THE
  HEART OF ICARUS`; the interactive browser panel attached and rendered it.
  A later recheck after the runner restart found port 8791 no longer listening,
  so the live-engine render is historical evidence, not a current availability
  claim. The mobile gateway at `http://127.0.0.1:8792/` still answers HTTP 401
  `session required`, the expected unauthenticated result; no token was
  supplied.
- The Chromium test dependency was installed into the existing `.venv`;
  `pytest tests_engine/test_workspace_dashboard_browser.py -q` then completed
  **89 passed, exit 0** with real Chromium before the final consolidation. The
  workspace client now owns one bounded `retryPreAdmission` policy for the
  exact pre-admission `selected workspace is busy` 409. Both `control` and
  `requestWithBusyRetry` use it, and the commissioning and engine-control panel
  actions use those paths. After consolidation, three focused forced-409 cases
  (including a negative case proving a different 409 is not retried) and the
  50-case workspace client/UI suites pass. A fresh 90-case full browser rerun
  was attempted but pytest stopped at 80% with exit 120 when the shared temp
  volume reached zero bytes; that is an environmental stop, not an assertion
  result.


## Slices

### P2 — statistical validity and promotion gate

- `icarus_engine/statistical_validity.py`
  - deterministic Deflated Sharpe Ratio with explicit expected-max-Sharpe
    threshold and skew/kurtosis adjustment;
  - CSCV/PBO with deterministic splits, zero-dispersion rejection,
    partition-divisibility enforcement, `pbo_defined`, and `pbo=None` when any
    split is degenerate;
  - seeded bootstrap mean interval;
  - family search-burden accounting;
  - parameter-neighborhood stability, regime-holdout matrix and
    label-permutation negative control;
  - `qualification_gate()` produces a research-only gate evidence object.
- `icarus_engine/candidate_qualification.py`
  - new `multiple_testing` pass receipts now require a passed
    `icarus.statistical-validity-gate/1` evidence object with explicit false
    authority flags. Legacy already-recorded rows remain readable.
- `tests_engine/test_statistical_validity.py`,
  `tests_engine/test_candidate_qualification.py`.

### P3 — execution replace/recovery truth

- `icarus_futures/engine.py`
  - `ExecutionEngine.replace()` with explicit statuses, journal-before-send,
    adapter client-id compatibility, terminal-state-aware response, malformed or
    silent-ack handling, and journal-write rollback.
  - recovery keeps an unresolved replace marker through later partial fills;
    `reconcile()` resolves only a matching pending/prior price and otherwise
    keeps risk blocked.
  - second replace is rejected while unresolved.
- `icarus_futures/orders.py`
  - durable `replace_unresolved` / `pending_replace_price` order state;
    replace acknowledgements are correlated to the pending price, and duplicate
    or stale acknowledgements are ignored with an alarm.
- `tests_engine/test_futures_execution.py`.

### P4 — portfolio net risk

- `icarus_futures/risk.py`
  - opt-in signed net limits: `max_net_full_equiv`,
    `max_cluster_net_notional`, `max_net_notional`;
  - new veto codes `ASSET_NET_LIMIT`, `CLUSTER_NET_LIMIT`, `NET_LIMIT`;
  - reducing exposure still bypasses every new limit;
  - new fields are appended after existing fields, preserving positional
    `RiskConfig(...)` compatibility.
- `tests_engine/test_portfolio_risk.py`.

### P5 — quote-book contract

- `icarus_engine/quote_book.py`
  - strict immutable L1/L2 snapshot/delta event contract with explicit
    provenance and false execution/production authority;
  - bounded builder, atomic snapshots, monotonic sequence handling, gap records,
    resynchronization, contiguous levels, bid-decrease/ask-increase ladders, and
    crossed/locked-book rejection;
  - contract explicitly prohibits trade-footprint, aggressor, queue-position and
    order-flow-imbalance inference.
- `tests_engine/test_quote_book.py`.

### P6 — recorded-feed SLOs and cross-layer trace

- `icarus_engine/feed_slo.py`
  - freshness, gap rate, completeness, p50/p95/p99 receipt latency, and explicit
    per-threshold SLO checks;
  - `allow_unknown_initial_sequence=False` by default, so a stream starting
    above sequence 1 does not pass without an explicit policy;
  - reported gaps are documented as additional to sequence discontinuities;
    `gap_accounting` marks the conservative union upper bound and overlap risk;
  - explicit `liveness_proof=False`, `missing_data_inferred=False`.
- `icarus_engine/decision_trace.py`
  - one strict, fsynced, hash-chained `icarus.decision-trace/1` record spanning
    research gate, feed SLO, risk decision, immutable intent, execution receipt
    and an explicitly labelled execution-journal correlation;
  - one shared per-path append lock, so concurrent writers in the same process
    serialize rather than fork the chain; separate processes are not file-locked;
  - rejects any nested authority escalation, non-finite JSON, unknown layer,
    torn tail, payload-digest mismatch, record-hash mismatch or trace mismatch;
  - replay is strict and reconstructs from disk; no provider, venue or broker
    call;
  - opt-in execution-boundary sink: `ExecutionEngine` records the pre-send
    decision evidence before adding the order or journal, so a trace failure
    leaves no order and the same intent can be retried. The post-send receipt
    carries the journal hash; a post-send trace failure is surfaced as an alarm
    and `trace_error`, not hidden. Tracing is off by default.
- `tests_engine/test_feed_slo.py`, `tests_engine/test_decision_trace.py`.
  The trace test uses a real statistical gate, real feed SLO, real risk governor
  and real SIM execution journal, and covers the execution-boundary sink.

### Roadmap evidence

- `docs/audits/ICARUS_PARALLEL_GAP_MATRIX_20261203.md` maps P0–P7 with current
  evidence, genuine gaps, external blockers and bounded next steps. It is honest
  about unimplemented provider ingestion, independent audit anchoring, P7 scale
  work and the absence of a fresh CI run.

## Verification recorded

- Focused five-file suite (statistical, quote book, futures execution, portfolio
  risk, feed SLO): **96 passed, exit 0**.
- Candidate-qualification suite: **12 passed, exit 0**.
- Native contract-validation suite: **17 passed, exit 0** after raising the
  bounded worker default from 2s to the already-allowed 5s; the old default
  timed out at 2.31s on this Windows host.
- Yahoo request-pacing regression: **1 passed, exit 0** on isolated rerun.
- Adjacent futures/risk/microstructure/IBKR suite: exit 0.
- Cross-layer trace + adjacent statistical/feed/futures/risk suite: **90 passed,
  exit 0** after the execution-boundary sink; it includes atomic pre-send trace
  failure with clean retry, post-send failure surfaced without undoing the
  order, forced journal failure with clean retry, and eight concurrent appenders
  producing one valid chain. `compileall` over the new trace, engine and test:
  exit 0.
- `compileall` over `icarus_engine` and `icarus_futures`: exit 0.
- `git diff --check`: exit 0.
- Repository-wide suite: **exit 0** on the repaired tree before the final UI
  retry and power-test timing changes, with the Chromium-only dashboard suite
  excluded. The first post-change run exposed two power-browser timing
  assertions; both were changed to wait for the monkeypatched worker boundary
  and the power module then passed **16/16**. A second post-change full run
  could not complete because concurrent test work exhausted the shared temp
  volume (`sqlite3.OperationalError: unable to open database file`); that run
  is an environmental error, not a passing or failing assertion result. No
  fresh full-suite green is claimed for the final tree. This is local evidence,
  not a CI workflow result.
- Chromium browser suite: **89 passed, exit 0** with real Playwright Chromium on
  the pre-consolidation tree; focused post-consolidation regressions are green
  and the full rerun was blocked by shared-temp disk exhaustion.
  Two stale test assumptions were corrected: the backtest test now selects the
  cache-available `20` timeframe, and the commissioning test waits for the
  canonical panel read while intercepting only the legacy direct API path. No
  application behavior was weakened; the suite exercised five routes, mobile
  and desktop layouts, isolation, locks, jobs, and failure states. New forced
  409 regressions cover both commissioning and engine-control panel actions.
- Separate power browser module: **16 passed, exit 0** after two timing
  assertions were changed to wait for the monkeypatched worker boundary; the
  transition still must enter that boundary within five seconds.

## Whole-tree authority and journal hardening (2026-12-04)

- `icarus_engine/authority.py` is the dependency-free recursive authority rule.
  APEX adapters, world seeding/splitting, conscience, APEX store integrity,
  Brain event validation, market-universe catalogs, and both persisted sync
  states now reject nested `execution_authorized` / `production_decision_authorized`
  escalation instead of checking only top-level keys. Cyclic payloads fail
  validation rather than raising `RecursionError`.
- `icarus_futures/journal.py` serializes per-path appends within one process,
  repairs an uncommitted torn tail before extending, terminates a valid
  unterminated tail, rejects malformed valid-JSON records as `JournalCorrupt`,
  and uses a size/mtime signature cache so the common append path does not
  replay the whole journal. Cross-process appenders are not file-locked and
  must not share a journal path concurrently. `DecisionTrace` uses the same
  missing-separator guard and shared authority rule.
- Federation ingress now applies the same recursive rule to interface events,
  peer packets and canonical acceptances, historical sources, ASCENDANCY
actions/plans, incident payloads, Phase 1 delivery envelopes, and Unified
Intelligence claims. A nested authority grant cannot be hidden inside
`details`, `payload`, or a plan body.
- Targeted verification: **705 collected, 696 passed, 9 skipped, 0 failed**
  (21 subtests passed) across APEX, Brain, Brain/Evolution sync, market
  universe, IBKR paper, execution controls, futures execution, decision trace,
  ASCENDANCY autopilot/work orders/archive and intelligence collaboration/
  fabric/delivery suites. `compileall` and `git diff --check` exit 0. A
  separate 153-test run covered native validation, ASCENDANCY unknown events,
  discovery receipts and learning fabric after their ingress guards changed
  (152 passed, 1 skipped).
- This is not a claim that every line of ICARUS was rewritten. Top-level
  authority checks still exist alongside the recursive rule in legacy modules.
  The whole-repository suite has since been rerun on this tree; the complete
  run, the five slice-caused failures and their repairs are recorded in
  `docs/handoffs/ICARUS_CODEX_STOPPING_POINT_20261204.md`. Execution and
  deployment remain unauthorized; canonical bus publication was not performed.

## Remaining limits

- P2 is enforced on the receipt-ledger `multiple_testing` path, not every legacy
  promotion path.
- P5 is a strict contract/builder, not a licensed L1/L2 feed adapter.
- P6 is a projection over recorded receipts, not a liveness proof.
- Replace recovery has no venue request ID; a protocol that emits stale
  acknowledgements with exactly the same price as a newer request cannot be
  distinguished by price alone. The current guard rejects differing stale
  prices and blocks a second replace while unresolved.
- `icarus_engine/ascendancy/native_validation.py` now uses a 5s bounded worker
  default for Windows cold-start reliability; callers may still pass a smaller
  timeout, and the timeout path remains tested with a near-zero value.
- The decision trace is local-only, not an independent or witnessed checkpoint.
  Tracing is opt-in, and post-send trace failure cannot be transactional with an
  order that already reached the venue. The journal hash is a labelled
  correlation, not proof of journal contents. Local hash chains cannot prove
  resistance to privileged truncation or forking. No fresh CI evidence exists
  on this branch; the local whole-repository result is recorded in
  `docs/handoffs/ICARUS_CODEX_STOPPING_POINT_20261204.md`.
