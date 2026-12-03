# ICARUS history expansion — 2026-12-02

Second reliability pass, widening the previous production-runtime analysis to the repository's
full history and to the day-one live ingress. Branch `freebuff/icarus-reliability-audit-and-claim`.

## 1. What "from the beginning" showed

- **4,827 commits** from the first commit on **2026-09-20** (`312ff258`, "Astra: Icarus engine,
  tests, bridge") to 2026-12-01. The busiest week was 2026-W40 with **1,267 commits**; W48 still
  had 219. This is a rapidly built system, so age is a poor proxy for safety.
- Highest-touch production files: `icarus_engine/server.py` (143 commits),
  `icarus_engine/experience-ui.css` (127), `tests_engine/test_dashboard_js.py` (101).
- **Day-one code still running:** `icarus_bridge/executor.py`, `journal.py`, `models.py` and
  `mapping.py` had not been modified since the first commit; `webhook.py` had only a rename.
  The bridge package is 3,928 lines (3,470 in top-level modules), accepts public TradingView
  webhooks, and had **zero HTTP-level tests**.
- **Day-one bug preserved verbatim:** `icarus_engine/correlations.py` called
  `return_correlation(points, points, ...)` and discarded the result on every snapshot. That
  call was the only validation before the price record, so removing it alone would have let a
  bad close reach the ledger; the points are now validated explicitly before `_record`.
- **19 production modules had no direct test reference**, including `unzip_batches.py`,
  `plant/schwab_poll.py`, `intelligence_orchestration.py`, `trainers/logit.py` and the entire
  `icarus_bridge/preview.py`. Five areas — bridge ingress, archive extraction, the Schwab
  poller, decomposition/councils and the logistic trainer — now have tests; `preview.py`,
  `alpaca_broker.py`, `feeds/events.py`/`vintage.py`, `pantheon/kernel.py`/`aether.py`,
  `intuition_omega/{calibration,episodic,providers}.py`, `plant/guide.py`,
  `workspace_config.py` and `ascendancy/contract_worker.py` remain unmeasured.
- No meaningful `TODO`/`FIXME` backlog: grep hits were words such as "temporary file" and
  "placeholder rows", not deferred work markers.

## 2. Bridge ingress — a public surface with no tests

The bridge is the process that receives TradingView alerts and reconciles paper positions. It
defaulted to `HOST=0.0.0.0`, a public ngrok tunnel, and the repository's public default secrets.
Repairs:

| Gap | Repair |
|---|---|
| Default `HOST=0.0.0.0` and default tunnel `ngrok` could expose the dashboard and admin API | host now defaults to `127.0.0.1`; `serve` uses no tunnel unless `--tunnel` is explicit |
| Public default `change-me` / `change-me-too` secrets could face the internet through a tunnel | `create_app` refuses a non-loopback bind with default secrets; `serve` refuses any tunnel with them |
| IP allowlist trusted `X-Forwarded-For` from any client, so an attacker could spoof an allowlisted address; loopback detection also accepted `127.0.0.1.example.com` | forwarding headers are ignored unless `TRUST_PROXY_HEADERS=true` (new setting, documented in `.env.example`); loopback is exact via `ipaddress`, not a prefix |
| Webhook parse errors journaled the first 300 bytes of the body, including the webhook secret | logs now record only the error and body length |
| Admin token parsing used substring replacement and plain `!=` | strict single `Bearer` scheme, case-insensitive, constant-time `hmac.compare_digest`; webhook secret comparison hardened the same way |
| Unbounded request bodies on the tunnel | 64 KiB cap on webhook and admin bodies, with `413`; bodies are consumed through `request.stream()` and rejected once the cap is crossed; one ASGI chunk may still be allocated by the server before that check, so proxy/server limits remain defense in depth |
| Settings accepted negative position/loss limits, zero leverage, invalid port/mode, non-finite TP/SL defaults, and NaN/float position caps | `Settings.validate()` rejects them; invalid `EXECUTION_MODE` no longer silently becomes `mirror` |
| Equity sampler swallowed all broker failures and started in every app instance | failures log at DEBUG; `create_app(..., start_sampler=False)` for tests |
| Journal `update_order` built SQL from arbitrary keyword names; negative `limit` meant "all rows" | field allowlist and `1..1000` limit clamp |
| Malformed bracket ratios from TradingView meta raised inside the trade path | `_ratio` falls back to the strategy default |
| Stop replacement swallowed broker errors | logged at DEBUG before cancel/resubmit fallback |

New `tests_engine/test_bridge_ingress.py` exercises the actual FastAPI app: auth schemes,
allowlist spoofing, secret redaction, Content-Length and chunked oversized bodies, surrogate
secrets, shadow execution, duplicate suppression, admin body typing, journal allowlist/limits,
and settings bounds.

## 3. Archive and poller boundaries

- `unzip_batches.py` now bounds each entry at 512 MiB and each run at 2 GiB, deletes partial
  entries on truncation, contains path declarations to a basename, reports size conflicts for
  repeated filenames instead of silently keeping the first, and turns a corrupt archive into a
  per-batch error rather than aborting every later batch, including unsupported compression
  methods. Eight regression cases cover containment, conflicts, a wholly corrupt archive, a
  corrupt CRC that must not leave a partial target, declared and streamed budgets, and recovery
  of later batches.
- `plant/schwab_poll.py` now rejects symbols that could escape the history directory, rejects
  non-finite/non-positive quotes instead of writing fake rows, and stamps logs in real UTC rather
  than local time with a `Z` suffix, while preserving `/NQ`, `/ES`, `$SPX.X` and `^VIX` as
  filename-safe symbols. Three regressions, including the default futures list.

## 4. New contract tests for previously unmeasured modules

- `intelligence_orchestration.py`: decomposition canonicalisation/bounds and council projection
  (quorum, dissent preservation, duplicate/outsider/blank-claim conflicts). 3 tests.
- `trainers/logit.py`: minimum sample, shape, probability range, determinism of the Newton fit.
  3 tests.
- `correlations.py`: a new invalid-close regression proves validation runs before the ledger
  record, so removing the discarded self-correlation did not weaken evidence integrity.

## 5. Verification

```
232 passed, 4 skipped   bridge, plant, archive, poller, correlations, research, orchestration, logit, market suites
69 tests                previous wave's new tests remain green
32 new tests            this wave: ingress/archive/poller/correlations/orchestration/logit
```

`ruff --select F821,B023,B904,S101` across all six non-test trees: **clean**.

## 6. Zip and exception-boundary sweep (same day)

- **All 81 `B905` sites are resolved**: 71 now use `strict=True`; 10 deliberately use
  `strict=False` only where unequal lengths are the contract (adjacent-point pairs and
  short CSV rows that must be counted rather than rejected).
- **All production `S110` silent cleanups are resolved**: feed, runtime, bridge, broker,
  journal, CLI and collection paths now log failures at DEBUG while preserving best-effort
  shutdown behavior. `S110` is zero across all six non-test trees.
- The full suite exposed one real regression from the strict sweep: a short CSV row raised
  inside `inspect_ohlc` instead of being counted as `missing_ohlc`. That site is explicitly
  `strict=False`, and the source-data contract suite is green again.
- Full suite after the correction (`python -m pytest -o addopts="" tests_engine
  --ignore=tests_engine/test_mcp_server.py`; optional `mcp` is absent): **4,264 passed, 284 skipped, 113 subtests passed**. Of the 21 failures and 31 errors,
  19 are environment gates (missing `numpy`/XGBoost, Windows symlink privileges, the Python 3.10
  restart helper) and 2 are load-sensitive timing tests (`test_access_control`,
  `test_learning_fabric`) that pass in isolation. No persistent non-environment failure remains.
- Targeted post-sweep suites: **194 passed, 1 skipped** after the Databento test isolation;
  `test_databento.py` is **82 passed / 1 skipped**, and the source-data contract is **26 passed /
  48 subtests**. The two-test zip-contract module proves representative strict sites reject
  length mismatches and the adjacent-point path remains intentionally non-strict.
- Commits `58a52113` (zip contracts), `976664a1` (Databento test isolation) and `3768a747`
  (lazy CSV timezone lookup) landed during this pass; the final verification includes them.

## 7. Remaining risks

- **Bridge forwarding/replay semantics** now have HTTP tests but no live-tunnel integration test;
  a real ngrok/cloudflared round trip remains owner-verified.
- Unused imports (34), reviewed dynamic SQL (32), `S310` (32) and `S603` (14) remain deferred
  with reasons in the triple-analysis doc. `S110` and `B905` are now zero.
- Test-only locale IO (248 sites) is unchanged; it never runs in production but still makes some
  Windows test paths depend on the ANSI code page.
- The dedicated Windows CI job still does not run the new test files (H1 workflow reservation).
- No configured git remote in this worktree, so these commits are local.
